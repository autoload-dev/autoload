"""Produce Android-native inputs for Android SDK packaging rules."""

load("@rules_android//rules:rules.bzl", "aar_import", "android_library")
load("//godot:providers.bzl", "GodotBindingInfo", "GodotPackInfo", "GodotTemplateInfo")
load("//godot/private:content.bzl", "path", "single")
load("//godot/private:mobile.bzl", "MobilePackInfo", "check_pack_runtime", "stage_mobile_pack")

_ABI_DIRECTORIES = {
    "arm64": "arm64-v8a",
    "arm32": "armeabi-v7a",
    "x86_64": "x86_64",
    "x86_32": "x86",
}

def _runtime_aar(ctx):
    template = ctx.attr.template[GodotTemplateInfo]
    if template.platform != "android" or template.abi not in _ABI_DIRECTORIES or "android_aar" not in template.artifacts:
        fail("Android runtime requires an Android template with android_aar for the selected ABI")
    engine = template.artifacts["android_aar"]
    if not engine.basename.endswith(".aar"):
        fail("android_aar must be an AAR")
    specs = []
    inputs = [engine]
    ids = {}
    for extension in ctx.attr.extensions:
        binding = extension[GodotBindingInfo]
        identity = binding.extension.path
        if identity in ids:
            fail("repeated Android extension binding: " + identity)
        ids[identity] = True
        if binding.mode != "shared" or binding.target_abi != template.abi:
            fail("Android extension requires a shared binding for the template ABI")
        binary = single(binding.native)
        desc = binding.extension.descriptor
        specs.append(dict(
            companions = {file.path: destination for file, destination in binding.companions.items()},
            descriptor = desc.path,
            path = identity,
            entry_symbol = binding.extension.entry_symbol,
            mode = binding.mode,
            native = binary.path,
            target_abi = binding.target_abi,
        ))
        inputs.extend([binary, desc])
        inputs.extend(binding.companions.keys())
    staged = ctx.attr.staged_pack[MobilePackInfo] if ctx.attr.staged_pack else None
    pack_context = None
    if staged:
        pack_context = check_pack_runtime(ctx, staged, template, ids)
        inputs.append(staged.pack.inventory)
    output = ctx.actions.declare_file(ctx.label.name + ".aar")
    request = ctx.actions.declare_file(ctx.label.name + ".json")
    version_files = getattr(ctx.attr.template[OutputGroupInfo], "engine_version", depset()).to_list() if not template.version else []
    ctx.actions.write(request, json.encode(dict(
        source = engine.path,
        output = output.path,
        architecture = template.abi,
        abi = _ABI_DIRECTORIES[template.abi],
        variant = template.variant,
        capabilities = template.capabilities,
        version = template.version,
        version_file = version_files[0].path if version_files else None,
        extensions = specs,
        inventory = staged.pack.inventory.path if staged else None,
        pack_context = pack_context,
    )))
    ctx.actions.run(
        executable = ctx.executable._stage,
        arguments = [request.path],
        inputs = [request] + inputs + version_files,
        outputs = [output],
        mnemonic = "GodotAndroidRuntime",
    )
    return [DefaultInfo(files = depset([output]))]

_runtime = rule(
    implementation = _runtime_aar,
    attrs = {
        "template": attr.label(mandatory = True, providers = [GodotTemplateInfo]),
        "extensions": attr.label_list(providers = [GodotBindingInfo]),
        "staged_pack": attr.label(providers = [MobilePackInfo]),
        "_stage": attr.label(default = "//android:stage", cfg = "exec", executable = True),
    },
)

