"""Link Godot runtime inputs into a native Apple product."""

load("@rules_apple//apple:resources.bzl", "apple_resource_group")
load("@rules_cc//cc:find_cc_toolchain.bzl", "find_cpp_toolchain", "use_cc_toolchain")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")
load("//godot:providers.bzl", "GodotBindingInfo", "GodotPackInfo", "GodotTemplateInfo")
load("//godot/private:content.bzl", "path")
load("//godot/private:mobile.bzl", "MobilePackInfo", "check_pack_runtime", "stage_mobile_pack")

def _registration(ctx, symbols):
    source = ctx.actions.declare_file(ctx.label.name + ".registration.cc")
    declarations = ["extern \"C\" void %s();" % symbol for symbol in symbols]
    callbacks = [
        '    register_dynamic_symbol(const_cast<char *>("%s"), reinterpret_cast<void *>(&%s));' % (symbol, symbol)
        for symbol in symbols
    ]
    ctx.actions.write(source, "\n".join(declarations + [
        "extern void register_dynamic_symbol(char *, void *);",
        "extern void add_apple_embedded_platform_init_callback(void (*)());",
        "static void register_extensions() {",
    ] + callbacks + [
        "}",
        "__attribute__((constructor)) static void register_callback() {",
        "    add_apple_embedded_platform_init_callback(register_extensions);",
        "}",
        "",
    ]))
    toolchain = find_cpp_toolchain(ctx)
    features = cc_common.configure_features(
        ctx = ctx,
        cc_toolchain = toolchain,
        requested_features = ctx.features,
        unsupported_features = ctx.disabled_features,
    )
    _, compilation = cc_common.compile(
        actions = ctx.actions,
        name = ctx.label.name + "_registration",
        cc_toolchain = toolchain,
        feature_configuration = features,
        srcs = [source],
    )
    linking, _ = cc_common.create_linking_context_from_compilation_outputs(
        actions = ctx.actions,
        name = ctx.label.name + "_registration",
        cc_toolchain = toolchain,
        feature_configuration = features,
        compilation_outputs = compilation,
        alwayslink = True,
        disallow_dynamic_library = True,
    )
    return CcInfo(linking_context = linking)

def _stage_ios_pack(ctx):
    name = path(ctx.attr.bundle_name + ".pck")
    if "/" in name:
        fail("%s: bundle_name must be the iOS executable basename" % ctx.label)
    output = ctx.actions.declare_file(ctx.label.name + "/" + name)
    return stage_mobile_pack(ctx, output, "GodotIOSPack")

_ios_pack = rule(
    implementation = _stage_ios_pack,
    attrs = {
        "pack": attr.label(mandatory = True, providers = [GodotPackInfo], cfg = "exec"),
        "bundle_name": attr.string(mandatory = True),
        "_stage_pack": attr.label(default = "//autoload_rules_godot_tools:stage_mobile_pack", cfg = "exec", executable = True),
    },
)

