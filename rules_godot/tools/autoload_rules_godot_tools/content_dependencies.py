"""Check static content edges against the declared Bazel dependency graph."""

from collections import defaultdict

from autoload_rules_godot_tools.content_references import TEXT_EXTENSIONS, extra_edges
from autoload_rules_godot_tools.pack_symbols import symbols


def _content_owners(owners):
    resources = defaultdict(set)
    owned = defaultdict(set)
    for path, labels in owners.items():
        logical = path.removesuffix(".import").removesuffix(".remap")
        resources[logical].update(labels)
        for label in labels:
            owned[label].add(path)
    return resources, owned


def _static_edges(uids, references):
    static = defaultdict(set)
    for ref in references:
        target = ref.get("uid", ref["path"])
        static[ref["source"]].add((uids.get(target, ref["path"]), ""))
    return static


class _DependencyUse:
    def __init__(self, resources, uids, report):
        self.resources = resources
        self.uids = uids
        self.report = report
        self.used = defaultdict(set)
        self.referenced_by = defaultdict(set)
        self.uncertain = set()

    def _record(self, owner, providers, direct):
        self.used[owner].update(providers & direct)
        for provider in providers:
            self.referenced_by[provider].add(owner)

    def _report_indirect(self, owner, source, reference, target_providers):
        target, providers = target_providers
        labels = ", ".join(sorted(providers))
        self.report(
            "indirect_deps",
            f"{owner}: {source} references {reference} supplied by {labels}. "
            f"Add a provider of {target} to {owner}'s deps.",
        )

    def add_source(self, source, node, edges):
        owner = node["owner"]
        direct = set(node["direct"]) | set(node["runtime"]) | set(node["opaque"])
        available = direct | {owner}
        static, possible = edges
        for ref, name in static:
            target = self.uids.get(ref, ref)
            providers = self.resources[target]
            if providers and providers.isdisjoint(available):
                reference = f"{name} ({target})" if name else target
                self._report_indirect(owner, source, reference, (target, providers))
            self._record(owner, providers, direct)
        for ref in possible:
            self._record(owner, self.resources[self.uids.get(ref, ref)], direct)

    def _propagate_uncertainty(self):
        # A referenced script can perform a runtime lookup on the caller's
        # behalf. Follow references back to callers before suggesting removals.
        pending = list(self.uncertain)
        while pending:
            owner = pending.pop()
            callers = self.referenced_by[owner] - self.uncertain
            self.uncertain.update(callers)
            pending.extend(callers)

    def _report_unused_edges(self, owner, unused, owned):
        for dep in sorted(unused):
            # Godot loads descriptors by registration rather than a path
            # from game content. Such a target can be used implicitly.
            if owned[dep] and not any(p.endswith(".gdextension") for p in owned[dep]):
                self.report(
                    "unused_deps",
                    f"{owner}: {dep} has no reference from this target's content. "
                    "Remove it from deps or move it to runtime_deps if it must ship.",
                )

    def report_unused(self, nodes, owned):
        self._propagate_uncertainty()
        for owner, node in sorted(nodes.items()):
            # A source-free bundle exists to compose deps. Its incoming edge
            # likewise expresses shipping intent, even without a path to the bundle.
            if owner in self.uncertain or not owned[owner]:
                continue
            unused = set(node["direct"]) - set(node["runtime"]) - self.used[owner]
            self._report_unused_edges(owner, unused, owned)


def _scan_sources(owners, nodes, content, usage):
    texts, classes, static = content
    for source in sorted(owners):
        source_owners = set(owners[source]).intersection(nodes)
        if not source_owners:
            continue
        extra, possible, opaque = extra_edges(source, texts.get(source, b""), classes)
        edges = sorted(
            (path, name) for path, name in static[source] | extra if path is not None
        )
        if opaque:
            usage.uncertain.update(source_owners)
        for owner in sorted(source_owners):
            usage.add_source(source, nodes[owner], (edges, possible))


def _read_sources(owners, read):
    return {
        path: read(path)
        for path in owners
        if path.rsplit(".", 1)[-1].lower() in TEXT_EXTENSIONS
    }


def check_dependencies(spec, content, report):
    graph = spec["graph"]
    if not graph:
        return
    owners, read, scanned = content
    texts = _read_sources(owners, read)
    uids, classes, references = scanned if scanned is not None else symbols(texts)
    static = _static_edges(uids, references)
    resources, owned = _content_owners(owners)
    nodes = {node["owner"]: node for node in graph}
    if len(nodes) != len(graph):
        raise ValueError(
            f"{spec['owner']}: content target has conflicting direct dependency configurations"
        )
    usage = _DependencyUse(resources, uids, report)
    _scan_sources(owners, nodes, (texts, classes, static), usage)
    usage.report_unused(nodes, owned)
