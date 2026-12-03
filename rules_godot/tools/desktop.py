"""Stage desktop products and evaluate fresh markers from the shipped executable."""
import json
import os
import plistlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tarfile
import zipfile

from bindings import install_bindings
from godot_version import version_matches
from pack import digest, read_inventory, relative


def stage(request):
    product = Path(request["directory"])
    executable = product / relative(request["executable"])
    root = executable.parent
    root.mkdir(parents=True, exist_ok=True)
    # Compatibility with direct stage requests from the original v1 driver.
    if "macos" in request["tags"] and executable.relative_to(product).as_posix() == "Contents/MacOS/game":
        (product / "Contents/Resources").mkdir()
        info = {
            "CFBundlePackageType": "APPL",
            "CFBundleExecutable": executable.name,
            "CFBundleName": product.stem,
            "CFBundleInfoDictionaryVersion": "6.0",
            "NSHighResolutionCapable": True,
        }
        (product / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    base = read_inventory(request["inventory"])
    if "against" in base:
        raise ValueError("the desktop startup pack must contain project settings")
    inventories = [base]

    def copy(src, dest):
        target = root / relative(dest)
        if target.exists():
            raise ValueError(f"desktop product path collision: {dest}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        return target
    exe = copy(request["binary"], executable.name)
    exe.chmod(0o755)
    pck = copy(request["pck"], "game.pck")
    if digest(pck.read_bytes()) != base["pck_sha256"]:
        raise ValueError("inventory differs from selected pack")
    for item in request["downloads"]:
        dlc = read_inventory(item["inventory"])
        inventories.append(dlc)
        if dlc.get("against", base["pck_sha256"]) != base["pck_sha256"]:
            raise ValueError(f"{item['dest']} targets another base pack")
        if digest(copy(item["file"], item["dest"]).read_bytes()) != dlc["pck_sha256"]:
            raise ValueError("download digest mismatch")
    for item in request["data"]:
        copy(item["file"], item["dest"])
    packaged = {e["path"]: e["sha256"] for inventory in inventories for e in inventory["entries"]
                if e["path"].endswith(".gdextension")}
    bindings = request["bindings"]
    if packaged.keys() != {binding["path"] for binding in bindings}:
        raise ValueError("installed GDExtensions differ from the packed descriptors")
    for binding in bindings:
        if digest(Path(binding["descriptor"]).read_bytes()) != packaged[binding["path"]]:
            raise ValueError(f"{binding['path']}: binding descriptor differs from the packed bytes")
        if request.get("version_file"):
            binding["version"] = json.loads(Path(request["version_file"]).read_bytes())["version"]
    install_bindings(root, bindings, request["tags"])


def unpack_product(archive, kind, root):
    root.mkdir()
    if kind == "linux":
        with tarfile.open(archive, "r:gz") as product:
            for member in product:
                if not (member.isdir() or member.isfile()):
                    raise ValueError(f"unexpected Linux release member: {member.name}")
                relative(member.name)
                product.extract(member, root, filter="data")
        executable = root / "game"
        pack = root / "game.pck"
    elif kind == "macos":
        # ditto preserves symlinks, executable modes and the signed bundle layout.
        with zipfile.ZipFile(archive) as product:
            for member in product.infolist():
                relative(member.filename.rstrip("/"))
        subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, root], check=True)
        apps = list(root.glob("*.app"))
        if len(apps) != 1:
            raise ValueError(f"expected a single top-level macOS app in {archive}, got {apps}")
        contents = apps[0] / "Contents"
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        name = info["CFBundleExecutable"]
        if relative(name) != Path(name).name or info.get("CFBundlePackageType") != "APPL":
            raise ValueError("invalid application bundle or CFBundleExecutable")
        executable = contents / "MacOS" / name
        # As in Godot 4.7 ProjectSettings, a dotted executable first tries
        # its basename, then the full executable name under Resources.
        resources = contents / "Resources"
        pack = resources / (Path(name).stem + ".pck")
        if not pack.is_file():
            pack = resources / (name + ".pck")
    else:
        raise ValueError(f"unsupported product archive: {kind}")
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError(f"archive executable is missing or not executable: {executable}")
    return executable, pack


def check(spec, args):
    from python.runfiles import runfiles
    resolver = runfiles.Create()
    def locate(key):
        value = resolver.Rlocation(spec[key])
        if not value:
            raise ValueError(f"missing runfile {spec[key]}")
        return Path(value).absolute()

    gate = json.loads(locate("expectation").read_bytes())
    marker = gate["marker"]
    if gate["schema"] != 1 or not marker.startswith("user://"):
        raise ValueError("expected schema 1 and a user:// marker")
    marker = relative(marker[7:])
    with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMPDIR")) as temp:
        base = Path(temp)
        executable, selected = unpack_product(locate("archive"), spec["kind"], base / "installed game")
        if digest(selected.read_bytes()) != read_inventory(locate("inventory"))["pck_sha256"]:
            raise ValueError("archive PCK differs from selected pack")
        home = base / "user home"
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RUNFILES_", "TEST_"))}
        env.update(HOME=str(home), XDG_DATA_HOME=str(home / "data"), XDG_CONFIG_HOME=str(home / "config"),
                   XDG_CACHE_HOME=str(home / "cache"), APPDATA=str(home / "data"), LOCALAPPDATA=str(home / "data"))
        expected_version = spec.get("version")
        if "version_file" in spec:
            expected_version = json.loads(locate("version_file").read_bytes())["version"]
        if expected_version:
            observed = subprocess.check_output([executable, "--version"], env=env, cwd=home, text=True).strip()
            if not version_matches(observed, expected_version):
                raise ValueError(f"expected Godot {expected_version}, observed {observed}")
        result = subprocess.run([executable, "--headless", "--", *args], cwd=home, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(result.stdout, flush=True)
        if result.returncode or any("ERROR:" in line for line in result.stdout.splitlines()):
            raise ValueError(f"runtime failed (status {result.returncode})")
        candidates = [p for p in home.rglob(Path(marker).name) if p.is_file() and p.as_posix().endswith("/" + marker)]
        if len(candidates) != 1:
            raise ValueError(f"expected exactly one fresh marker {marker}, found {candidates}")
        actual = json.loads(candidates[0].read_bytes())
        if not isinstance(actual, dict):
            raise ValueError("marker must be an object")
        for key, value in gate.get("equals", {}).items():
            if isinstance(value, (dict, list)) or key not in actual or type(actual[key]) is not type(value) or actual[key] != value:
                raise ValueError(f"{key}: expected {value!r}, observed {actual.get(key)!r}")
        for key, floor in gate.get("at_least", {}).items():
            if type(floor) not in (int, float) or type(actual.get(key)) not in (int, float) or not actual[key] >= floor:
                raise ValueError(f"{key}: expected at least {floor!r}, observed {actual.get(key)!r}")
        print(json.dumps(actual, sort_keys=True))


if __name__ == "__main__":
    check(json.loads(Path(sys.argv[1]).read_bytes()), sys.argv[2:])
