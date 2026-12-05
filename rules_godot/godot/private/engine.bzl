"""Prebuilt Godot engines and the native GDExtension binding rules."""

load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")
load("//godot:providers.bzl", "GodotBindingInfo", "GodotExtensionInfo", "GodotTemplateInfo")
load(":content.bzl", "content", "entry", "leaf_node", "local", "path", "single")
load(":engine_runtime.bzl", "EditorBuildInfo", "MACRO_CAPABILITIES_DOC", "MACRO_VARIANT_DOC", "PLATFORM_ATTRS", "VARIANTS", "VARIANT_ATTRS", "engine_platform", "engine_runfiles", "make_editor", "make_template", "template_result")
load(":features.bzl", "target_abi")

LinuxTemplateDataInfo = provider("Supporting files of a prebuilt Linux template.", fields = {"files": "Explicit runtime files from godot_prebuilt_engine.data."})

def _version_qualifier(part):
    return part and all([ch.isalnum() or ch in "_-" for ch in part.elems()])

def _version_parts_valid(parts, release_length):
    if len(parts) < 2:
        return False
    if not all([part.isdigit() for part in parts[:release_length]]):
        return False
    qualifiers = parts[release_length:]
    if not qualifiers:
        return True
    first = qualifiers[0]
    if not first or not first[0].isalpha():
        return False
    return all([_version_qualifier(part) for part in qualifiers])

def _pinned_version(ctx):
    version = ctx.attr.version
    parts = version.split(".")
    release_length = 3 if len(parts) > 2 and parts[2].isdigit() else 2
    if not _version_parts_valid(parts, release_length):
        fail("%s: expected a Godot version pin such as 4.7.2 or 4.7.2.rc1, got %r" % (ctx.label, version))
    return version

def _prebuilt_editor(ctx):
    version = _pinned_version(ctx)
    target = ctx.attr.deps
    binary = target[DefaultInfo].files_to_run.executable or single(target)
    executable = ctx.actions.declare_file(ctx.label.name + (".exe" if engine_platform(ctx) == "windows" else ""))
    ctx.actions.symlink(output = executable, target_file = binary, is_executable = True)
    return [
        DefaultInfo(executable = executable, runfiles = engine_runfiles(ctx, [binary], [target] + ctx.attr.data)),
        EditorBuildInfo(version = version, capabilities = ctx.attr.capabilities),
        OutputGroupInfo(),
    ]

def _web_artifacts(primary, siblings):
    if primary.extension not in ["js", "wasm"] or primary.basename.endswith(".side.wasm"):
        fail("Web artifact must be the main loader .js or main .wasm")
    stem = primary.basename.removesuffix("." + primary.extension)
    roles = {stem + ".js": "loader_js", stem + ".wasm": "wasm"}
    artifacts = {}
    for file in [primary] + siblings:
        role = roles.get(file.basename, file.basename)
        if role in artifacts or file.is_directory:
            fail("ambiguous Web product role %s" % role)
        artifacts[role] = file
    if not all([role in artifacts for role in ["wasm", "loader_js"]]):
        fail("Web engine product needs one loader .js and matching .wasm across artifact and data")
    return artifacts

def _prebuilt_capabilities(ctx, platform):
    capabilities = ctx.attr.capabilities
    if platform not in ["linux", "android", "ios", "tvos", "visionos"]:
        return capabilities
    threaded = "feature:threads" in capabilities
    unthreaded = "feature:nothreads" in capabilities
    if threaded and unthreaded:
        fail("%s: declare only one of feature:threads and feature:nothreads" % ctx.label)
    if not (threaded or unthreaded):
        capabilities = capabilities + ["feature:threads"]
    return capabilities

def _linked_archives(link, owner):
    return depset([
        library.static_library or library.pic_static_library
        for linker_input in link.linking_context.linker_inputs.to_list()
        if linker_input.owner == owner
        for library in linker_input.libraries
        if library.static_library or library.pic_static_library
    ]).to_list()

def _apple_artifact(target):
    if CcInfo not in target:
        fail("%s: Apple engine artifact must supply CcInfo with its archive and link dependencies" % target.label)
    link = target[CcInfo]
    archives = [file for file in target.files.to_list() if file.extension == "a"]
    if not archives:
        archives = _linked_archives(link, target.label)
    if len(archives) != 1:
        fail("%s: Apple engine artifact must expose one direct static archive through DefaultInfo or CcInfo" % target.label)
    return {"engine_archive": archives[0]}, link

