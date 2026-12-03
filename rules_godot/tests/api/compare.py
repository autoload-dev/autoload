"""Check released symbol sets, attributes and provider fields against vertrag.sql."""
import ast
import json
from pathlib import Path
import re
import sys


def stardoc(path):
    rules, providers = {}, {}
    for kind, body in re.findall(r"^(rule_info|func_info|provider_info) \{\n(.*?)^\}", path.read_text(), re.M | re.S):
        name = re.search(r'^  \w+_name: "(.*?)"', body, re.M)[1]
        if kind == "provider_info":
            providers[name] = re.findall(r'  field_info \{\n    name: "(.*?)"', body)
            continue
        attributes = {}
        for attr in re.findall(r"^  (?:attribute|parameter) \{\n(.*?)^  \}", body, re.M | re.S):
            label = re.search(r'    name: "(.*?)"', attr)[1]
            attr_type = re.search(r"^    type: (\w+)$", attr, re.M)
            default = re.search(r'^    default_value: (.*)$', attr, re.M)
            if label not in ("name", "kwargs"):
                attributes[label] = (attr_type[1] if attr_type else None,
                                     json.loads(default[1]) if default else None)
        rules[name] = attributes
    return rules, providers


def android(source):
    # rules_android's own bzl_library is private. Inspect the two definitions
    # directly; their expanded targets run in the native APK and AAB probes.
    rules = {}
    for node in ast.parse(source.read_text()).body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("godot_"):
            params = node.args.args
            defaults = [None] * (len(params) - len(node.args.defaults)) + list(node.args.defaults)
            rules[node.name] = {
                param.arg: (None, json.dumps(ast.literal_eval(default)) if default else None)
                for param, default in zip(params, defaults) if param.arg != "name"
            }
        if (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.startswith("godot_")):
            attrs = next(k.value for k in node.value.keywords if k.arg == "attrs")
            public = {}
            for key, definition in zip(attrs.keys, attrs.values):
                if key.value.startswith("_"):
                    continue
                default = next((kw.value for kw in definition.keywords if kw.arg == "default"), None)
                public[key.value] = (definition.func.attr.upper(), json.dumps(ast.literal_eval(default)) if default else None)
            rules[node.targets[0].id] = public
    return rules


def backing_types(source, declaration):
    def assignments(rows):
        return {
            row.targets[0].id: row.value
            for row in rows
            if isinstance(row, ast.Assign) and isinstance(row.targets[0], ast.Name)
        }

    rows = ast.parse(source.read_text()).body
    definitions = assignments(rows)
    for row in rows:
        if not (isinstance(row, ast.Expr) and isinstance(row.value, ast.Call)
                and isinstance(row.value.func, ast.Name) and row.value.func.id == "load"):
            continue
        label = row.value.args[0].value
        if not label.startswith(":"):
            continue
        loaded = assignments(ast.parse(source.with_name(label[1:]).read_text()).body)
        for arg in row.value.args[1:]:
            if arg.value in loaded:
                definitions.setdefault(arg.value, loaded[arg.value])

    def attrs(expr):
        if isinstance(expr, ast.Name):
            return attrs(definitions[expr.id])
        if (isinstance(expr, ast.DictComp) and isinstance(expr.key, ast.BinOp)
                and isinstance(expr.key.left, ast.Constant) and expr.key.left.value.startswith("_")):
            return {}
        if isinstance(expr, ast.Dict):
            return {key.value: value for key, value in zip(expr.keys, expr.values)}
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "dict":
            result = {}
            for arg in expr.args:
                result.update(attrs(arg))
            for kw in expr.keywords:
                if kw.arg is None:
                    result.update(attrs(kw.value))
                else:
                    result[kw.arg] = kw.value
            return result
        raise ValueError(f"{source}: unsupported attribute declaration {ast.dump(expr)}")

    rule = definitions[declaration]
    members = next((kw.value for kw in rule.keywords if kw.arg == "attrs"), rule)
    return {
        label: expression.func.attr.upper()
        for label, expression in attrs(members).items()
        if not label.startswith("_")
    }


def macro_types(paths):
    result = {}
    mapping = {
        "godot_engine": ("engine", "_SOURCE_ATTRS", {}),
        "godot_prebuilt_engine": ("engine", "_PREBUILT_ATTRS", {"artifact": "deps"}),
        "godot_extension_binding": ("engine", "_binding_rule", {"native": "deps"}),
        "godot_apple_link": ("apple", "_apple_link_rule", {"extensions": "deps"}),
        "godot_android_runtime": ("android", "_runtime", {}),
    }
    for name, (file, declaration, aliases) in mapping.items():
        types = backing_types(paths[file], declaration)
        for public, internal in aliases.items():
            types[public] = types.pop(internal)
        if name == "godot_extension_binding":
            assert types["native"] == "LABEL_LIST", types
            # The facade wraps the singular native label in the Apple aspect's
            # singleton deps list. A configured-target consumer checks the provider.
            types["native"] = "LABEL"
        result[name] = types
    return result


def compare(contract, modules, fields, macros):
    assert set(fields) == set(contract["providers"]), (set(fields), set(contract["providers"]))
    for provider, expected_fields in contract["providers"].items():
        assert sorted(fields[provider]) == sorted(expected_fields), (provider, fields[provider], expected_fields)

    expected_modules = {}
    for name, spec in contract["rules"].items():
        expected_modules.setdefault(spec["module"], set()).add(name)
    assert modules.keys() == expected_modules.keys(), (modules.keys(), expected_modules.keys())
    for module, expected_names in expected_modules.items():
        assert modules[module].keys() == expected_names, (module, modules[module].keys() ^ expected_names)

    for name, spec in contract["rules"].items():
        actual = modules[spec["module"]][name]
        expected = spec["attributes"]
        assert actual.keys() == expected.keys(), (name, actual.keys() ^ expected.keys())
        if name in macros:
            assert macros[name].keys() == expected.keys(), (name, macros[name].keys() ^ expected.keys())
        for attr, (kind, default) in actual.items():
            declared, value = expected[attr]
            wanted = {"bool": "BOOLEAN", "enum": "STRING", "label_keyed_string_dict": "LABEL_STRING_DICT"}.get(declared, declared.upper())
            actual_type = kind if kind else macros[name][attr]
            normalized = {"LABEL_KEYED_STRING_DICT": "LABEL_STRING_DICT"}.get(actual_type, actual_type)
            assert normalized == wanted, (name, attr, actual_type, wanted)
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
    backing = dict(zip(("android", "apple", "engine"), map(Path, sys.argv[2:])))
    modules = {}
    for name, module in {
        "godot": "@autoload_rules_godot//godot:defs.bzl",
        "apple": "@autoload_rules_godot//apple:defs.bzl",
        "toolchain": "@autoload_rules_godot//toolchains:defs.bzl",
    }.items():
        modules[module], _ = stardoc(directory / (name + ".textproto"))
    _, fields = stardoc(directory / "providers.textproto")
    modules["@autoload_rules_godot//android:defs.bzl"] = android(backing["android"])
    compare(contract, modules, fields, macro_types(backing))
    print(f"{len(contract['rules'])} entries, {sum(len(s['attributes']) for s in contract['rules'].values())} attributes and {len(fields)} providers match canonical design.")


if __name__ == "__main__":
    main()
