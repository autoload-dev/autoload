"""Report the configured public providers for API contract tests."""

def format(target):
    """Serialize a target for the analysis fixture.

    Args:
        target: The configured target under inspection.

    Returns:
        A JSON string describing providers, outputs and project configuration.
    """
    entries = providers(target)
    default = entries["DefaultInfo"]
    outputs = entries["OutputGroupInfo"]
    project_config = None
    for name, provider in entries.items():
        if name.endswith("%GodotProjectInfo"):
            project_config = provider.config.short_path
    return json.encode({
        "label": str(target.label).removeprefix("@@"),
        "providers": [name.split("%")[-1] for name in entries.keys()],
        "executable": default.files_to_run.executable != None,
        "files": [f.basename for f in default.files.to_list()],
        "tree": any([f.is_directory for f in default.files.to_list()]),
        "inventory": len(getattr(outputs, "inventory", depset()).to_list()),
        "distribution": len(getattr(outputs, "distribution", depset()).to_list()),
        "project_config": project_config,
    })
