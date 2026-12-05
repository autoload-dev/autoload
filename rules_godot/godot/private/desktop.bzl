"""Assemble runnable desktop products and exercise their normal startup scene."""

load("@rules_apple//apple:providers.bzl", "AppleBundleInfo")
load("@rules_cc//cc:find_cc_toolchain.bzl", "CC_TOOLCHAIN_TYPE")
load("//godot:providers.bzl", "GodotBindingInfo", "GodotDesktopInfo", "GodotPackInfo", "GodotTemplateInfo")
load(":content.bzl", "DRIVER", "action", "path", "single")
load(":engine.bzl", "LinuxTemplateDataInfo")
load(":features.bzl", "TARGET_CPU_ATTRS", "target_abi", "template_features")

visibility("//godot/...")

_EngineIdentityInfo = provider("Engine identity carried by a desktop distribution.", fields = ["version", "version_file"])
_CC_TOOLCHAIN = Label(CC_TOOLCHAIN_TYPE)

def _key(ctx, file):
    return file.short_path[3:] if file.short_path.startswith("../") else ctx.workspace_name + "/" + file.short_path

def _launcher(ctx, commands):
    out = ctx.actions.declare_file(ctx.label.name)
    ctx.actions.write(out, """#!/bin/sh
set -eu
root="${RUNFILES_DIR:-${TEST_SRCDIR:-$0.runfiles}}"
locate() {
  if [ -e "$root/$1" ]; then printf '%s\\n' "$root/$1"
  else awk -v key="$1 " 'index($0,key)==1 {print substr($0,length(key)+1);exit}' "${RUNFILES_MANIFEST_FILE:-$0.runfiles_manifest}"; fi
}
""" + commands, is_executable = True)
    return out

def _linux_template(ctx):
    runtime = ctx.attr.template[GodotTemplateInfo]
    linux_target = ctx.target_platform_has_constraint(ctx.attr._linux[platform_common.ConstraintValueInfo])
    has_executable = runtime.platform == "linux" and "executable" in runtime.artifacts
    if not linux_target or not has_executable:
        fail("%s requires a Linux target platform and Linux executable template" % ctx.attr.template.label)
    abi = target_abi(ctx)
    if runtime.abi != abi:
        fail("%s: template ABI %s disagrees with target platform ABI %s" % (ctx.label, runtime.abi, abi))
    return runtime

def _packs(pack, targets):
    files = [pack.pck, pack.inventory]
    requirements = pack.requirements.to_list()
    downloads = []
    for target, dest in targets.items():
        dlc = target[GodotPackInfo]
        files.extend([dlc.pck, dlc.inventory])
        downloads.append(dict(file = dlc.pck.path, inventory = dlc.inventory.path, dest = path(dest)))
        requirements += dlc.requirements.to_list()
    return files, requirements, downloads

def _bindings(ctx, runtime, requirements):
    needed = {r[len("extension:"):]: True for r in requirements if r.startswith("extension:")}
    for cap in requirements:
        if not cap.startswith("extension:") and cap not in runtime.capabilities:
            fail("%s lacks required capability %s" % (ctx.attr.template.label, cap))
    files = []
    bindings = []
    seen = {}
    for target in ctx.attr.extensions:
        binding = target[GodotBindingInfo]
        ext = binding.extension
        compatible = binding.mode == "shared" and binding.target_abi == runtime.abi
        if not compatible or ext.path in seen:
            fail("duplicate or incompatible desktop binding: %s" % target.label)
        native = single(binding.native)
        bindings.append(dict(version = runtime.version, descriptor = ext.descriptor.path, path = ext.path, entry_symbol = ext.entry_symbol, mode = binding.mode, native = native.path, target_abi = runtime.abi))
        files.extend([ext.descriptor, native])
        seen[ext.path] = True
    if seen != needed:
        fail("desktop bindings %s differ from pack requirements %s" % (seen.keys(), needed.keys()))
    return bindings, files

def _runtime_data(ctx):
    data = {}
    owners = {}
    template_data = ctx.attr.template[LinuxTemplateDataInfo].files.to_list() if LinuxTemplateDataInfo in ctx.attr.template else []
    for file in template_data:
        if data.get(file.basename, file) != file:
            fail("runtime data collision for %s: %s and %s" % (file.basename, data[file.basename], file))
        data[file.basename] = file
        owners[file.basename] = ctx.attr.template.label
    for target in ctx.attr.extensions:
        for file, dest in target[GodotBindingInfo].companions.items():
            if dest in data:
                fail("companion destination %s is claimed by %s and %s" % (dest, owners[dest], target.label))
            data[dest] = file
            owners[dest] = target.label
    return data