def _prebuilt_artifacts(platform, target, data):
    if platform in ["ios", "tvos", "visionos"]:
        return _apple_artifact(target)
    if platform == "android":
        aar = single(target)
        if aar.extension != "aar":
            fail("%s: Android engine artifact must be an unpacked .aar file" % target.label)
        return {"android_aar": aar}, None
    if platform == "web":
        return _web_artifacts(single(target), data), None
    return {"executable": target[DefaultInfo].files_to_run.executable or single(target)}, None

def _prebuilt_template(ctx):
    version = _pinned_version(ctx)
    platform = engine_platform(ctx)
    abi = target_abi(ctx)
    capabilities = _prebuilt_capabilities(ctx, platform)
    target = ctx.attr.deps
    artifacts, link = _prebuilt_artifacts(platform, target, ctx.files.data)
    template = GodotTemplateInfo(
        version = version,
        variant = ctx.attr.variant,
        platform = platform,
        capabilities = capabilities,
        abi = abi,
        artifacts = artifacts,
        link_info = link,
    )
    result = template_result(template, engine_runfiles(ctx, artifacts.values(), [target] + ctx.attr.data))
    if platform == "linux":
        result.append(LinuxTemplateDataInfo(files = depset(ctx.files.data)))
    return result

_PREBUILT_ATTRS = dict(PLATFORM_ATTRS, **dict(
    VARIANT_ATTRS,
    deps = attr.label(mandatory = True, allow_files = True),
    data = attr.label_list(allow_files = True),
    version = attr.string(mandatory = True),
))

_prebuilt_editor_rule = rule(implementation = _prebuilt_editor, executable = True, attrs = _PREBUILT_ATTRS)
_prebuilt_template_rule = rule(implementation = _prebuilt_template, attrs = _PREBUILT_ATTRS)

def _godot_prebuilt_engine(name, visibility, variant, artifact, version, **kwargs):
    attrs = dict(kwargs, variant = variant, version = version, deps = artifact, visibility = visibility)
    if variant == "editor":
        make_editor(_prebuilt_editor_rule, name, attrs)
    else:
        make_template(_prebuilt_template_rule, name, attrs)

godot_prebuilt_engine = macro(
    doc = """
    Adapt a pinned Godot executable or template artifact to the engine contract.
    The editor variant is runnable and provides `GodotEditorInfo`. Set `args`
    to pass default arguments to Godot when running that target with `bazel run`.
    The built-in `args` and `output_licenses` attributes apply only to the editor
    variant. Template variants provide `GodotTemplateInfo` for platform packaging.
    A native Apple static archive supplies its link context through
    `GodotTemplateInfo.link_info`. Pass the template to `godot_apple_link`
    to expose that context as direct `CcInfo` for an Apple application's deps.
    """,
    inherit_attrs = _prebuilt_editor_rule,
    attrs = {
        "artifact": attr.label(
            doc = "The executable, Android AAR, Apple static library target, or main Web loader/wasm file for this variant.",
            mandatory = True,
            allow_files = True,
        ),
        "capabilities": attr.string_list(doc = MACRO_CAPABILITIES_DOC + " Linux, Android and Apple mobile templates default to feature:threads. Pass feature:nothreads for a single-threaded artifact."),
        "data": attr.label_list(
            doc = "Additional runtime files, including companion Web files for a Web template or files in an editor bundle.",
            allow_files = True,
        ),
        "deps": None,
        "variant": attr.string(doc = MACRO_VARIANT_DOC, mandatory = True, configurable = False, values = VARIANTS),
        "version": attr.string(doc = "Exact Godot release of the supplied engine. Numeric pins select stable releases and an omitted patch means zero. A dotted status and build suffix may narrow the pin.", mandatory = True),
    },
    implementation = _godot_prebuilt_engine,
)

