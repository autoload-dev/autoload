# Linux stock distributions

Use Python 3.11+ to extract the x86_64 and arm64 executables from the official Godot 4.7.2 stock export templates archive. The preparation script verifies the archive digest and stages the Linux template under the ignored `inputs/` directory. [Godot 4.7.2 release](https://github.com/godotengine/godot-builds/releases/tag/4.7.2-stable).

```sh
python3 examples/linux/prepare.py /path/to/Godot_v4.7.2-stable_export_templates.tpz
bazel --ignore_all_rc_files test \
  --platforms=//examples/linux:linux_x86_64 \
  --remote_executor= --remote_cache= --noremote_local_fallback \
  --nocache_test_results --test_output=all //examples/linux:startup_test
```

Run the test on a Linux x86_64 execution platform with the stock template's runtime libraries, including Fontconfig. The test target requires a matching execution platform. It runs the packaged product headlessly with the real `--check-dlc` game argument. Its fresh marker verifies the base greeting, a successful DLC mount, retained base resources, class registration and the DLC class's return value.

## Observed result

Bazel 9.3.3 built the base pack and qualified the DLC, archived the Linux product, and passed the startup test from its unpacked TAR.GZ in a local Ubuntu 24.04 x86_64 container. Remote execution and remote caching were disabled. The executable printed the official `4.7.2.stable.official.ed1daf0bf` version, and the fresh marker contained the expected greeting, retained resource, registered class and mounted DLC value.

## Archive and ABI checks

~~~sh
bazel build //examples/linux:game --platforms=//examples/linux:linux_x86_64 --output_groups=distribution
bazel run //examples/linux:game --platforms=//examples/linux:linux_x86_64 -- --headless
bazel build //examples/linux:arm64_game --platforms=//examples/linux:linux_arm64
~~~

Both architectures built with the corresponding pinned ELF. The arm64 target
under the x86_64 configuration failed in the archive action with
`expected ELF x86_64, found arm64`. The same check runs on a cross-build host.

~~~sh
bazel test //tests/distribution:mode_test //tests/distribution:pck_test \
  --platforms=//examples/linux:linux_x86_64 --keep_going --test_output=errors
~~~

These intentional failures preserve the original staging files. The first
archive drops the executable bit and the second swaps the PCK. The product
test rejects each archive before starting the game. The positive fixture
extracts under an installation path containing a space and starts from a
different directory without the product runfiles.
