"""Exit successfully and leave a report for the godot_test protocol."""

import argparse
from pathlib import Path

CASES = {
    "success": "<testsuite><testcase name='ok'/></testsuite>",
    "setup_error": (
        "<testsuites><testsuite><testcase name='ok'/></testsuite>"
        "<testsuite><error message='setup failed'/></testsuite></testsuites>"
    ),
    "case_failure": "<testsuite><testcase name='case'><failure message='assertion failed'/></testcase></testsuite>",
    "skipped": "<testsuite><testcase name='skip'><skipped/></testcase></testsuite>",
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--junit", type=Path, required=True)
    for name in ("project", "editor", "reports", "filter"):
        parser.add_argument("--" + name)
    parser.add_argument("case", choices=CASES)
    args = parser.parse_args()
    args.junit.write_text(CASES[args.case] + "\n", encoding="utf-8")