def _godot_android_runtime(name, visibility, template, extensions, pack, staging_exec_properties, tags, deps, **kwargs):
    artifact = name + "_godot_aar"
    private_attributes = {
        attr_name: kwargs[attr_name]
        for attr_name in ("compatible_with", "deprecation", "exec_compatible_with", "features", "restricted_to", "target_compatible_with", "testonly")
        if attr_name in kwargs
    }

    assets = name + "_godot_assets"
    if pack:
        asset_library = name + "_godot_asset_library"
        stage = assets + "_stage"
        _android_game_pack(
            name = stage,
            pack = pack,
            assets_dir = assets + "/assets",
            tags = tags,
            testonly = kwargs.get("testonly"),
        )
        _android_game_assets(
            name = assets,
            staged = ":" + stage,
            tags = tags,
            testonly = kwargs.get("testonly"),
        )
        android_library(
            name = asset_library,
            assets = [":" + assets],
            assets_dir = assets + "/assets",
            custom_package = "org.godotengine.pack",
            tags = tags,
            **private_attributes
        )
        deps = (deps or []) + [":" + asset_library]

    _runtime(
        name = artifact,
        template = template,
        extensions = extensions,
        staged_pack = ":" + assets if pack else None,
        tags = tags,
        exec_properties = staging_exec_properties,
        **private_attributes
    )

    # The Android host supplies the Java dependencies of this prebuilt artifact.
    # aar_import's per-target Java checker cannot see the host's complete classpath.
    aar_import(
        name = name,
        aar = ":" + artifact,
        deps = deps,
        tags = (tags or []) + ["incomplete-deps-this-may-cause-runtime-errors"],
        visibility = visibility,
        **kwargs
    )

godot_android_runtime = macro(
    doc = """
    Expose the Godot Java API and selected JNI libraries to native Android
    rules. The macro stages the AAR for the configured Android ABI and
    passes the other `aar_import` attributes to the public import target.
    Both targets receive `exec_compatible_with`. Use `staging_exec_properties`
    for Godot AAR staging and `exec_properties` for the public import target.
    For a game, set `pack` here and let the native Android host receive
    `assets.sparsepck` through this dependency. Package extra files through
    the native Android consumer.
    """,
    inherit_attrs = aar_import,
    attrs = {
        "aar": None,
        "data": None,
        "extensions": attr.label_list(
            doc = """
            Shared GDExtension bindings and their native companions for the selected ABI.
            Companion destinations must be plain `lib*.so` filenames in the JNI directory.
            """,
            providers = [GodotBindingInfo],
        ),
        "pack": attr.label(
            doc = "Base Godot pack to validate against each configured ABI and deliver as an Android asset. For a configurable choice, reference a configurable alias.",
            configurable = False,
            providers = [GodotPackInfo],
        ),
        "staging_exec_properties": attr.string_dict(
            doc = "Execution properties for the Godot AAR staging action's default exec group.",
        ),
        "template": attr.label(
            doc = "The Android engine template supplying the input AAR for the configured ABI.",
            mandatory = True,
            providers = [GodotTemplateInfo],
        ),
    },
    implementation = _godot_android_runtime,
)

def _assets(ctx):
    output = ctx.actions.declare_file(ctx.label.name + "/" + path(ctx.attr.assets_dir) + "/assets.sparsepck")
    return stage_mobile_pack(ctx, output, "GodotAndroidAssets")

def _game_pack(ctx):
    output = ctx.actions.declare_file(ctx.attr.assets_dir + "/assets.sparsepck")
    return stage_mobile_pack(ctx, output, "GodotAndroidAssets")

_android_game_pack = rule(
    implementation = _game_pack,
    attrs = {
        "assets_dir": attr.string(mandatory = True),
        "pack": attr.label(mandatory = True, providers = [GodotPackInfo]),
        "_stage_pack": attr.label(default = "//autoload_rules_godot_tools:stage_mobile_pack", cfg = "exec", executable = True),
    },
)

def _game_assets(ctx):
    staged = ctx.attr.staged
    return [DefaultInfo(files = staged[DefaultInfo].files), staged[MobilePackInfo]]

# All native ABI splits consume the same staged asset and its inventory.
_android_game_assets = rule(
    implementation = _game_assets,
    attrs = {"staged": attr.label(mandatory = True, providers = [MobilePackInfo], cfg = "exec")},
)

godot_android_assets = rule(
    doc = "Stage a pack as `<name>/<assets_dir>/assets.sparsepck`. Set the Android consumer's `assets_dir` to `<name>/<assets_dir>`.",
    implementation = _assets,
    attrs = {
        "pack": attr.label(
            doc = "Base Godot pack to stage as assets.sparsepck for an Android packaging rule.",
            mandatory = True,
            providers = [GodotPackInfo],
        ),
        "assets_dir": attr.string(
            default = "assets",
            doc = "Relative subdirectory under the output directory named after this target.",
        ),
        "_stage_pack": attr.label(default = "//autoload_rules_godot_tools:stage_mobile_pack", cfg = "exec", executable = True),
    },
)
