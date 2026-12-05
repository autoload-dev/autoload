"""Prove the API test rejects a changed default and a removed provider field."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bazel", default="bazel")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    mutations = (
        (
            "godot/private/content.bzl",
            'attr.string(default = "text", values = ["text", "bytecode"])',
            'attr.string(default = "bytecode", values = ["text", "bytecode"])',
            "('godot_content_profile', 'script_mode'",
        ),
        (
            "godot/providers.bzl",
            '"runtime_files", "distribution"',
            '"runtime_files"',
            "('GodotDesktopInfo'",
        ),
    )
    ignored = shutil.ignore_patterns(".git", "bazel-*", "__pycache__", "examples")
    with tempfile.TemporaryDirectory(prefix="rules-godot-api-mutation-") as directory:
        root_copy = Path(directory) / "workspace"
        shutil.copytree(root, root_copy, ignore=ignored)
        command = [
            args.bazel,
            "--output_base=" + str(Path(directory) / "bazel"),
            "test",
            "//tests/api:contract_test",
            "--spawn_strategy=local",
            "--test_output=errors",
        ]
        baseline = subprocess.run(
            command,
            cwd=root_copy,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert not baseline.returncode, baseline.stdout
        for filename, original, changed, expected in mutations:
            file = root_copy / filename
            source = file.read_text(encoding="utf-8")
            assert source.count(original) == 1, (file, original)
            file.write_text(source.replace(original, changed), encoding="utf-8")
            result = subprocess.run(
                command,
                cwd=root_copy,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            assert result.returncode and expected in result.stdout, result.stdout
            print(
                f"{filename} rejected: "
                + next(line for line in result.stdout.splitlines() if expected in line)
            )
            file.write_text(source, encoding="utf-8")


if __name__ == "__main__":
    main()
