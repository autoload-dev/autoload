"""Check released symbol sets, attributes and provider fields against the API contract."""

import ast
import json
import re
import sys
from pathlib import Path


def documented(body, indent):
    doc = re.search(rf"^{indent}doc_string: (.*)$", body, re.M)
    return bool(doc and ast.literal_eval(doc[1]).strip())


def _provider_fields(name, body):
    assert documented(body, "  "), (name, "missing provider documentation")
    fields = []
    for field in re.findall(r"^  field_info \{\n(.*?)^  \}", body, re.M | re.S):
        label = re.search(r'    name: "(.*?)"', field)[1]
        assert documented(field, "    "), (name, label, "missing field documentation")
        fields.append(label)
    return fields


def _macro_attribute(kind, label, body):
    if kind != "macro_info" or label == "args":
        return True
    return "    natively_defined: true" not in body


def _documented_attributes(name, body, kind):
    assert documented(body, "  "), (name, "missing API documentation")
    attributes = {}
    nonconfigurable = set()
    for attr in re.findall(
        r"^  (?:attribute|parameter) \{\n(.*?)^  \}", body, re.M | re.S
    ):
        label = re.search(r'    name: "(.*?)"', attr)[1]
        if label == "name":
            continue
        if not _macro_attribute(kind, label, attr):
            continue
        if "    natively_defined: true" not in attr:
            assert documented(attr, "    "), (
                name,
                label,
                "missing attribute documentation",
            )
        attr_type = re.search(r"^    type: (\w+)$", attr, re.M)
        default = re.search(r"^    default_value: (.*)$", attr, re.M)
        attributes[label] = (
            attr_type[1] if attr_type else None,
            json.loads(default[1]) if default else None,
        )
        if re.search(r"^    nonconfigurable: true$", attr, re.M):
            nonconfigurable.add(label)
    return attributes, nonconfigurable


def stardoc(path):
    rules, providers = {}, {}
    source = path.read_text()
    assert re.search(r'^module_docstring: ".+"$', source, re.M), path
    for kind, body in re.findall(
        r"^(rule_info|macro_info|func_info|provider_info) \{\n(.*?)^\}",
        source,
        re.M | re.S,
    ):
        name = re.search(r'^  \w+_name: "(.*?)"', body, re.M)[1]
        if kind == "provider_info":
            providers[name] = _provider_fields(name, body)
            continue
        attributes, nonconfigurable = _documented_attributes(name, body, kind)
        rules[name] = {
            "kind": kind.removesuffix("_info"),
            "attributes": attributes,
            "nonconfigurable": nonconfigurable,
        }
    return rules, providers


def _attribute_settings(definition):
    settings = {kw.arg: kw.value for kw in definition.keywords}
    attr_type = definition.func.attr
    if "default" in settings:
        default = ast.literal_eval(settings["default"])
    else:
        default = {"label_list": [], "string_list": []}.get(attr_type)
    configurable = ast.literal_eval(settings.get("configurable", ast.Constant(True)))
    mandatory = ast.literal_eval(settings.get("mandatory", ast.Constant(False)))
    formatted = "None" if default is None else json.dumps(default)
    return (attr_type.upper(), None if mandatory else formatted), configurable


def _stock_docs(path):
    source = path.read_text()
    assert re.search(r'^module_docstring: ".+"$', source, re.M), path
    extension = re.search(r"^module_extension_info \{\n(.*?)^\}", source, re.M | re.S)[1]
    assert '  extension_name: "stock"' in extension
    assert documented(extension, "  "), "missing stock extension documentation"
    tag = re.search(r"^  tag_class \{\n(.*?)^  \}", extension, re.M | re.S)[1]
    assert '    tag_name: "editors"' in tag
    assert documented(tag, "    "), "missing stock.editors tag documentation"
    for attr in re.findall(r"^    attribute \{\n(.*?)^    \}", tag, re.M | re.S):
        assert documented(attr, "      "), ("missing stock.editors attribute docs", attr)


def _assert_source_doc(keywords, name):
    doc = next((kw.value for kw in keywords if kw.arg == "doc"), None)
    assert isinstance(doc, ast.Constant) and doc.value.strip(), (
        name,
        "missing documentation",
    )


def _android_attributes(declarations):
    attributes = {}
    nonconfigurable = set()
    excluded = set()
    for key, definition in zip(declarations.keys, declarations.values):
        if key.value.startswith("_"):
            continue
        if isinstance(definition, ast.Constant) and definition.value is None:
            excluded.add(key.value)
            continue
        _assert_source_doc(definition.keywords, key.value)
        attributes[key.value], configurable = _attribute_settings(definition)
        if not configurable:
            nonconfigurable.add(key.value)
    return attributes, nonconfigurable, excluded