def _split_debug_symbols(ctx, stage, directory, abi):
    toolchain = ctx.exec_groups["split_debug"].toolchains[_CC_TOOLCHAIN]
    cc = getattr(toolchain, "cc", toolchain)
    if not cc or not cc.objcopy_executable:
        fail("%s: split_debug_symbols requires a C++ toolchain with an ELF-capable objcopy" % ctx.label)
    symbols = ctx.actions.declare_directory(ctx.label.name + ".symbols")
    ctx.actions.run(
        executable = ctx.executable._split_debug,
        arguments = [cc.objcopy_executable, stage.path, directory.path, symbols.path],
        inputs = depset([stage], transitive = [cc.all_files]),
        outputs = [directory, symbols],
        exec_group = "split_debug",
        mnemonic = "GodotLinuxSplitDebug",
    )
    archive = ctx.actions.declare_file(ctx.label.name + "-" + abi + ".debug-symbols.tar.gz")
    ctx.actions.run(
        executable = ctx.executable._archive,
        arguments = [symbols.path, archive.path, "--debug-symbols"],
        inputs = [symbols],
        outputs = [archive],
        mnemonic = "GodotLinuxDebugArchive",
    )
    return archive

def _linux_archive(ctx, directory, abi):
    archive = ctx.actions.declare_file(ctx.label.name + "-" + abi + ".tar.gz")
    ctx.actions.run(
        executable = ctx.executable._archive,
        arguments = [directory.path, archive.path, abi],
        inputs = [directory],
        outputs = [archive],
        mnemonic = "GodotLinuxArchive",
    )
    return archive

def _app(ctx):
    runtime = _linux_template(ctx)
    pack = ctx.attr.pack[GodotPackInfo]
    files, requirements, downloads = _packs(pack, ctx.attr.downloads)
    bindings, binding_files = _bindings(ctx, runtime, requirements)
    files.extend(binding_files)
    binary = runtime.artifacts["executable"]
    directory = ctx.actions.declare_directory(ctx.label.name + ".product")
    exe = "game"
    tags = template_features(runtime, pack.profile)
    data = _runtime_data(ctx)
    version_files = getattr(ctx.attr.template[OutputGroupInfo], "engine_version", depset()).to_list() if not runtime.version else []
    version_file = version_files[0] if version_files else None
    stage = ctx.actions.declare_directory(ctx.label.name + ".unstripped") if ctx.attr.split_debug_symbols else directory
    request = dict(version_file = version_file.path if version_file else None, directory = stage.path, executable = exe, binary = binary.path, bindings = bindings, tags = tags, downloads = downloads, data = [dict(file = f.path, dest = d) for d, f in data.items()], pck = pack.pck.path, inventory = pack.inventory.path)
    action(ctx, "stage", request, [stage], depset(files + [binary] + data.values() + version_files))
    run = _launcher(ctx, """exec "$(locate '%s')/%s" "$@"\n""" % (_key(ctx, directory), exe))
    archive = _linux_archive(ctx, directory, runtime.abi)
    groups = {"distribution": depset([archive])}
    if ctx.attr.split_debug_symbols:
        groups["debug_symbols"] = depset([_split_debug_symbols(ctx, stage, directory, runtime.abi)])
    return [
        DefaultInfo(executable = run, files = depset([archive]), runfiles = ctx.runfiles(files = [directory])),
        OutputGroupInfo(**groups),
        GodotDesktopInfo(executable = run, pack = pack, runtime_files = depset([directory]), distribution = archive),
        _EngineIdentityInfo(version = runtime.version, version_file = version_file),
    ]

