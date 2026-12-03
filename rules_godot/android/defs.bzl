"""Produce Android-native inputs for Android SDK packaging rules."""

load("@rules_android//rules:rules.bzl", "aar_import")
load("//godot:providers.bzl", "GodotBindingInfo", "GodotPackInfo", "GodotTemplateInfo")
load("//godot/private:content.bzl", "path", "single")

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
    )))
    ctx.actions.run(
        executable = ctx.executable._stage,
        arguments = ["runtime", request.path],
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
        "_stage": attr.label(default = "//android:stage", cfg = "exec", executable = True),
    },
)

def _godot_android_runtime(name, visibility, template, extensions, tags, **kwargs):
    artifact = name + "_godot_aar"
    private_attributes = {
        attr_name: kwargs[attr_name]
        for attr_name in ("compatible_with", "deprecation", "features", "restricted_to", "target_compatible_with", "testonly")
        if attr_name in kwargs
    }
    _runtime(
        name = artifact,
        template = template,
        extensions = extensions,
        tags = tags,
        **private_attributes
    )

    # The Android host supplies the Java dependencies of this prebuilt artifact.
    # aar_import's per-target Java checker cannot see the host's complete classpath.
    aar_import(
        name = name,
        aar = ":" + artifact,
        tags = (tags or []) + ["incomplete-deps-this-may-cause-runtime-errors"],
        visibility = visibility,
        **kwargs
    )

godot_android_runtime = macro(
    doc = """
    Expose the Godot Java API and selected JNI libraries to native Android
    rules. The macro stages the AAR for the configured Android ABI and
    passes the other `aar_import` attributes to the public import target.
    """,
    inherit_attrs = aar_import,
    attrs = {
        "aar": None,
        "extensions": attr.label_list(
            doc = """
            Shared GDExtension bindings and their native companions for the selected ABI.
            Companion destinations must be plain `lib*.so` filenames in the JNI directory.
            """,
            providers = [GodotBindingInfo],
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
    pack = ctx.attr.pack[GodotPackInfo]
    output = ctx.actions.declare_file(path(ctx.attr.assets_dir) + "/assets.sparsepck")
    ctx.actions.run(
        executable = ctx.executable._stage,
        arguments = ["assets", pack.pck.path, pack.inventory.path, output.path],
        inputs = [pack.pck, pack.inventory],
        outputs = [output],
        mnemonic = "GodotAndroidAssets",
    )
    return [DefaultInfo(files = depset([output]))]

godot_android_assets = rule(
    implementation = _assets,
    attrs = {
        "pack": attr.label(mandatory = True, providers = [GodotPackInfo]),
        "assets_dir": attr.string(default = "assets"),
        "_stage": attr.label(default = "//android:stage", cfg = "exec", executable = True),
    },
)