def _apple_link(ctx):
    template = ctx.attr.template[GodotTemplateInfo]
    if template.platform not in ["ios", "macos"] or not template.link_info:
        fail("godot_apple_link requires an iOS or macOS template with a native link contract")
    if template.platform == "macos" and ctx.attr.deps:
        fail("macOS shared extensions belong in macos_application additional_contents")

    if ctx.attr.staged_pack and template.platform != "ios":
        fail("%s: pack and bundle_name are supported for iOS templates" % ctx.label)

    engine_link = template.link_info
    native_links = [engine_link]
    symbols = {}
    arguments = ctx.actions.args()
    arguments.add("--platform", "ios")
    arguments.add("--abi", template.abi)
    arguments.add("--variant", template.variant)
    arguments.add_all(template.capabilities, before_each = "--capability")
    if ctx.target_platform_has_constraint(ctx.attr._simulator[platform_common.ConstraintValueInfo]):
        arguments.add("--simulate")
    arguments.add("--version", template.version or "")
    version_files = getattr(ctx.attr.template[OutputGroupInfo], "engine_version", depset()).to_list() if not template.version else []
    if version_files:
        arguments.add("--version-file", version_files[0])
    descriptors = []
    paths = {}
    for target in ctx.attr.deps:
        binding = target[GodotBindingInfo]
        if binding.mode != "static" or binding.target_abi != template.abi:
            fail("Apple extension requires a static binding for the iOS template ABI")
        if CcInfo not in binding.native:
            fail("static Apple extension must provide CcInfo: " + binding.extension.path)
        extension = binding.extension
        if extension.path in paths:
            fail("%s: duplicate Apple extension binding: %s" % (ctx.label, extension.path))
        paths[extension.path] = True
        symbol = extension.entry_symbol
        if symbol in symbols:
            fail("duplicate Apple entry point: " + symbol)
        symbols[symbol] = True
        native_links.append(binding.native[CcInfo])
        descriptors.append(extension.descriptor)
        arguments.add_all([extension.descriptor.path, extension.path, symbol], before_each = "--binding")

    if symbols:
        native_links.insert(0, _registration(ctx, symbols))

    if ctx.attr.staged_pack:
        staged = ctx.attr.staged_pack[MobilePackInfo]
        context = check_pack_runtime(ctx, staged, template, paths)
        arguments.add("--inventory", staged.pack.inventory)
        arguments.add("--pack-context", context)
        descriptors.append(staged.pack.inventory)

    if not descriptors:
        return [engine_link]

    stamp = ctx.actions.declare_file(ctx.label.name + ".validated")
    arguments.add("--output", stamp)
    ctx.actions.run(
        executable = ctx.executable._validate,
        arguments = [arguments],
        inputs = descriptors + version_files,
        outputs = [stamp],
        mnemonic = "GodotAppleLinkValidation",
    )
    metadata = CcInfo(linking_context = cc_common.create_linking_context(
        linker_inputs = depset([cc_common.create_linker_input(
            owner = ctx.label,
            additional_inputs = depset([stamp]),
        )]),
    ))
    return [cc_common.merge_cc_infos(cc_infos = [metadata] + native_links)]

_apple_link_rule = rule(
    implementation = _apple_link,
    toolchains = use_cc_toolchain(),
    fragments = ["cpp"],
    attrs = {
        "template": attr.label(
            doc = "The engine template supplying native link inputs for the Apple product's selected platform and ABI.",
            mandatory = True,
            providers = [GodotTemplateInfo],
        ),
        # rules_apple's resource aspect traverses deps in the consumer's split.
        "deps": attr.label_list(providers = [GodotBindingInfo]),
        "implementation_deps": attr.label_list(),
        "staged_pack": attr.label(providers = [MobilePackInfo]),
        "_simulator": attr.label(default = "@apple_support//constraints:simulator"),
        "_validate": attr.label(default = "//apple:validate", cfg = "exec", executable = True),
    },
)

def _godot_apple_link(name, visibility, extensions, pack, bundle_name, tags, **kwargs):
    if bool(pack) != bool(bundle_name):
        fail("%s: set pack and bundle_name together for an iOS game" % name)
    resources = []
    staged = name + "_godot_pack"
    if pack:
        group = name + "_godot_resources"
        _ios_pack(
            name = staged,
            pack = pack,
            bundle_name = bundle_name,
            tags = tags,
            testonly = kwargs.get("testonly"),
        )
        apple_resource_group(
            name = group,
            resources = [":" + staged],
            tags = tags,
            testonly = kwargs.get("testonly"),
        )
        resources.append(":" + group)
    _apple_link_rule(
        name = name,
        visibility = visibility,
        deps = extensions,
        implementation_deps = resources,
        staged_pack = ":" + staged if pack else None,
        tags = tags,
        **kwargs
    )

godot_apple_link = macro(
    doc = """
    Supply `CcInfo` to a native Apple product in the split selected by
    rules_apple. For an iOS game, supply `pack` and the application's
    `bundle_name` here. The app receives the validated PCK through its
    native dependency. iOS products can include static GDExtensions. macOS
    products package shared extensions on the application target.
    """,
    inherit_attrs = _apple_link_rule,
    attrs = {
        "deps": None,
        "implementation_deps": None,
        "staged_pack": None,
        "bundle_name": attr.string(
            configurable = False,
            doc = "The iOS application executable name, used as the PCK basename.",
        ),
        "pack": attr.label(
            configurable = False,
            doc = "Base Godot pack to validate against each configured iOS slice and deliver as a bundle resource. For a configurable choice, reference a configurable alias.",
            providers = [GodotPackInfo],
        ),
        "extensions": attr.label_list(
            doc = "Static iOS extension bindings to register and link into the product.",
            providers = [GodotBindingInfo],
        ),
    },
    implementation = _godot_apple_link,
)
