"""Build the exception-tag GDExtension and its JavaScript-provided tag fixture."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("emsdk", type=Path)
    parser.add_argument(
        "godot_headers",
        type=Path,
        help="directory containing gdextension_interface.gen.h",
    )
    args = parser.parse_args()
    web = Path(__file__).resolve().parent
    inputs = web / "inputs"
    output = inputs / "tag_probe"
    output.mkdir(exist_ok=True)

    # Target the pinned Godot 4.7.2 stock loader used by this fixture.
    loader = (inputs / "godot.js").read_text()
    table = "var wasmImports={"
    if loader.count(table) != 1:
        raise ValueError("could not locate the stock loader's import object")
    (output / "godot.js").write_text(
        loader.replace(
            table,
            table + '__cpp_exception:new WebAssembly.Tag({parameters:["i32"]}),',
        )
    )

    upstream = args.emsdk.resolve() / "upstream"
    clang = [upstream / "bin/clang", "--target=wasm32-unknown-emscripten", "-fPIC"]
    with tempfile.TemporaryDirectory() as work:
        probe = Path(work) / "throw.o"
        extension = Path(work) / "lab.o"
        subprocess.run(
            [*clang, "-mexception-handling", "-c", web / "throw.s", "-o", probe],
            check=True,
        )
        subprocess.run(
            [
                *clang,
                "-O2",
                "-I",
                args.godot_headers,
                "--sysroot",
                upstream / "emscripten/cache/sysroot",
                "-c",
                web.parent / "extension.c",
                "-o",
                extension,
            ],
            check=True,
        )
        subprocess.run(
            [
                upstream / "bin/wasm-ld",
                "--shared",
                "--allow-undefined",
                "--no-entry",
                "--export=lab_entry",
                "--export=test_throw",
                "-o",
                output / "lab.wasm",
                extension,
                probe,
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
