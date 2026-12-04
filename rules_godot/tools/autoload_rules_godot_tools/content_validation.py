"""Check the direct Bazel content graph and run Godot's GDScript compiler."""

from collections import defaultdict
import hashlib
from pathlib import Path
import re
import sys
import tempfile

from autoload_rules_godot_tools.pack import (
    _GD_TOKEN,
    _gd_symbols,
    _literal,
    _script_address,
    _settings,
    symbols,
)


# Formats whose data cannot itself address other project resources.
_LEAF_EXTENSIONS = {
    "bmp",
    "dds",
    "exr",
    "flac",
    "gif",
    "ico",
    "jpeg",
    "jpg",
    "mp3",
    "ogg",
    "otf",
    "png",
    "qoi",
    "tga",
    "ttf",
    "uid",
    "wav",
    "webp",
    "woff",
    "woff2",
}
_RUNTIME_LOOKUPS = {
    "DirAccess",
    "FileAccess",
    "ResourceUID",
    "call",
    "call_deferred",
    "get_as_text",
    "load_resource_pack",
    "load_threaded_get",
    "load_threaded_request",
}
_RESOURCE_CALLS = {"change_scene_to_file", "load", "preload"}
_FILE_READS = {
    "file_exists",
    "get_file_as_bytes",
    "get_file_as_string",
    "get_md5",
    "get_sha256",
}
_LOCAL_DECLARATIONS = {"class", "const", "enum", "for", "func", "signal", "var"}
_TEXT_EXTENSIONS = {
    "gd",
    "gdshader",
    "gdshaderinc",
    "godot",
    "import",
    "remap",
    "tscn",
    "tres",
    "uid",
}
_EMBEDDED_GDSCRIPT = re.compile(
    rb'(?m)^(?:\xef\xbb\xbf)?[ \t]*\[(?:sub_resource|gd_resource)(?:[ \t]+\w+[ \t]*=[ \t]*"(?:\\.|[^"\\\r\n])*")*'
    rb'[ \t]+type[ \t]*=[ \t]*"GDScript"(?=[ \t\]])'
)


def _literal_path(token, source):
    try:
        return _script_address(_literal(token), source)
    except ValueError:
        # Keep unfamiliar or computed paths outside the static contract.
        return None


def _script_edges(text, source, classes):
    tokens = [
        m for m in _GD_TOKEN.finditer(text) if m.lastgroup not in ("space", "comment")
    ]
    words = [token[0] for token in tokens]
    _, _, base = _gd_symbols(text, source)
    static = set()
    possible = {classes[word]["path"] for word in words if word in classes}
    shadowed = {
        word
        for index, word in enumerate(words)
        if index and words[index - 1] in _LOCAL_DECLARATIONS
    }
    # A script base can define a same-named type alias. In that case only
    # top-level inheritance and path references are conclusive here.
    script_base = base and (base[0] == "path" or base[1] in classes)
    uncertain = False
    if base and base[0] == "name" and base[1] in classes:
        static.add((classes[base[1]]["path"], base[1]))
    for index, token in enumerate(tokens):
        word = words[index]
        if token.lastgroup == "string":
            if re.match(r"""^['"](?:res|uid)://""", word):
                if path := _literal_path(word, source):
                    possible.add(path)
                else:
                    uncertain = True
            continue
        if word in _RUNTIME_LOOKUPS:
            uncertain = True
        if word in classes and word not in shadowed and not script_base and index:
            explicit_type = words[index - 1] in ("->", "as", "is")
            declared_type = (
                index >= 3
                and words[index - 3] in ("var", "const")
                and words[index - 1] == ":"
            )
            if explicit_type or declared_type:
                static.add((classes[word]["path"], word))
        receiver = words[max(index - 2, 0) : index]
        file_read = word in _FILE_READS and receiver == ["FileAccess", "."]
        icon = word == "icon" and index and words[index - 1] == "@"
        if (word not in _RESOURCE_CALLS and not file_read and not icon) or words[
            index + 1 : index + 2
        ] != ["("]:
            continue
        literal = (
            index + 3 < len(tokens)
            and tokens[index + 2].lastgroup == "string"
            and words[index + 3] in (")", ",")
        )
        path = _literal_path(words[index + 2], source) if literal else None
        member = index and words[index - 1] == "."
        known_receiver = (
            word in ("load", "preload")
            and not member
            or word == "load"
            and receiver == ["ResourceLoader", "."]
            or word == "change_scene_to_file"
            and words[max(index - 4, 0) : index] == ["get_tree", "(", ")", "."]
            or file_read
            or icon
        )
        if path and known_receiver:
            static.add((path, ""))
        elif path:
            possible.add(path)
        else:
            uncertain = True
    return static, possible, uncertain


