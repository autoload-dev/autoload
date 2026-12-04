"""Stage desktop products and evaluate fresh markers from the shipped executable."""

import json
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from autoload_rules_godot_tools.bindings import install_bindings
from autoload_rules_godot_tools.godot_version import version_matches
from autoload_rules_godot_tools.pack import digest, read_inventory, relative


def _stage_packs(request):
    base = read_inventory(request["inventory"])
    if "against" in base:
        raise ValueError("the desktop startup pack must contain project settings")
    downloads = []
    inventories = [("game.pck", base)]
    for item in request["downloads"]:
        dlc = read_inventory(item["inventory"])
        if dlc.get("against", base["pck_sha256"]) != base["pck_sha256"]:
            raise ValueError(f"{item['dest']} targets another base pack")
        downloads.append((item, dlc["pck_sha256"]))
        inventories.append((item["dest"], dlc))
    return base, downloads, inventories


def _record_descriptors(packaged, source, entries):
    for entry in entries:
        path = entry["path"]
        if not path.endswith(".gdextension"):
            continue
        expected, previous = packaged.setdefault(path, (entry["sha256"], source))
        if entry["sha256"] != expected:
            raise ValueError(
                f"{path}: conflicting packed descriptor bytes in {previous} and {source}. "
                "Use the same descriptor in every pack that includes it."
            )


def _packed_descriptors(inventories):
    packaged = {}
    for source, inventory in inventories:
        _record_descriptors(packaged, source, inventory["entries"])
    return packaged


def _write_macos_bundle(product, executable):
    # Compatibility with direct stage requests from the original v1 driver.
    (product / "Contents/Resources").mkdir()
    info = {
        "CFBundlePackageType": "APPL",
        "CFBundleExecutable": executable.name,
        "CFBundleName": product.stem,
        "CFBundleInfoDictionaryVersion": "6.0",
        "NSHighResolutionCapable": True,
    }
    (product / "Contents/Info.plist").write_bytes(plistlib.dumps(info))


def _product_copy(root, src, dest):
    target = root / relative(dest)
    if target.exists():
        raise ValueError(f"desktop product path collision: {dest}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, target)
    return target


def _stage_files(executable, request, base, downloads):
    root = executable.parent
    exe = _product_copy(root, request["binary"], executable.name)
    exe.chmod(0o755)
    pck = _product_copy(root, request["pck"], "game.pck")
    if digest(pck.read_bytes()) != base["pck_sha256"]:
        raise ValueError("inventory differs from selected pack")
    for item, expected in downloads:
        if (
            digest(_product_copy(root, item["file"], item["dest"]).read_bytes())
            != expected
        ):
            raise ValueError("download digest mismatch")
    for item in request["data"]:
        _product_copy(root, item["file"], item["dest"])


def _stage_bindings(root, request, packaged):
    bindings = request["bindings"]
    if packaged.keys() != {binding["path"] for binding in bindings}:
        raise ValueError("installed GDExtensions differ from the packed descriptors")
    for binding in bindings:
        expected, source = packaged[binding["path"]]
        if digest(Path(binding["descriptor"]).read_bytes()) != expected:
            raise ValueError(
                f"{binding['path']}: binding descriptor differs from the packed bytes in {source}"
            )
        if request.get("version_file"):
            binding["version"] = json.loads(Path(request["version_file"]).read_bytes())[
                "version"
            ]
    install_bindings(root, bindings, request["tags"])


def stage(request):
    product = Path(request["directory"])
    executable = product / relative(request["executable"])
    root = executable.parent
    base, downloads, inventories = _stage_packs(request)
    packaged = _packed_descriptors(inventories)
    root.mkdir(parents=True, exist_ok=True)
    if "macos" in request["tags"]:
        if executable.relative_to(product).as_posix() == "Contents/MacOS/game":
            _write_macos_bundle(product, executable)
    _stage_files(executable, request, base, downloads)
    _stage_bindings(root, request, packaged)


def _unpack_linux(archive, root):
    with tarfile.open(archive, "r:gz") as product:
        for member in product:
            if not (member.isdir() or member.isfile()):
                raise ValueError(f"unexpected Linux release member: {member.name}")
            relative(member.name)
            product.extract(member, root, filter="data")
    executable = root / "game"
    pack = root / "game.pck"
    return executable, pack


def _unpack_macos(archive, root):
    # ditto preserves symlinks, executable modes and the signed bundle layout.
    with zipfile.ZipFile(archive) as product:
        for member in product.infolist():
            relative(member.filename.rstrip("/"))
    subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, root], check=True)
    apps = list(root.glob("*.app"))
    if len(apps) != 1:
        raise ValueError(
            f"expected a single top-level macOS app in {archive}, got {apps}"
        )
    contents = apps[0] / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    name = info["CFBundleExecutable"]
    app_type = info.get("CFBundlePackageType")
    if relative(name) != Path(name).name or app_type != "APPL":
        raise ValueError("invalid application bundle or CFBundleExecutable")
    executable = contents / "MacOS" / name
    # As in Godot 4.7 ProjectSettings, a dotted executable first tries
    # its basename, then the full executable name under Resources.
    resources = contents / "Resources"
    pack = resources / (Path(name).stem + ".pck")
    if not pack.is_file():
        pack = resources / (name + ".pck")
    return executable, pack


