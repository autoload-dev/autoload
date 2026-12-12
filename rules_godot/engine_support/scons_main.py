"""Bazel entry point for the pinned SCons distribution."""

import os

from SCons.Script import main

if __name__ == "__main__":
    if "RULES_GODOT_STAGING" in os.environ:
        from incremental import install

        install()
    main()
