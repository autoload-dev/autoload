"""Compare Godot version metadata with a version banner."""

import re


def version_matches(actual, expected):
    """Accept an exact version or its build suffix, including an omitted zero patch."""
    if actual == expected or actual.startswith(expected + "."):
        return True

    # Godot omits a zero patch before the status label, such as "4.7.stable".
    branch = re.match(r"[0-9]+\.[0-9]+(?=\.[A-Za-z]|$)", actual)
    if branch is None:
        return False
    explicit = f"{branch[0]}.0{actual[branch.end():]}"
    return explicit == expected or explicit.startswith(expected + ".")