godot_linux_distribution = rule(
    doc = """
    Stage, run and archive a Godot application for a Linux target platform.
    The release TAR.GZ is both the default output and the `distribution`
    output group. The rule provides `GodotDesktopInfo` for startup tests.
    Request the optional companion archive with `--output_groups=debug_symbols`.
    """,
    implementation = _app,
    executable = True,
    toolchains = [DRIVER],
    exec_groups = {"split_debug": exec_group(toolchains = [config_common.toolchain_type(_CC_TOOLCHAIN, mandatory = False)])},
    attrs = dict(TARGET_CPU_ATTRS, **{
        "_archive": attr.label(default = "//autoload_rules_godot_tools:linux_archive", executable = True, cfg = "exec"),
        "_linux": attr.label(default = "@platforms//os:linux"),
        "_split_debug": attr.label(default = "//autoload_rules_godot_tools:linux_split_debug", executable = True, cfg = config.exec(exec_group = "split_debug")),
        "template": attr.label(doc = "Godot executable template for the target Linux ABI.", mandatory = True, providers = [GodotTemplateInfo]),
        "pack": attr.label(doc = "Base game pack to install next to the executable as game.pck.", mandatory = True, providers = [GodotPackInfo]),
        "extensions": attr.label_list(doc = "Shared GDExtension bindings for the target Linux ABI, covering the base and download pack requirements.", providers = [GodotBindingInfo]),
        "downloads": attr.label_keyed_string_dict(doc = "Additional packs mapped to their relative installation paths in the release.", providers = [GodotPackInfo]),
        "split_debug_symbols": attr.bool(doc = """
            Extract embedded DWARF from the engine and packaged native ELF files
            into the `debug_symbols` archive. The release ELF files carry debug
            links to their companions. The symbol archive lists ELF inputs
            missing DWARF and fails if there are no debug files to provide.
            Requires an ELF-capable objcopy in the selected C++ toolchain.
            """),
    }),
)

def _test_product(target, explicit):
    if GodotDesktopInfo in target:
        app = target[GodotDesktopInfo]
        pack = app.pack
        if explicit and explicit.pck != pack.pck:
            fail("pack must select the Linux distribution's PCK")
        return pack, app.distribution, "linux"
    bundle = target[AppleBundleInfo]
    if bundle.platform_type != "macos" or bundle.bundle_extension.lstrip(".") != "app":
        fail("expected a macOS application archive, got %s %s" % (bundle.platform_type, bundle.bundle_extension))
    if not explicit:
        fail("a macOS application requires an explicit pack")
    return explicit, bundle.archive, "macos"

def _test(ctx):
    if ctx.attr.shard_count > 1:
        fail("a startup test supports a single shard")
    target = ctx.attr.app
    explicit = ctx.attr.pack[GodotPackInfo] if ctx.attr.pack else None
    pack, archive, kind = _test_product(target, explicit)
    runner = ctx.executable._runner
    files = [runner, archive, pack.inventory, ctx.file.expect]
    spec = dict(
        archive = _key(ctx, archive),
        kind = kind,
        inventory = _key(ctx, pack.inventory),
        expectation = _key(ctx, ctx.file.expect),
    )
    if _EngineIdentityInfo in target:
        identity = target[_EngineIdentityInfo]
        spec["version"] = identity.version
        if identity.version_file:
            files.append(identity.version_file)
            spec["version_file"] = _key(ctx, identity.version_file)
    request = ctx.actions.declare_file(ctx.label.name + ".test.json")
    ctx.actions.write(request, json.encode(spec))
    run = _launcher(ctx, """exec "$(locate '%s')" "$(locate '%s')" "$@"\n""" % (_key(ctx, runner), _key(ctx, request)))
    resources = ctx.runfiles(files = files + [request]).merge(ctx.attr._runner[DefaultInfo].default_runfiles)
    return [DefaultInfo(executable = run, runfiles = resources)]

godot_pack_test = rule(
    doc = """
    Qualify the normal startup of an archived Linux or macOS app. The test
    extracts the archive, verifies its installed PCK against the inventory,
    then starts the archived executable and checks the fresh startup marker.
    Produces a POSIX test launcher and supports a single shard. Include
    game fixtures in the packaged content.
    """,
    implementation = _test,
    test = True,
    attrs = {
        "app": attr.label(mandatory = True, providers = [[GodotDesktopInfo], [AppleBundleInfo]], doc = "Linux distribution or macOS application archive to exercise."),
        "pack": attr.label(providers = [GodotPackInfo], doc = "Pack whose inventory qualifies the installed PCK. Required for macOS. Omit for Linux to use the distribution's pack, or specify the same PCK."),
        "expect": attr.label(mandatory = True, allow_single_file = True, doc = "Schema-1 JSON expectation with a fresh `user://` marker path and optional `equals` and `at_least` maps. Invalid expectations fail before launch."),
        "_runner": attr.label(default = Label("//autoload_rules_godot_tools:product_test"), executable = True, cfg = config.exec(exec_group = "test")),
    },
)
