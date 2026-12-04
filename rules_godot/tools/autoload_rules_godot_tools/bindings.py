"""Resolve explicit Godot library selectors for a configured native host."""

import json
from pathlib import Path
import shutil
import re

from autoload_rules_godot_tools.native_symbols import verify_library
from autoload_rules_godot_tools.wasm import exports as wasm_exports


_ABI_FEATURES = {
    "arm32": ["32", "arm32", "arm"],
    "arm64": ["64", "arm64", "arm"],
    "arm64e": ["64", "arm64", "arm"],
    "ppc64le": ["64", "ppc64", "ppc"],
    "riscv64": ["64", "riscv"],
    "x86_32": ["32", "x86_32", "x86"],
    "x86_64": ["64", "x86_64", "x86"],
}


def native_features(
    platform, abi, variant, capabilities=(), *, precision=None, simulator=False
):
    """Features published by OS.has_feature for a statically-known native host."""
    if abi not in _ABI_FEATURES:
        raise ValueError(f"unsupported native Godot ABI {abi}")
    features = {platform, *_ABI_FEATURES[abi]}
    precision = precision or (
        "double" if "precision:double" in capabilities else "single"
    )
    features.add(precision)
    if variant == "editor":
        features.update(("editor", "debug"))
    else:
        features.update(("template", variant, variant.removeprefix("template_")))
    if platform in ("linux", "macos", "windows"):
        features.add("pc")
    if platform in ("android", "ios"):
        features.update(("mobile", "system_fonts"))
    if platform == "macos":
        features.update(("system_fonts", "universal"))
    if platform == "android":
        features.update(
            {
                "arm64": ("arm64-v8a",),
                "arm32": ("armv7", "armv7a", "armeabi", "armeabi-v7a"),
            }.get(abi, ())
        )
    if platform == "ios" and simulator:
        features.add("simulator")
    features.update(
        cap.removeprefix("feature:") for cap in capabilities if cap.startswith("feature:")
    )
    return sorted(features)


def _relative(value):
    if any(v in ("", ".", "..") for v in value.split("/")) or any(
        v in value for v in ("\\", ":", "\0")
    ):
        raise ValueError(f"unsafe GDExtension destination {value!r}")
    return value


class _DescriptorValue:
    """Track Variant string and container boundaries across ConfigFile lines."""

    def __init__(self):
        self.stack = []
        self.quoted = False
        self.escaped = False

    def append(self, text):
        brackets = {"(": ")", "[": "]", "{": "}"}
        for index, character in enumerate(text):
            if self.quoted:
                if self.escaped:
                    self.escaped = False
                elif character == "\\":
                    self.escaped = True
                elif character == '"':
                    self.quoted = False
            elif character == ";":
                return text[:index]
            elif character == '"':
                self.quoted = True
            elif character in brackets:
                self.stack.append(brackets[character])
            elif character in brackets.values():
                if not self.stack or self.stack.pop() != character:
                    raise ValueError(f"unmatched {character!r} in Variant value")
        return text

    def complete(self):
        return not (self.quoted or self.stack)


def _descriptor(path):
    sections = {}
    section = None
    pending = None
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for line_number, source in enumerate(lines, 1):
        try:
            if pending is None:
                line = source.strip()
                if not line or line.startswith(";"):
                    continue
                tag = re.fullmatch(r"\[([^\[\]]+)\]\s*(?:;.*)?", line)
                if tag:
                    section = sections.setdefault(tag[1].strip(), {})
                    continue
                key, equals, payload = line.partition("=")
                if not equals or section is None or not key.strip():
                    raise ValueError("expected a section or a key = value assignment")
                key = key.strip()
                if key.startswith('"'):
                    key = json.loads(key)
                if key in section:
                    raise ValueError(f"duplicate key {key!r}")
                pending = _DescriptorValue()
                start = line_number
                values = []
            else:
                payload = source
            values.append(pending.append(payload))
            if pending.complete():
                value = "\n".join(values).strip()
                if not value:
                    raise ValueError(f"missing value for {key!r}")
                section[key] = value, start
                pending = None
        except ValueError as error:
            raise ValueError(f"{path}:{line_number}: {error}") from error
    if pending is not None:
        raise ValueError(f"{path}:{start}: unterminated Variant value")
    return sections


