"""Isolate the platform and runtime-input contracts for the Linux product."""

load("//godot:providers.bzl", "GodotTemplateInfo")
load("//godot/private:features.bzl", "template_features")

def _runtime_runfiles(ctx):
    runtime = ctx.attr.template[GodotTemplateInfo].artifacts["executable"]
    launcher = ctx.actions.declare_file(ctx.label.name)
    ctx.actions.symlink(output = launcher, target_file = runtime, is_executable = True)
    return [DefaultInfo(executable = launcher, runfiles = ctx.runfiles(files = [ctx.file.file, runtime]))]

runtime_runfiles = rule(
    implementation = _runtime_runfiles,
    executable = True,
    attrs = {
        "file": attr.label(allow_single_file = True, mandatory = True),
        "template": attr.label(providers = [GodotTemplateInfo], mandatory = True),
    },
)

def _wrong_abi(ctx):
    runtime = ctx.attr.template[GodotTemplateInfo]
    return [GodotTemplateInfo(
        abi = "arm64",
        artifacts = runtime.artifacts,
        capabilities = runtime.capabilities,
        link_info = runtime.link_info,
        platform = runtime.platform,
        variant = runtime.variant,
        version = runtime.version,
    )]

wrong_abi = rule(
    implementation = _wrong_abi,
    attrs = {"template": attr.label(providers = [GodotTemplateInfo], mandatory = True)},
)

def _inspect_features(ctx):
    runtime = ctx.attr.template[GodotTemplateInfo]
    tags = template_features(runtime, struct(feature_tags = ["threads"]))
    if "double" not in tags or "nothreads" not in tags or "single" in tags or "threads" in tags:
        fail("double and no-threads source template advertises wrong features: %s" % tags)
    output = ctx.actions.declare_file(ctx.label.name + ".json")
    ctx.actions.write(output, json.encode(tags))
    return [DefaultInfo(files = depset([output]))]

inspect_features = rule(
    implementation = _inspect_features,
    attrs = {"template": attr.label(providers = [GodotTemplateInfo], mandatory = True)},
)
