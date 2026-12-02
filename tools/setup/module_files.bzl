"""
The files of the checkout modules whose setup this repository owns. The setup checks' tests
declare them as data and copy them to their directories (checkout.py).
"""

load("//:addons.bzl", "ADDON_REPOSITORIES")

MODULE_FILES = [
    "//:module_files",
    "@autoload_rules_godot//:module_files",
] + [repository + "//:module_files" for repository in ADDON_REPOSITORIES]