def _resource_strings(text, source):
    paths = set()
    for token in _GD_TOKEN.finditer(text):
        if token.lastgroup != "string" or not re.match(
            r"""^['"]\*?(?:res|uid)://""", token[0]
        ):
            continue
        raw = token[0]
        if raw[1] == "*":
            raw = raw[0] + raw[2:]
        if path := _literal_path(raw, source):
            paths.add(path)
    return paths


def _extra_edges(source, data, classes):
    kind = source.rsplit(".", 1)[-1].lower()
    if kind in _LEAF_EXTENSIONS or source.startswith("res://.godot/"):
        return set(), set(), False
    if kind == "gd":
        return _script_edges(data.decode("utf-8-sig"), source, classes)
    if kind in ("gdshader", "gdshaderinc"):
        text = re.sub(r"/\*.*?\*/", "", data.decode("utf-8-sig"), flags=re.DOTALL)
        paths = {
            (_literal_path(token, source), "")
            for token in re.findall(r'(?m)^\s*#\s*include\s+("[^"\n]*")', text)
        }
        return paths, set(), any(path is None for path, _ in paths)
    if kind in ("tscn", "tres"):
        # An embedded script can discover resources outside the ext_resource table.
        opaque = bool(
            _EMBEDDED_GDSCRIPT.search(data)
            or re.search(rb'(?m)^\[sub_resource type="CSharpScript"', data)
        )
        return set(), _resource_strings(data.decode("utf-8-sig"), source), opaque
    if kind in ("import", "remap"):
        return set(), set(), False
    if kind == "godot":
        text = data.decode("utf-8-sig")
        # Project settings also carry resource paths in arrays and custom keys.
        # Count those as possible uses. Main scenes and autoloads are in symbols().
        return set(), _resource_strings(text, source), False
    # Binary scenes/resources and arbitrary loaders/config formats are opaque.
    return set(), set(), True


