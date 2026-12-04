"""Assemble the upload directory from declared Web distribution inputs."""

from hashlib import file_digest
from html import escape
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

from autoload_rules_godot_tools.bindings import destination, install_bindings
from autoload_rules_godot_tools.wasm import TAG, metadata


def add_file(root, source, destination):
    target = root / destination
    if target.exists():
        raise ValueError(f"duplicate Web distribution destination: {destination}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def verify_packs(packs, extensions):
    packaged_descriptors = {}
    base = None
    for pack in packs:
        metadata = json.loads(Path(pack["inventory"]).read_text())
        if metadata["schema"] != 1:
            raise ValueError(f"{pack['inventory']}: unsupported Godot inventory schema")
        with Path(pack["pck"]).open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        if digest != metadata["pck_sha256"]:
            raise ValueError(f"{pack['pck']}: PCK bytes do not match the inventory")
        if base is None:
            if "against" in metadata:
                raise ValueError(f"{pack['pck']}: Web base PCK is a DLC")
            base = digest
        elif metadata.get("against", base) != base:
            raise ValueError(f"{pack['pck']}: DLC was qualified against another base PCK")
        for entry in metadata["entries"]:
            if entry["path"].endswith(".gdextension"):
                packaged_descriptors.setdefault(entry["path"], set()).add(entry["sha256"])

    for binding in extensions:
        with Path(binding["descriptor"]).open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        if packaged_descriptors.pop(binding["path"], set()) != {digest}:
            raise ValueError(
                f"{binding['path']}: packed descriptor does not match the Web binding"
            )
    if packaged_descriptors:
        raise ValueError(
            f"unbound descriptors in Web PCKs: {', '.join(sorted(packaged_descriptors))}"
        )


def module_metadata(path, request):
    module = metadata(path)
    if (module.dylink, module.shared_memory) != (request["dlink"], request["threads"]):
        raise ValueError(
            f"{path.name}: WASM does not match the template dlink and thread modes"
        )
    return module


def import_key(namespace, name):
    # The Emscripten side-module loader uses the same symbol table for both.
    return ("env" if namespace == "wasi_snapshot_preview1" else namespace, name)


def publish_exports(module, available):
    for name, kind in module.exports.items():
        # Emscripten keeps the first definition, including a non-tag symbol
        # that already occupies a subsequently exported tag's name.
        available.setdefault(("env", name), kind)


def load_side_module(path, request, available):
    module = module_metadata(path, request)
    missing = [
        f"{namespace}.{name}"
        for (namespace, name), kind in module.imports.items()
        if kind == TAG and available.get(import_key(namespace, name)) != TAG
    ]
    if missing:
        imports = ", ".join(sorted(missing))
        raise ValueError(
            f"{path.name}: template {request['template']} lacks required WASM exception tags: {imports}"
        )
    publish_exports(module, available)


def main(request_path):
    request = json.loads(Path(request_path).read_text())
    version = request["version"]
    if request["version_file"]:
        version = json.loads(Path(request["version_file"]).read_text())["version"]
    for binding in request["extensions"]:
        binding["version"] = version
    verify_packs(request["packs"], request["extensions"])
    root = Path(request["output"])
    root.mkdir(parents=True, exist_ok=True)
    for name, source in request["files"].items():
        add_file(root, source, name)

    executable = request["executable"]
    main_module = module_metadata(root / (executable + ".wasm"), request)
    available = {import_key(*key): kind for key, kind in main_module.imports.items()}
    for declaration in request["loader_tags"]:
        namespace, _, name = declaration.partition(":")
        if not namespace or not name:
            raise ValueError(
                f"expected web:js-tag:<module>:<name>, got web:js-tag:{declaration}"
            )
        if available.setdefault(import_key(namespace, name), TAG) != TAG:
            raise ValueError(
                f"{request['template']}: loader tag {declaration} conflicts with a main WASM import"
            )
    publish_exports(main_module, available)
    if request["dlink"]:
        load_side_module(root / (executable + ".side.wasm"), request, available)

    extensions = []
    tags = request["tags"]
    with tempfile.TemporaryDirectory() as work:
        staging = Path(work)
        install_bindings(staging, request["extensions"], tags)
        for binding in request["extensions"]:
            installed = staging / destination(binding, tags)
            load_side_module(installed, request, available)
            add_file(root, installed, installed.name)
            extensions.append(installed.name)

    config = {
        "executable": executable,
        "mainPack": executable + ".pck",
        "gdextensionLibs": extensions,
    }
    threads = json.dumps(request["threads"])
    config_js = json.dumps(config, sort_keys=True).replace("<", "\\u003c")
    downloads = json.dumps(request["downloads"]).replace("<", "\\u003c")
    (root / "godot-config.js").write_text(
        f"globalThis.GODOT_CONFIG = {config_js};\n"
        f"globalThis.GODOT_THREADS_ENABLED = {threads};\n"
        f"globalThis.GODOT_DOWNLOADS = {downloads};\n"
    )
    html = Path(request["shell"]).read_text()
    if "$GODOT_CONFIG" in html:
        substitutions = {
            "CONFIG": config_js,
            "THREADS_ENABLED": threads,
            "URL": escape(executable + ".js", quote=True),
            "PROJECT_NAME": "Godot",
            "SPLASH_COLOR": "#000",
            "HEAD_INCLUDE": "",
            "SPLASH_CLASSES": "",
            "SPLASH": "data:,",
        }
        html = re.sub(r"\$GODOT_([A-Z_]+)", lambda match: substitutions[match[1]], html)
    else:
        script = '<script src="godot-config.js"></script>\n'
        head = re.search(r"<head(?:\s[^>]*)?>", html, re.IGNORECASE)
        doctype = re.match(r"\s*<!doctype[^>]*>", html, re.IGNORECASE)
        start = head or doctype
        insertion = start.end() if start else 0
        html = html[:insertion] + "\n" + script + html[insertion:]
    (root / "index.html").write_text(html)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Godot Web distribution: {error}")