def _android_rule(node):
    _assert_source_doc(node.value.keywords, node.targets[0].id)
    options = {kw.arg: kw.value for kw in node.value.keywords}
    attributes, nonconfigurable, excluded = _android_attributes(options["attrs"])
    rule = {
        "kind": node.value.func.id,
        "attributes": attributes,
        "nonconfigurable": nonconfigurable,
    }
    if "inherit_attrs" in options:
        rule["inherit_attrs"] = options["inherit_attrs"].id
        rule["excluded_inherited_attrs"] = excluded
    return rule


def android(source):
    # rules_android's Starlark library target is private. Inspect the local
    # declarations; the actual native Android targets exercise the inherited
    # schema and expand the symbolic macro with Bazel.
    rules = {}
    for node in ast.parse(source.read_text()).body:
        if not isinstance(node, ast.Assign):
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and target.id.startswith("godot_"):
            rules[target.id] = _android_rule(node)
    return rules


def compare(contract, modules, fields):
    assert set(fields) == set(contract["providers"]), (
        set(fields),
        set(contract["providers"]),
    )
    for provider, expected_fields in contract["providers"].items():
        assert sorted(fields[provider]) == sorted(expected_fields), (
            provider,
            fields[provider],
            expected_fields,
        )

    expected_modules = {}
    for name, spec in contract["rules"].items():
        expected_modules.setdefault(spec["module"], set()).add(name)
    assert modules.keys() == expected_modules.keys(), (
        modules.keys(),
        expected_modules.keys(),
    )
    for module, expected_names in expected_modules.items():
        assert modules[module].keys() == expected_names, (
            module,
            modules[module].keys() ^ expected_names,
        )

    for name, spec in contract["rules"].items():
        info = modules[spec["module"]][name]
        kind = spec.get("kind", "rule")
        assert info["kind"] == kind, (name, info["kind"], kind)
        if kind == "macro":
            assert info["nonconfigurable"] == set(spec.get("nonconfigurable", [])), (
                name,
                info["nonconfigurable"],
            )
        if "inherit_attrs" in spec:
            assert info["inherit_attrs"] == spec["inherit_attrs"], (
                name,
                info["inherit_attrs"],
            )
            assert info["excluded_inherited_attrs"] == set(
                spec["excluded_inherited_attrs"]
            ), (name, info["excluded_inherited_attrs"])
        actual = info["attributes"]
        expected = spec["attributes"]
        assert actual.keys() == expected.keys(), (name, actual.keys() ^ expected.keys())
        for attr, (attr_type, default) in actual.items():
            declared, value = expected[attr]
            wanted = {
                "bool": "BOOLEAN",
                "enum": "STRING",
                "label_keyed_string_dict": "LABEL_STRING_DICT",
            }.get(declared, declared.upper())
            normalized = {"LABEL_KEYED_STRING_DICT": "LABEL_STRING_DICT"}.get(
                attr_type, attr_type
            )
            assert normalized == wanted, (name, attr, attr_type, wanted)
            effective_default = {
                "Pflicht": None,
                "Pflicht, ≥1": None,
                "aus lokalem Descriptor": '""',
                "aus Template, falls vorhanden": "None",
                "vom Pack, direkt portable": "None",
                "—": "None",
                # The initializer sets the caller-relative default when declaring a
                # target. check_analysis.py verifies it through the public entry point.
                ":project.godot": "None",
                "@autoload_rules_godot//profiles:portable": '"//profiles:portable"',
            }.get(value, value)
            assert default == effective_default, (name, attr, default, effective_default)


def main():
    directory = Path(sys.argv[1]).parent
    contract = json.loads((directory / "contract.json").read_bytes())
    modules = {}
    for name, module in {
        "godot": "@autoload_rules_godot//godot:defs.bzl",
        "apple": "@autoload_rules_godot//apple:defs.bzl",
        "toolchain": "@autoload_rules_godot//toolchains:defs.bzl",
    }.items():
        modules[module], _ = stardoc(directory / (name + ".textproto"))
    _, fields = stardoc(directory / "providers.textproto")
    _stock_docs(directory / "stock.textproto")
    modules["@autoload_rules_godot//android:defs.bzl"] = android(Path(sys.argv[2]))
    compare(contract, modules, fields)
    print(
        f"{len(contract['rules'])} entries, {sum(len(s['attributes']) for s in contract['rules'].values())} attributes and {len(fields)} providers match canonical design."
    )


if __name__ == "__main__":
    main()
