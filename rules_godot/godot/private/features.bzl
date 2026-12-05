"""Features known before starting a configured Godot template."""

visibility(["//examples/linux/selector", "//godot/...", "//web"])

_CPU_ABIS = {
    "aarch64": "arm64",
    "arm": "arm32",
    "arm64e": "arm64e",
    "armv7": "arm32",
    "ppc64le": "ppc64le",
    "riscv64": "riscv64",
    "wasm32": "wasm32",
    "wasm64": "wasm64",
    "x86_32": "x86_32",
    "x86_64": "x86_64",
}

TARGET_CPU_ATTRS = {
    "_cpu_" + name: attr.label(default = Label("@platforms//cpu:" + name))
    for name in _CPU_ABIS
}

def target_abi(ctx):
    for constraint, abi in _CPU_ABIS.items():
        if ctx.target_platform_has_constraint(getattr(ctx.attr, "_cpu_" + constraint)[platform_common.ConstraintValueInfo]):
            return abi
    fail("%s: unsupported Godot target CPU" % ctx.label)

def template_features(template, profile):
    """List the engine and content features known before launching the template.

    Args:
        template: Configured GodotTemplateInfo describing the runtime.
        profile: Content profile contributing custom feature tags.

    Returns:
        The sorted unique feature names of the selected runtime.
    """
    abi = template.abi
    platform = template.platform
    family = {
        "arm32": "arm",
        "arm64": "arm",
        "arm64e": "arm",
        "ppc64le": "ppc",
        "riscv64": "riscv",
        "wasm32": "wasm",
        "x86_32": "x86",
        "x86_64": "x86",
    }.get(abi)
    features = [
        platform,
        {"ppc64le": "ppc64", "riscv64": "riscv", "arm64e": "arm64"}.get(abi, abi),
        "32" if abi in ["x86_32", "arm32", "wasm32"] else "64",
        "template",
        template.variant,
        template.variant.removeprefix("template_"),
        "double" if "precision:double" in template.capabilities else "single",
    ]
    if family:
        features.append(family)
    threading = None
    if platform == "linux":
        features.append("pc")
        threading = "nothreads" if "feature:nothreads" in template.capabilities else "threads"
    if platform == "web":
        threading = "threads" if "web:threads" in template.capabilities else "nothreads"
        features.append("web_extensions" if "web:dlink" in template.capabilities else "web_noextensions")
    features.extend([cap.removeprefix("feature:") for cap in template.capabilities if cap.startswith("feature:")])
    features.extend(profile.feature_tags)
    if threading:
        # OS.has_feature handles these two tags before custom features and
        # returns the actual compile-time value immediately.
        features = [tag for tag in features if tag not in ["threads", "nothreads"]] + [threading]
    return sorted(depset(features).to_list())
