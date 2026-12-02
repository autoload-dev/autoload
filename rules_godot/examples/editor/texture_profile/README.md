# Stock texture formats

The same image bytes are imported as a portable texture and as a texture
with versioned VRAM compression settings. Native macOS products load the
actual textures and check the emitted import sidecar.

~~~sh
bazel test //examples/editor/texture_profile:portable_test \
  //examples/editor/texture_profile:s3tc_test
~~~

Both products report a width of eight pixels. Only the explicit S3TC
profile contains the S3TC remap. The manual wrong_runtime_format_test
checks the same portable product against a compressed expectation and fails.

On a stock Editor with S3TC as its preferred VRAM family, portable_vram_pack
and etc2_vram_pack fail during import. Godot can emit a preferred host
format despite the project toggles. The driver reports the unrequested
actual format and the configured texture_formats. Choose a portable import
mode for the resource or a profile that permits the emitted codec. Family
names s3tc_bptc and etc2_astc permit either codec in the respective family.
