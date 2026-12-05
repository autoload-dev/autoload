"""Web distributions for the Godot JavaScript loader."""

load("//godot:providers.bzl", "GodotBindingInfo", "GodotPackInfo", "GodotTemplateInfo")
load("//godot/private:content.bzl", "path", "single")
load("//godot/private:features.bzl", "template_features")

visibility(["//godot"])

def _main_artifacts(template):
    if template.platform != "web" or template.abi != "wasm32":
        fail("Web distribution requires a wasm32 Web template")
    for role in ["loader_js", "wasm"]:
        if role not in template.artifacts:
            fail("Web template is missing " + role)
    loader = template.artifacts["loader_js"]
    wasm = template.artifacts["wasm"]
    stem = loader.basename.removesuffix(".js")
    if loader.basename == stem or wasm.basename != stem + ".wasm":
        fail("loader_js and wasm must share their Web executable basename")
    return loader, wasm, stem

def _is_entry_document(file):
    return file.basename.endswith(".html") and not file.basename.endswith(".offline.html")

def _template_files(template, loader, wasm):
    files = {loader.basename: loader, wasm.basename: wasm}
    for role, file in template.artifacts.items():
        if role in ["loader_js", "wasm"] or _is_entry_document(file):
            continue
        if file.basename in files:
            fail("duplicate Web template destination: " + file.basename)
        files[file.basename] = file
    return files

def _install_shell(ctx, template, files):
    shell = ctx.files.shell if ctx.attr.shell else [
        file
        for file in template.artifacts.values()
        if _is_entry_document(file)
    ]
    documents = [file for file in shell if file.basename.endswith(".html")]
    if len(documents) != 1:
        fail("Web distribution requires one HTML entry point from shell or template")
    home = documents[0]
    shell_root = home.short_path.rsplit("/", 1)[0] + "/" if "/" in home.short_path else ""
    for file in shell:
        if file == home:
            continue
        if not file.short_path.startswith(shell_root):
            fail("Web shell asset is outside the HTML entry point's directory: " + file.short_path)
        name = path(file.short_path[len(shell_root):])
        if name in files:
            fail("shell collides with Web template destination: " + name)
        files[name] = file
    return home

def _pack_requirements(info, capabilities, needed):
    for requirement in info.requirements.to_list():
        if requirement.startswith("extension:"):
            needed[requirement[len("extension:"):]] = True
        elif requirement not in capabilities:
            fail("Web template lacks required capability: " + requirement)

def _install_packs(packs, capabilities, files):
    needed = {}
    reserved = {"index.html": True, "godot-config.js": True}
    for dest in files:
        if dest in reserved:
            fail("reserved Web distribution destination: " + dest)
    pack_metadata = []
    pack_inputs = []
    for info, dest in packs:
        if dest in files or dest in reserved:
            fail("duplicate Web distribution destination: " + dest)
        files[dest] = info.pck
        pack_metadata.append(dict(pck = info.pck.path, inventory = info.inventory.path))
        pack_inputs.append(info.inventory)
        _pack_requirements(info, capabilities, needed)
    return pack_metadata, pack_inputs, needed

def _binding_for_template(binding, template, dlink):
    if not dlink:
        return False
    return binding.mode == "wasm_side_module" and binding.target_abi == template.abi

def _bindings(targets, template, dlink, needed):
    specs = []
    binding_inputs = []
    for extension in targets:
        binding = extension[GodotBindingInfo]
        identity = binding.extension.path
        if not needed.pop(identity, False):
            fail("unexpected or repeated Web extension binding: " + identity)
        if not _binding_for_template(binding, template, dlink):
            fail("Web extension requires a dlink template and a wasm_side_module binding for its ABI")
        binary = single(binding.native)
        desc = binding.extension.descriptor
        specs.append(dict(descriptor = desc.path, path = identity, entry_symbol = binding.extension.entry_symbol, mode = binding.mode, native = binary.path, target_abi = binding.target_abi))
        binding_inputs.extend([binary, desc])
    if needed:
        fail("missing Web extension bindings: " + ", ".join(sorted(needed.keys())))
    return specs, binding_inputs

def _distribution(ctx):
    template = ctx.attr.template[GodotTemplateInfo]
    loader, wasm, stem = _main_artifacts(template)
    capabilities = template.capabilities
    dlink = "web:dlink" in capabilities
    threads = "web:threads" in capabilities
    files = _template_files(template, loader, wasm)
    if dlink != (stem + ".side.wasm" in files):
        fail("the dlink capability must agree with the presence of the engine side module")
    home = _install_shell(ctx, template, files)
    pack = ctx.attr.pack[GodotPackInfo]
    downloads = [(t[GodotPackInfo], path(dest)) for t, dest in ctx.attr.downloads.items()]
    pack_metadata, pack_inputs, needed = _install_packs([(pack, stem + ".pck")] + downloads, capabilities, files)
    specs, binding_inputs = _bindings(ctx.attr.extensions, template, dlink, needed)

    tree = ctx.actions.declare_directory(ctx.label.name)
    request = ctx.actions.declare_file(ctx.label.name + ".web.json")
    version_files = getattr(ctx.attr.template[OutputGroupInfo], "engine_version", depset()).to_list() if not template.version else []
    ctx.actions.write(request, json.encode(dict(
        output = tree.path,
        executable = stem,
        template = str(ctx.attr.template.label),
        threads = threads,
        loader_tags = [c.removeprefix("web:js-tag:") for c in capabilities if c.startswith("web:js-tag:")],
        dlink = dlink,
        tags = template_features(template, pack.profile),
        version = template.version,
        version_file = version_files[0].path if version_files else None,
        shell = home.path,
        files = {dest: file.path for dest, file in files.items()},
        downloads = [dest for _, dest in downloads],
        packs = pack_metadata,
        extensions = specs,
    )))
    ctx.actions.run(
        executable = ctx.executable._assemble,
        arguments = [request.path],
        inputs = depset([request, home] + files.values() + binding_inputs + pack_inputs + version_files),
        outputs = [tree],
        mnemonic = "GodotWebDistribution",
    )
    return [DefaultInfo(files = depset([tree]))]

godot_web_distribution = rule(
    doc = """
    Assemble a deployable Web directory with an index.html, Godot loader and WASM,
    the base PCK, and any downloadable packs and GDExtension side modules.
    Serve the directory as static files. A threaded template requires cross-origin isolation.
    """,
    implementation = _distribution,
    attrs = {
        "template": attr.label(
            doc = "Web wasm32 template supplying the JavaScript loader and main WASM. Use a dlink template when the packs need a native side module.",
            mandatory = True,
            providers = [GodotTemplateInfo],
        ),
        "shell": attr.label(
            doc = "Optional files providing one HTML entry point and any assets beneath its directory. If omitted, use the template's HTML.",
            allow_files = True,
        ),
        "pack": attr.label(
            doc = "Base pack loaded when the Web game starts.",
            mandatory = True,
            providers = [GodotPackInfo],
        ),
        "extensions": attr.label_list(
            doc = "wasm_side_module bindings for extensions required by the base or downloadable packs, one binding per descriptor.",
            providers = [GodotBindingInfo],
        ),
        "downloads": attr.label_keyed_string_dict(
            doc = "Packs to publish at the given relative paths in the Web directory. The game loads and mounts them itself.",
            providers = [GodotPackInfo],
        ),
        "_assemble": attr.label(default = "//web:assemble", cfg = "exec", executable = True),
    },
)
