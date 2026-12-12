"""Expand configured native compile and archive commands into Bazel actions."""

load("@apple_support//lib:apple_support.bzl", "apple_support")
load(":content.bzl", "DRIVER", "driver_command")

_NATIVE = ["c", "cc", "cpp", "cxx", "m", "mm", "h", "hh", "hpp", "hxx"]

def _split_inputs(ctx, action):
    # A loose source can be supplied directly to exactly its consuming compiles.
    # An opaque archive or directory stays whole until SCons stages the bundle.
    sources = {}
    files = {f.path: f for f in ctx.files.source + ctx.files.modules}
    bundles = [("source", action.request["source"])] + [
        ("modules/" + module.name, module)
        for module in action.request["modules"]
    ]
    for root, bundle in bundles:
        for item in bundle.files:
            file = files[item.source]

            # Vendored preprocessor code and shader headers can feed generators.
            if item.destination.startswith("thirdparty/") or "/shaders/" in item.destination:
                continue
            if file.extension in _NATIVE:
                sources[root + "/" + item.destination] = file
    return sources

def _scans(ctx, sources, common):
    driver = ctx.toolchains[DRIVER]
    files = sources.values()
    outputs = []
    for i in range(0, len(files), 256):
        group = files[i:i + 256]
        name = ctx.label.name + ".scan/" + str(i)
        spec = ctx.actions.declare_file(name + ".request.json")
        output = ctx.actions.declare_file(name + ".json")
        ctx.actions.write(spec, json.encode(dict(schema = 1, files = [f.path for f in group], output = output.path)))
        command = driver_command(driver, "engine-scan", spec)
        ctx.actions.run(
            executable = command.executable,
            arguments = command.arguments,
            inputs = group + [spec],
            outputs = [output],
            mnemonic = "GodotEngineScan",
            **common
        )
        outputs.append(output)
    return outputs

def _read_plan(entries, original):
    files = {}
    commands = {}
    dependencies = {}
    for entry in entries:
        kind, path = entry.tree_relative_path.split("/", 1)
        if kind == "files":
            files[path] = original.get(path, entry)
        elif kind in ["commands", "direct"]:
            commands[path.removesuffix(".json")] = (entry, kind)
        elif kind == "inputs":
            obj, indices = path.rsplit("/", 1)
            dependencies.setdefault(obj, []).extend(indices.split(","))
        else:
            fail("Unknown engine plan entry: " + entry.path)
    return files, commands, dependencies

def _expand(template_ctx, kwargs, archive):
    trees = kwargs["input_directories"]
    extra = kwargs["additional_inputs"]
    files, commands, dependencies = _read_plan(trees["plan"].children, extra)
    if archive:
        files = {entry.tree_relative_path: entry for entry in trees["objects"].children}
    ordered = [files[path] for path in sorted(files)]
    for name, (command, kind) in commands.items():
        inputs = [ordered[int(index)] for index in sorted(dependencies[name])]
        directory = kwargs["output_directories"][kind]
        output = template_ctx.declare_file(name, directory = directory)
        operation = "engine-archive" if archive else "engine-compile"
        template_ctx.run(
            executable = kwargs["tools"]["driver"],
            inputs = depset([command] + inputs, transitive = [extra["cc"]]),
            outputs = [output],
            arguments = [operation, "--request", command.path],
            progress_message = ("Archiving Godot " if archive else "Compiling Godot ") + name,
        )

def _compile(template_ctx, **kwargs):
    _expand(template_ctx, kwargs, False)

def _archive(template_ctx, **kwargs):
    _expand(template_ctx, kwargs, True)

def _apple_env(ctx, requirements):
    config = ctx.attr._xcode_config[apple_common.XcodeVersionConfig]
    platform = apple_support.platform_info_from_rule_ctx(ctx).platform
    requirements.update(config.execution_info())
    return apple_common.apple_host_system_env(config) | apple_common.target_apple_env(config, platform)

def _configure(ctx, action, trees, common):
    driver = ctx.toolchains[DRIVER]
    sources = _split_inputs(ctx, action)
    scans = _scans(ctx, sources, common)
    spec = action.spec
    request = dict(action.request, scans = [f.path for f in scans])
    request.update({name: file.path for name, file in trees.items()})
    ctx.actions.write(spec, json.encode(request))
    scanned = {f.path: True for f in sources.values()}
    inputs = [f for f in action.inputs.to_list() if f.path not in scanned]
    prepare = driver_command(driver, "engine-prepare", spec, guard = True)
    ctx.actions.run(
        executable = prepare.executable,
        arguments = prepare.arguments,
        tools = [ctx.attr._scons[DefaultInfo].files_to_run] + prepare.tools,
        inputs = inputs + scans,
        outputs = [trees["plan"], trees["archive_plan"], trees["link_request"]],
        resource_set = {"cpu": request["jobs"]},
        mnemonic = "GodotEnginePrepare",
        **common
    )
    return sources

def incremental_engine(ctx, build, outputs, action):
    """
    Plan a source engine and register its compile, archive and link actions.

    Args:
        ctx: The source engine rule context.
        build: Platform and selected C++ toolchain.
        outputs: Declared products and version file.
        action: Inputs, request and execution requirements.

    Returns:
        Compile and archive plans and the final link request.
    """
    driver = ctx.toolchains[DRIVER]
    trees = {key: ctx.actions.declare_directory(ctx.label.name + "." + key) for key in ["plan", "objects", "archive_plan", "libraries", "direct"]}
    trees["link_request"] = ctx.actions.declare_file(ctx.label.name + ".link.json")
    requirements = dict(action.requirements)
    env = _apple_env(ctx, requirements) if build.platform == "macos" else {}
    common = dict(
        env = env,
        execution_requirements = requirements,
        toolchain = DRIVER,
        use_default_shell_env = True,
    )
    sources = _configure(ctx, action, trees, common)
    cc = {"cc": build.cc.all_files}
    ctx.actions.map_directory(
        input_directories = {"plan": trees["plan"]},
        output_directories = {"commands": trees["objects"], "direct": trees["direct"]},
        additional_inputs = cc | sources,
        tools = {"driver": driver.tool},
        implementation = _compile,
        mnemonic = "GodotEngineCompile",
        resource_set = {"cpu": 1},
        **common
    )
    ctx.actions.map_directory(
        input_directories = {"objects": trees["objects"], "plan": trees["archive_plan"]},
        output_directories = {"commands": trees["libraries"]},
        additional_inputs = cc,
        tools = {"driver": driver.tool},
        implementation = _archive,
        mnemonic = "GodotEngineArchive",
        resource_set = {"cpu": 1},
        **common
    )
    link = driver_command(driver, "engine-link", trees["link_request"])
    ctx.actions.run(
        executable = link.executable,
        arguments = link.arguments,
        inputs = depset([trees["link_request"], trees["direct"], trees["libraries"]], transitive = [build.cc.all_files]),
        outputs = outputs.artifacts.values() + [outputs.version],
        mnemonic = "GodotEngineLink",
        **common
    )
    return depset([trees["plan"], trees["archive_plan"], trees["link_request"]])