class ContentValidation:
    def __init__(self, spec):
        self.spec = spec
        self.modes = spec["modes"]
        if self.modes.keys() != {
            "gdscript_errors",
            "indirect_deps",
            "unused_deps",
        } or any(level not in ("error", "warn", "off") for level in self.modes.values()):
            raise ValueError(f"{spec['owner']}: invalid content validation modes")
        self.failures = []

    def report(self, check, message):
        level = self.modes[check]
        if level == "error":
            self.failures.append(f"[{check}] {message}")
        elif level == "warn":
            print(f"WARNING: [{check}] {message}", file=sys.stderr, flush=True)

    def dependencies(self, owners, read, scanned=None):
        graph = self.spec["graph"]
        if not graph:
            return
        texts = {
            path: read(path)
            for path in owners
            if path.rsplit(".", 1)[-1].lower() in _TEXT_EXTENSIONS
        }
        uids, classes, references = scanned if scanned is not None else symbols(texts)
        static = defaultdict(set)
        for ref in references:
            target = ref.get("uid", ref["path"])
            static[ref["source"]].add((uids.get(target, ref["path"]), ""))

        resources = defaultdict(set)
        owned = defaultdict(set)
        for path, labels in owners.items():
            logical = path.removesuffix(".import").removesuffix(".remap")
            resources[logical].update(labels)
            for label in labels:
                owned[label].add(path)

        used = defaultdict(set)
        uncertain = set()
        referenced_by = defaultdict(set)
        nodes = {node["owner"]: node for node in graph}
        if len(nodes) != len(graph):
            raise ValueError(
                f"{self.spec['owner']}: content target has conflicting direct dependency configurations"
            )
        for source in sorted(owners):
            source_owners = set(owners[source]).intersection(nodes)
            if not source_owners:
                continue
            extra, possible, opaque = _extra_edges(
                source, texts.get(source, b""), classes
            )
            edges = static[source] | extra
            if opaque:
                uncertain.update(source_owners)
            for owner in sorted(source_owners):
                node = nodes[owner]
                direct = set(node["direct"]) | set(node["runtime"]) | set(node["opaque"])
                available = direct | {owner}
                for ref, name in sorted(
                    (path, name) for path, name in edges if path is not None
                ):
                    target = uids.get(ref, ref)
                    providers = resources[target]
                    if providers and providers.isdisjoint(available):
                        labels = ", ".join(sorted(providers))
                        reference = f"{name} ({target})" if name else target
                        self.report(
                            "indirect_deps",
                            f"{owner}: {source} references {reference} supplied by {labels}. "
                            f"Add a provider of {target} to {owner}'s deps.",
                        )
                    used[owner].update(providers & direct)
                    for provider in providers:
                        referenced_by[provider].add(owner)
                for ref in possible:
                    providers = resources[uids.get(ref, ref)]
                    used[owner].update(providers & direct)
                    for provider in providers:
                        referenced_by[provider].add(owner)

        # A referenced script can perform a runtime lookup on the caller's
        # behalf. Follow references back to callers before suggesting removals.
        pending = list(uncertain)
        while pending:
            owner = pending.pop()
            callers = referenced_by[owner] - uncertain
            uncertain.update(callers)
            pending.extend(callers)

        for owner, node in sorted(nodes.items()):
            # A source-free bundle exists to compose deps. Its incoming edge
            # likewise expresses shipping intent, even without a path to the bundle.
            if owner in uncertain or not owned[owner]:
                continue
            for dep in sorted(set(node["direct"]) - set(node["runtime"]) - used[owner]):
                # Godot loads descriptors by registration rather than a path
                # from game content. Such a target can be used implicitly.
                if owned[dep] and not any(p.endswith(".gdextension") for p in owned[dep]):
                    self.report(
                        "unused_deps",
                        f"{owner}: {dep} has no reference from this target's content. "
                        "Remove it from deps or move it to runtime_deps if it must ship.",
                    )

    def scripts(
        self,
        owners,
        editor,
        *,
        root=None,
        payloads=None,
        base_inventory=None,
        bindings=(),
    ):
        if self.modes["gdscript_errors"] == "off":
            return
        read = (
            payloads.__getitem__
            if root is None
            else lambda path: (root / path[6:]).read_bytes()
        )
        scripts = sorted(
            path
            for path in owners
            if not path.startswith("res://.godot/")
            and (
                path.endswith(".gd")
                or path.endswith((".tscn", ".tres"))
                and _EMBEDDED_GDSCRIPT.search(read(path))
            )
        )
        if not scripts:
            return
        if error := self.spec.get("editor_capability_error"):
            raise ValueError(error)

        base_pck = self.spec.get("base_pck")
        if base_inventory is not None:
            if not base_pck:
                raise ValueError(
                    f"{self.spec['owner']}: GDScript validation requires the base project. "
                    "Set validation_base to the PCK matching the archived against inventory."
                )
            with Path(base_pck).open("rb") as handle:
                if (
                    hashlib.file_digest(handle, "sha256").hexdigest()
                    != base_inventory["pck_sha256"]
                ):
                    raise ValueError(
                        f"{self.spec['owner']}: the validation base PCK does not match the against inventory."
                    )

        from autoload_rules_godot_tools.editor import _install_editor_bindings
        from autoload_rules_godot_tools.gdscript_validation import (
            analyze,
            containing_resource,
        )
        from autoload_rules_godot_tools.pack import inspect_pck

        with tempfile.TemporaryDirectory(
            prefix="godot-validate-", dir=Path.cwd()
        ) as temp:
            scratch = Path(temp)
            if root is None:
                project = scratch / "project"
                project.mkdir()
                staged = dict(inspect_pck(base_pck), **payloads) if base_pck else payloads
                for path, data in staged.items():
                    destination = project / path[6:]
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(data)
                if bindings:
                    _install_editor_bindings(
                        project,
                        self.spec,
                        lambda p: Path(p).absolute(),
                        staged,
                        require_all=False,
                    )
            else:
                project = root
            config = project / "project.godot"
            if not config.exists():
                # Godot detects the editor project by this path. Its settings
                # loader prefers project.binary when the base was exported.
                config.write_text("config_version=5\n", encoding="utf-8")
            try:
                diagnostics = analyze(editor, project, scripts, scratch)
            except (OSError, ValueError) as error:
                raise ValueError(f"{self.spec['owner']}: {error}") from error
            for path, line, message in diagnostics:
                source = containing_resource(path)
                if source not in owners:
                    continue
                labels = ", ".join(owners[source])
                self.report(
                    "gdscript_errors",
                    f"{labels}: {path}:{line}: {message} Correct the script's GDScript types or syntax.",
                )

    def finish(self):
        if self.failures:
            raise ValueError("\n".join(self.failures))
