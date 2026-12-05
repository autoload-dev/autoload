"""Match the design's return roles and support labels to configured targets."""

import argparse
import json
from pathlib import Path
import subprocess


_HOST = {
    "godot_engine": [
        "//examples/engine:probe_editor",
        "//examples/engine:probe_template",
    ],
    "godot_prebuilt_engine": ["//tests/editor:engine", "//examples/stock:template"],
    "godot_content_profile": ["//profiles:portable"],
    "godot_content": ["//examples/model:model"],
    "godot_asset_set": ["//examples/editor:gut_addon"],
    "godot_gdextension": ["//examples/platforms:extension"],
    "godot_extension_binding": ["//examples/desktop_extension:binding"],
    "godot_editor_plugin": ["//examples/editor:number_plugin"],
    "godot_import": ["//examples/editor:number"],
    "godot_project": ["//examples/stock:stock"],
    "godot_pack": ["//examples/stock:base"],
    "godot_export_pack": ["//examples/editor:hook_pack"],
    "godot_editor": ["//examples/editor:edit"],
    "godot_test": ["//examples/editor:gut_test"],
    "godot_pack_test": ["//examples/stock:startup_test"],
    "godot_tools_toolchain": ["//toolchains:driver"],
}
_LINUX = {"godot_linux_distribution": ["//examples/linux:game"]}
_IOS = {"godot_apple_link": ["//examples/platforms/ios:runtime"]}
_ANDROID = {
    "godot_android_runtime": ["//examples/platforms/android:runtime"],
    "godot_android_assets": ["//examples/platforms/android:runtime_godot_assets"],
}
_WEB = {"godot_web_distribution": ["//examples/platforms/web:game"]}

# Bazel implementation entry points have public visibility for module/toolchain
# resolution. They are tracked separately from the supported target labels.
_INTERNAL = {
    "//profiles:inherited",
    "//profiles:unset",
    "//toolchains:default",
    "//toolchains:driver",
}


def run(bazel, *args):
    return subprocess.check_output([bazel, *args], text=True)


def observe(bazel, file, labels, flags=()):
    query = "set(" + " ".join(labels) + ")"
    rows = run(
        bazel, "cquery", query, "--output=starlark", f"--starlark:file={file}", *flags
    )
    return {entry["label"]: entry for entry in map(json.loads, rows.splitlines())}


def support_labels(contract, bazel, file):
    expected = {
        key.removeprefix("@autoload_rules_godot"): role
        for key, role in contract["support"].items()
    }
    public = set(
        run(
            bazel,
            "query",
            'attr("visibility", ".*//visibility:public.*", kind("rule", set(//apple:all //profiles:all //toolchains:all)))',
        ).splitlines()
    )
    assert public - _INTERNAL == expected.keys(), (public - _INTERNAL) ^ expected.keys()
    observed = observe(bazel, file, expected)
    for label, role in expected.items():
        row = observed[label]
        if role == "Executable":
            assert row["executable"], row
        else:
            assert ("ToolchainTypeInfo" if role == "ToolchainType" else role) in row[
                "providers"
            ], row


def verify_role(name, expected_signature, rows, contract_providers):
    expected = set(expected_signature.replace(" + ", " | ").split(" | "))
    observed = set()
    for row in rows:
        have = set(row["providers"])
        observed.update(have & contract_providers)
        for intrinsic in ("CcInfo", "ToolchainInfo"):
            if intrinsic in have:
                observed.add(intrinsic)
        if "AndroidLibrary" in expected:
            assert "JavaInfo" in have and any(
                provider.startswith("Android") for provider in have
            ), row
            observed.discard("CcInfo")
            observed.add("AndroidLibrary")
        if "Files" in expected:
            assert row["files"] == ["assets.sparsepck"] and not row["executable"], row
            observed.add("Files")
        if "TestResult" in expected:
            assert row["executable"], row
            observed.add("TestResult")
        if "DefaultInfo" in expected:
            assert "DefaultInfo" in have and (
                row["tree"] if name == "godot_web_distribution" else row["executable"]
            ), row
            observed.add("DefaultInfo")
        if "GodotPackInfo" in have:
            assert (
                row["inventory"] == 1
                and len(row["files"]) == 1
                and row["files"][0].endswith(".pck")
            ), row
        if "GodotDesktopInfo" in have:
            assert row["executable"] and row["distribution"] == 1, row
    assert observed == expected, (name, observed, expected)


def verify_project(bazel, label, default_config, row):
    kind = run(bazel, "query", label, "--output=label_kind").strip()
    assert kind == f"godot_project rule {label}", kind
    package = label.split(":", 1)[0].removeprefix("//")
    expected_config = Path(package) / default_config.removeprefix(":")
    assert row["project_config"] == expected_config.as_posix(), row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bazel", default="bazel")
    parser.add_argument("--android-arg", action="append", default=[])
    args = parser.parse_args()
    here = Path(__file__).parent
    contract = json.loads((here / "contract.json").read_bytes())
    groups = [
        (_HOST, ()),
        (_LINUX, ("--platforms=//examples/linux:linux_x86_64",)),
        (_IOS, ("--platforms=//examples/engine/ports:ios_simulator",)),
        (
            _ANDROID,
            (
                "--extra_toolchains=@androidsdk//:all,@androidndk//:all",
                "--platforms=//examples/engine/ports:android_arm64",
                *args.android_arg,
            ),
        ),
        (_WEB, ("--platforms=//examples/platforms/web:wasm",)),
    ]
    assert {name for probes, _ in groups for name in probes} == contract["rules"].keys()
    observe_file = here / "observe.bzl"
    support_labels(contract, args.bazel, observe_file)
    for probes, flags in groups:
        rows = observe(
            args.bazel,
            observe_file,
            [label for labels in probes.values() for label in labels],
            flags,
        )
        for name, labels in probes.items():
            signature = contract["rules"][name]["returns"]
            verify_role(
                name,
                signature,
                [rows[label] for label in labels],
                set(contract["providers"]),
            )
            if name == "godot_project":
                default_config = contract["rules"][name]["attributes"]["config"][1]
                verify_project(args.bazel, labels[0], default_config, rows[labels[0]])
            if signature == "TestResult":
                assert (
                    run(args.bazel, "query", f"tests({labels[0]})").strip() == labels[0]
                )
    print(
        f"{len(contract['rules'])} return roles and {len(contract['support'])} support labels matched configured targets."
    )


if __name__ == "__main__":
    main()