def _identifier(value):
    return value and all([ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_" for ch in value.elems()])

def _extension(ctx):
    descriptor = ctx.file.descriptor
    if not ctx.attr.path and not descriptor.is_source:
        fail("a generated GDExtension descriptor requires an explicit path")
    uri = ctx.attr.path or "res://" + local(ctx, descriptor)
    if not uri.endswith(".gdextension"):
        fail("GDExtension path must end in .gdextension: %s" % uri)
    symbol = ctx.attr.entry_symbol
    if not _identifier(symbol) or symbol[0].isdigit():
        fail("invalid GDExtension entry_symbol: %r" % symbol)
    return [
        content(direct = [entry(ctx, descriptor, uri)], requirements = ["extension:" + uri], node = leaf_node(ctx)),
        GodotExtensionInfo(descriptor = descriptor, path = uri, entry_symbol = symbol),
    ]

godot_gdextension = rule(
    doc = """
    Add a GDExtension descriptor to a project and identify the extension's native entry point.
    Add this target to content dependencies. Give each editor or packaged runtime a
    matching godot_extension_binding for its platform and ABI.
    """,
    implementation = _extension,
    attrs = {
        "descriptor": attr.label(
            doc = "The .gdextension configuration file listing the extension's native libraries.",
            mandatory = True,
            allow_single_file = [".gdextension"],
        ),
        "path": attr.string(
            doc = "Absolute res:// URI ending in .gdextension. Required for a generated descriptor. For a source descriptor, defaults to its path relative to the BUILD package.",
        ),
        "entry_symbol": attr.string(
            doc = "Native initialization symbol named by the descriptor's entry_symbol. Use a C identifier exported by each binding.",
            mandatory = True,
        ),
    },
)

def _check_binding_target(native, mode):
    if mode == "static":
        if CcInfo not in native:
            fail("%s: a static GDExtension requires CcInfo" % native.label)
        return
    file = single(native)
    if mode == "wasm_side_module" and file.extension != "wasm":
        fail("%s: wasm_side_module requires a .wasm file" % native.label)
    shared = file.extension in ["dylib", "dll", "so"] or ".so." in file.basename
    if mode == "shared" and not shared:
        fail("%s: shared binding requires a dynamic library" % native.label)

def _companions(ctx):
    companions = {}
    seen_destinations = {}
    for target, destination in ctx.attr.companions.items():
        file = single(target)
        destination = path(destination)
        if destination in seen_destinations:
            fail("%s: duplicate companion destination %s for %s and %s" % (ctx.label, destination, seen_destinations[destination], target.label))
        if file in companions:
            fail("%s: companion aliases resolve to %s for both %s and %s" % (ctx.label, file, companions[file], destination))
        companions[file] = destination
        seen_destinations[destination] = target.label
    return companions

def _binding(ctx):
    native = ctx.attr.deps[0]
    mode = ctx.attr.mode
    _check_binding_target(native, mode)
    companions = _companions(ctx)
    if companions and mode != "shared":
        fail("companions require a shared binding")
    return [GodotBindingInfo(companions = companions, extension = ctx.attr.extension[GodotExtensionInfo], mode = mode, native = native, target_abi = target_abi(ctx))]

_binding_rule = rule(implementation = _binding, attrs = dict(
    PLATFORM_ATTRS,
    extension = attr.label(mandatory = True, providers = [GodotExtensionInfo]),
    mode = attr.string(mandatory = True, values = ["shared", "static", "wasm_side_module"]),
    companions = attr.label_keyed_string_dict(allow_files = True),
    deps = attr.label_list(mandatory = True, allow_files = True),
))

_native_alias = native.alias

def _godot_extension_binding(name, visibility, native, **kwargs):
    # The selectable native label resolves behind an alias on the list-valued
    # deps edge traversed by rules_apple's resource aspects.
    alias = name + "__native"
    _native_alias(
        name = alias,
        actual = native,
        tags = ["manual"],
        target_compatible_with = kwargs.get("target_compatible_with"),
        testonly = kwargs.get("testonly"),
    )
    _binding_rule(name = name, visibility = visibility, deps = [":" + alias], **kwargs)

godot_extension_binding = macro(
    doc = "Bind a logical GDExtension to one native target for this configuration. Provides `GodotBindingInfo`.",
    inherit_attrs = _binding_rule,
    attrs = {
        "companions": attr.label_keyed_string_dict(
            doc = "Additional shared-library files mapped to relative installation paths. Only valid for shared bindings.",
            allow_files = True,
        ),
        "deps": None,
        "extension": attr.label(
            doc = "The logical GDExtension descriptor target.",
            mandatory = True,
            providers = [GodotExtensionInfo],
        ),
        "mode": attr.string(
            doc = "Native linkage for the consuming product: shared, static, or wasm_side_module.",
            mandatory = True,
            values = ["shared", "static", "wasm_side_module"],
        ),
        "native": attr.label(
            doc = "One shared library or WebAssembly side module file, or a target supplying CcInfo for static linkage.",
            mandatory = True,
            allow_files = True,
        ),
    },
    implementation = _godot_extension_binding,
)
