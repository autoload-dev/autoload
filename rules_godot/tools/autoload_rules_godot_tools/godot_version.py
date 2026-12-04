"""Compare Godot version metadata with a version banner."""

import re


_VERSION = re.compile(
    r"(?P<major>[0-9]+)\.(?P<minor>[0-9]+)(?:\.(?P<patch>[0-9]+))?"
    r"(?:\.(?P<status>[A-Za-z][A-Za-z0-9_-]*)(?P<build>(?:\.[A-Za-z0-9_-]+)*))?"
)


def version_matches(actual, expected):
    """Compare the release and status, then any explicitly pinned build components."""
    banner = _VERSION.fullmatch(actual)
    pin = _VERSION.fullmatch(expected)
    if not banner or not banner["status"] or not pin:
        return False
    release = (banner["major"], banner["minor"], banner["patch"] or "0")
    expected_release = (pin["major"], pin["minor"], pin["patch"] or "0")
    if release != expected_release or banner["status"] != (pin["status"] or "stable"):
        return False
    expected_build = pin["build"]
    return (
        not expected_build
        or banner["build"] == expected_build
        or banner["build"].startswith(expected_build + ".")
    )
