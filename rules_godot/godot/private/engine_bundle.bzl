"""Describe source and module bundles for Godot engine builds."""

def _loose_files(target, marker, files):
    roots = [f.dirname for f in files if f.basename == marker and not f.is_directory]
    if not roots:
        fail("%s must provide a tree, an archive, or files with a %s at the bundle root" % (target.label, marker))
    root = sorted(roots, key = len)[0]
    prefix = root + "/" if root else ""
    if not all([f.path.startswith(prefix) for f in files]):
        fail("%s: bundle must place every file under %s" % (target.label, root))
    return struct(
        tree = None,
        files = [struct(source = f.path, destination = f.path.removeprefix(prefix)) for f in files],
        name = root.rsplit("/", 1)[-1] or target.label.name,
    )

def source_bundle(target, marker):
    """
    Describe the layout to recreate in the private SCons workspace.

    Args:
        target: The source or custom module target.
        marker: File identifying the bundle root.

    Returns:
        The archive, tree or list of files with their destination paths.
    """
    files = target.files.to_list()
    if len(files) == 1:
        file = files[0]
        if file.is_directory:
            return struct(tree = file.path, files = [], name = file.basename)
        if file.extension in ["tar", "gz", "xz", "zip", "tgz"]:
            return struct(archive = file.path, files = [], name = target.label.name)
    return _loose_files(target, marker, files)
