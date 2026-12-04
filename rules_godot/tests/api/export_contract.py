"""Export exactly the authored API rows from the canonical design database."""

import argparse
import difflib
import json
from pathlib import Path
import sqlite3


def export(database):
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rules = {}
        for name, module, returns in db.execute(
            "SELECT id, module, returns FROM design_rule WHERE owner = 'godot' ORDER BY id"
        ):
            rules[name] = {"module": module, "returns": returns, "attributes": {}}
        for rule, name, kind, default in db.execute(
            "SELECT a.rule, a.name, a.type, a.default_value FROM design_public_attr a "
            "JOIN design_rule r ON a.rule = r.id WHERE r.owner = 'godot' AND a.configuration != 'Bazel' ORDER BY a.rule, a.name"
        ):
            rules[rule]["attributes"][name] = [kind, default]
        providers = {
            provider: fields.split(", ")
            for provider, fields in db.execute(
                "SELECT id, fields FROM design_provider ORDER BY id"
            )
        }
        support = dict(
            db.execute("SELECT label, role FROM design_public_target ORDER BY label")
        )
    return {"rules": rules, "providers": providers, "support": support}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument(
        "--output", type=Path, default=Path(__file__).with_name("contract.json")
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = json.dumps(export(args.database), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        actual = args.output.read_text(encoding="utf-8")
        if expected != actual:
            print(
                "".join(
                    difflib.unified_diff(
                        actual.splitlines(keepends=True),
                        expected.splitlines(keepends=True),
                        str(args.output),
                        "canonical SQLite export",
                    )
                ),
                end="",
            )
            raise SystemExit(1)
    else:
        args.output.write_text(expected, encoding="utf-8")


if __name__ == "__main__":
    main()
