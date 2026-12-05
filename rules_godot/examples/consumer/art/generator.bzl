"""Produce a dynamic asset tree and its reviewed logical-name manifest."""

def _model(ctx):
    tree = ctx.actions.declare_directory("generated-mesh")
    manifest = ctx.actions.declare_file("generated-mesh.paths.json")
    ctx.actions.run_shell(
        outputs = [tree, manifest],
        arguments = [tree.path, manifest.path],
        command = """set -eu
mkdir -p "$1/lod"
printf '%s' '{"vertices":3}' > "$1/lod/triangle.json"
printf '%s\\n' '{"schema":1,"entries":[{"file":"lod/triangle.json","path":"res://models/triangle.json","sha256":"b3303794f2a126a8aa267cad6077d4e6cab8c204bcf8e81db1534ee88962d0b1"}]}' > "$2"
""",
    )
    return [OutputGroupInfo(payload = depset([tree]), manifest = depset([manifest]))]

generate_model = rule(implementation = _model)
