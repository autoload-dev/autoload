def format(target):
    entries = providers(target)
    default = entries["DefaultInfo"]
    outputs = entries["OutputGroupInfo"]
    return json.encode({
        "label": str(target.label).removeprefix("@@"),
        "providers": [name.split("%")[-1] for name in entries.keys()],
        "executable": default.files_to_run.executable != None,
        "files": [f.basename for f in default.files.to_list()],
        "tree": any([f.is_directory for f in default.files.to_list()]),
        "inventory": len(getattr(outputs, "inventory", depset()).to_list()),
        "distribution": len(getattr(outputs, "distribution", depset()).to_list()),
    })
