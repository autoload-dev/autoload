"""
Fail or report the findings of content validations, as the consumer of them decides.

A unit checks its own validation unless the unit uses an extension that its platform has
no library for: then each consumer decides, an application by its
missing_extension_libraries; a pack built by itself, a source run and an editor by the
build's. In fail mode, findings with failures end the check with Godot's diagnostics per
file; in report mode they are printed as warnings and listed in the output.
"""

import argparse
import json
import sys
from pathlib import Path


def message(findings: dict) -> str:
    """The diagnostics of one unit's findings, as the validation reports them."""
    hint = findings.get("hint", "")
    return (
        f"{findings['owner']}: {findings['heading']}:\n"
        + "".join(f"  {failure}\n" for failure in findings["failures"]).rstrip()
        + (f"\n{hint}" if hint else "")
    )


def check(paths: list[Path], mode: str, output: Path) -> None:
    failed = [
        findings
        for findings in (json.loads(path.read_text(encoding="utf-8")) for path in paths)
        if findings["failures"]
    ]
    if failed and mode == "fail":
        sys.exit("\n".join(message(findings) for findings in failed))
    for findings in failed:
        print("WARNING: " + message(findings), file=sys.stderr)
    output.write_text(
        "".join(message(findings) + "\n" for findings in failed), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["fail", "report"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("findings", type=Path, nargs="*")
    args = parser.parse_args()
    check(args.findings, args.mode, args.output)


if __name__ == "__main__":
    main()
