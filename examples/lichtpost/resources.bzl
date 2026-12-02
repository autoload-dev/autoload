"""Share Lichtpost's source lists during the two-ruleset transition."""

load("@autoload_rules_godot//godot:defs.bzl", "godot_resources")
load("@rules_godot//godot:defs.bzl", "godot_content")

visibility("//examples/lichtpost/...")

def _content_label(label):
    package, separator, name = label.partition(":")
    if not separator:
        name = package.rsplit("/", 1)[-1]
    return package + ":" + name + "_content"

def lichtpost_resources(name, content_name, srcs, prefix, deps = []):
    """Use the authored files for the desktop pack and the remaining embedded ruleset consumers."""
    godot_resources(name = name, srcs = srcs, prefix = prefix, deps = deps)
    godot_content(
        name = content_name,
        srcs = srcs,
        prefix = prefix,
        deps = [_content_label(dep) for dep in deps],
    )