def _descriptor_scalar(path, name, pair, *, version=False):
    if pair is None:
        raise ValueError(f"{path}: missing {name}")
    value, line = pair
    try:
        if version and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
            # ConfigFile converts an unquoted decimal to a float before String().
            return str(float(value)) if "." in value else str(int(value))
        decoded = json.loads(value)
        if isinstance(decoded, str):
            return decoded
    except ValueError:
        pass
    raise ValueError(
        f"{path}:{line}: expected a {'version' if version else 'string'} for {name}"
    )


def destination(spec, tags):
    path = Path(spec["descriptor"])
    cfg = _descriptor(path)
    config = cfg.get("configuration", {})

    def version_parts(value, fill):
        parts = value.split(".")
        if not 1 <= len(parts) <= 3 or not all(v.isdigit() for v in parts):
            raise ValueError(f"{spec['path']}: invalid Godot version {value}")
        return tuple(int(v) for v in parts) + (fill,) * (3 - len(parts))

    minimum = version_parts(
        _descriptor_scalar(
            path,
            "compatibility_minimum",
            config.get("compatibility_minimum"),
            version=True,
        ),
        0,
    )
    maximum = version_parts(
        _descriptor_scalar(
            path,
            "compatibility_maximum",
            config.get("compatibility_maximum", ('"9999"', 0)),
            version=True,
        ),
        9999,
    )
    if minimum < (4, 1, 0) or maximum < minimum:
        raise ValueError(
            f"{spec['path']}: invalid compatibility range {minimum} to {maximum}"
        )
    if spec.get("version"):
        match = re.match(r"^([0-9]+(?:\.[0-9]+){0,2})(?:[.-]|$)", spec["version"])
        if not match or not minimum <= version_parts(match[1], 0) <= maximum:
            raise ValueError(f"{spec['path']}: incompatible with Godot {spec['version']}")
    declared = _descriptor_scalar(path, "entry_symbol", config.get("entry_symbol"))
    if declared != spec["entry_symbol"]:
        raise ValueError(
            f"{spec['path']}: descriptor entry_symbol {declared} differs from {spec['entry_symbol']}"
        )
    choices = [
        (key, [tag.strip() for tag in key.split(".")], value)
        for key, value in cfg.get("libraries", {}).items()
    ]
    matches = [
        (len(keys), key, value) for key, keys, value in choices if set(keys) <= set(tags)
    ]
    if not matches:
        raise ValueError(f"{spec['path']}: no library matches host tags {tags}")
    _, key, value = max(matches, key=lambda match: match[0])
    selected = _descriptor_scalar(path, "libraries/" + key, value)
    if selected.startswith("res://"):
        return _relative(selected[6:])
    parent = spec["path"][6:].rpartition("/")[0]
    return _relative((parent + "/" if parent else "") + selected)


def install_bindings(root, specs, tags):
    for spec in specs:
        dest = Path(root) / destination(spec, tags)
        binary = Path(spec["native"])
        if spec["mode"] == "wasm_side_module" and spec[
            "entry_symbol"
        ] not in wasm_exports(binary):
            raise ValueError(f"{binary}: missing WASM export {spec['entry_symbol']}")
        if spec["mode"] == "shared":
            platform = next(
                (tag for tag in tags if tag in ("linux", "android", "macos", "windows")),
                None,
            )
            if platform is None:
                raise ValueError(
                    f"{binary}: cannot identify a shared library platform in {tags}"
                )
            verify_library(binary, platform, spec["target_abi"], spec["entry_symbol"])
        if dest.exists():
            raise ValueError(f"binding destination already populated: {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(binary, dest)

        for source, path in spec.get("companions", {}).items():
            companion = Path(root) / _relative(path)
            if companion.exists():
                raise ValueError(f"companion destination already populated: {companion}")
            companion.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, companion)
