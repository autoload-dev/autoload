"""Check native game requirements in the platform rule's configured split."""

load("//godot:providers.bzl", "GodotPackInfo")

visibility(["//android", "//apple"])

MobilePackInfo = provider(fields = ["label", "pack"])

def stage_mobile_pack(ctx, output, mnemonic):
    """Stage a PCK and carry the exact selected pack to the runtime checks."""
    pack = ctx.attr.pack[GodotPackInfo]
    ctx.actions.run(
        executable = ctx.executable._stage_pack,
        arguments = [pack.pck.path, pack.inventory.path, output.path],
        inputs = [pack.pck, pack.inventory],
        outputs = [output],
        mnemonic = mnemonic,
    )
    return [
        DefaultInfo(files = depset([output])),
        MobilePackInfo(label = ctx.attr.pack.label, pack = pack),
    ]

def check_pack_runtime(ctx, staged, template, bindings):
    """Match the pack's known requirements against the selected native slices."""
    context = "%s: pack %s with template %s (%s %s)" % (
        ctx.label,
        staged.label,
        ctx.attr.template.label,
        template.platform,
        template.abi,
    )
    required_extensions = {}
    missing_capabilities = []
    for requirement in staged.pack.requirements.to_list():
        if requirement.startswith("extension:"):
            required_extensions[requirement.removeprefix("extension:")] = True
        elif requirement not in template.capabilities:
            missing_capabilities.append(requirement)
    if missing_capabilities:
        fail("%s lacks required capabilities %s. Select a template that provides them." %
             (context, sorted(missing_capabilities)))
    missing = sorted([path for path in required_extensions if path not in bindings])
    extra = sorted([path for path in bindings if path not in required_extensions])
    if missing or extra:
        fail("%s has mismatched GDExtension bindings (missing %s, extra %s). Set extensions to the bindings for the pack's descriptors." %
             (context, missing, extra))
    return context