def unpack_product(archive, kind, root):
    root.mkdir()
    if kind == "linux":
        executable, pack = _unpack_linux(archive, root)
    elif kind == "macos":
        executable, pack = _unpack_macos(archive, root)
    else:
        raise ValueError(f"unsupported product archive: {kind}")
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError(f"archive executable is missing or not executable: {executable}")
    return executable, pack


def _check_expectation_header(gate):
    if not isinstance(gate, dict):
        raise ValueError("expected a JSON object")
    unknown = gate.keys() - {"schema", "marker", "equals", "at_least"}
    if unknown:
        raise ValueError(f"unknown expectation fields: {', '.join(sorted(unknown))}")
    schema = gate.get("schema")
    if (type(schema), schema) != (int, 1):
        raise ValueError("expected integer schema 1")


def _expectation_marker(gate):
    marker = gate.get("marker")
    if not isinstance(marker, str) or not marker.startswith("user://"):
        raise ValueError("expected a user:// marker")
    return relative(marker[7:])


def _expected_values(gate):
    equals = gate.get("equals", {})
    if not isinstance(equals, dict):
        raise ValueError("equals must be an object")
    for key, value in equals.items():
        if isinstance(value, (dict, list)):
            raise ValueError(f"equals[{key!r}] must be a JSON scalar")
    return equals


def _expected_floors(gate):
    at_least = gate.get("at_least", {})
    if not isinstance(at_least, dict):
        raise ValueError("at_least must be an object")
    for key, floor in at_least.items():
        if type(floor) not in (int, float):
            raise ValueError(f"at_least[{key!r}] must be a number")
    return at_least


def read_expectation(path):
    try:
        gate = json.loads(path.read_bytes())
        _check_expectation_header(gate)
        return _expectation_marker(gate), _expected_values(gate), _expected_floors(gate)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def _isolated_environment(home):
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("RUNFILES_", "TEST_"))
    }
    env.update(
        HOME=str(home),
        XDG_DATA_HOME=str(home / "data"),
        XDG_CONFIG_HOME=str(home / "config"),
        XDG_CACHE_HOME=str(home / "cache"),
        APPDATA=str(home / "data"),
        LOCALAPPDATA=str(home / "data"),
    )
    return env


def _check_version(executable, expected_version, home, env):
    if not expected_version:
        return
    observed = subprocess.check_output(
        [executable, "--version"], env=env, cwd=home, text=True
    ).strip()
    if not version_matches(observed, expected_version):
        raise ValueError(f"expected Godot {expected_version}, observed {observed}")


def _launch(executable, args, home, env):
    result = subprocess.run(
        [executable, "--headless", "--", *args],
        cwd=home,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    print(result.stdout, flush=True)
    if result.returncode or any("ERROR:" in line for line in result.stdout.splitlines()):
        raise ValueError(f"runtime failed (status {result.returncode})")


def _read_marker(home, marker):
    candidates = [
        p
        for p in home.rglob(Path(marker).name)
        if p.is_file() and p.as_posix().endswith("/" + marker)
    ]
    if len(candidates) != 1:
        raise ValueError(
            f"expected exactly one fresh marker {marker}, found {candidates}"
        )
    actual = json.loads(candidates[0].read_bytes())
    if not isinstance(actual, dict):
        raise ValueError("marker must be an object")
    return actual


def _same_scalar(observed, expected):
    return type(observed) is type(expected) and observed == expected


def _check_marker_values(actual, equals):
    for key, value in equals.items():
        observed = actual.get(key)
        if key not in actual or not _same_scalar(observed, value):
            raise ValueError(f"{key}: expected {value!r}, observed {actual.get(key)!r}")


def _check_marker_floors(actual, at_least):
    for key, floor in at_least.items():
        observed = actual.get(key)
        if type(observed) not in (int, float) or not observed >= floor:
            raise ValueError(
                f"{key}: expected at least {floor!r}, observed {actual.get(key)!r}"
            )


def check(spec, args):
    from python.runfiles import runfiles

    resolver = runfiles.Create()

    def locate(key):
        value = resolver.Rlocation(spec[key])
        if not value:
            raise ValueError(f"missing runfile {spec[key]}")
        return Path(value).absolute()

    marker, equals, at_least = read_expectation(locate("expectation"))
    with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMPDIR")) as temp:
        base = Path(temp)
        executable, selected = unpack_product(
            locate("archive"), spec["kind"], base / "installed game"
        )
        if (
            digest(selected.read_bytes())
            != read_inventory(locate("inventory"))["pck_sha256"]
        ):
            raise ValueError("archive PCK differs from selected pack")
        home = base / "user home"
        home.mkdir()
        env = _isolated_environment(home)
        expected_version = spec.get("version")
        if "version_file" in spec:
            expected_version = json.loads(locate("version_file").read_bytes())["version"]
        _check_version(executable, expected_version, home, env)
        _launch(executable, args, home, env)
        actual = _read_marker(home, marker)
        _check_marker_values(actual, equals)
        _check_marker_floors(actual, at_least)
        print(json.dumps(actual, sort_keys=True))


if __name__ == "__main__":
    check(json.loads(Path(sys.argv[1]).read_bytes()), sys.argv[2:])
