# Web release GDExtension selector

Use the stock Godot 4.7.2 dynamic-link, no-threads Web template, Emscripten
4.0.20, and the Godot 4.7.2 generated GDExtension C header. The parent Web
example documents the template location and digest. Build the two native
variants with their distinct initialization markers.

~~~sh
mkdir -p examples/platforms/web/selector/inputs
for variant in generic specific; do
  emcc -O2 -sSIDE_MODULE=1 -I/path/to/headers \
    "-DNATIVE_MARKER=\"$variant\"" examples/platforms/web/selector/extension.c \
    -o "examples/platforms/web/selector/inputs/$variant.wasm"
done
bazel build --platforms=//examples/platforms/web:wasm \
  //examples/platforms/web/selector:generic \
  //examples/platforms/web/selector:specific \
  //examples/platforms/web/selector:wrong_native
for variant in generic specific; do
  python3 examples/platforms/web/check.py "bazel-bin/examples/platforms/web/selector/$variant" \
    --chromium /path/to/Chromium \
    --expected "examples/platforms/web/selector/$variant.expected.json"
done
~~~

Both distributions use the same descriptor. The generic profile loads
the library at the generic Web destination. The tagged profile enables
the longer selector with Web, WASM32, release-template, and profile tags,
and loads the library at the corresponding specific destination. The browser
gate requires Godot's reported features and the marker emitted from the
actual native Scene initialization callback.

The wrong_native target combines the tagged profile with the generic
binary. Its HTTP request still selects selector_specific.wasm. Running the
same gate with specific.expected.json reports that the binary's native
marker is generic and exits unsuccessfully.
