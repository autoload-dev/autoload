# Linux release selectors and companion library

Build and test on Linux x86_64 after preparing the pinned stock template
described in the parent directory.

~~~sh
bazel test --platforms=//examples/linux:linux_x86_64 \
  //examples/linux/selector:generic_test //examples/linux/selector:specific_test
~~~

Both native libraries link against libselector_value.so and include
$ORIGIN in their ELF RUNPATH. The binding installs that companion alongside
the selected native library. Each GDExtension writes its own marker from the
Scene initialization callback and calls a function from the companion to
produce a second marker. The generic profile uses native/generic.so. The
tagged profile enables the more specific Linux, x86_64, and release selector
at native/specific.so. The tests unpack the Linux archives before launching
Godot.

The two manual tests below are expected to fail.

~~~sh
bazel test --platforms=//examples/linux:linux_x86_64 --keep_going --test_output=errors \
  //examples/linux/selector:missing_companion_test //examples/linux/selector:wrong_native_test
~~~

Without the companion, Godot reports that it cannot load libselector_value.so.
The main Scene still starts and prints a marker with extension=false and
empty native values. The intentionally mismatched binary loads and prints
generic when the product gate expects specific. This fixture uses the public
Godot 4.7.2 initialization ABI.

## Archive and configuration checks

The release contents test checks the executable mode, the selected native
destination, and the explicit template data. Its wrapper exposes a separate
Bazel runfile which must be absent from the archive.

~~~sh
bazel test --platforms=//examples/linux:linux_x86_64 \
  //examples/linux/selector:release_contents_test
bazel build --platforms=//examples/linux:linux_x86_64 \
  //examples/linux/selector:source_engine_features
~~~

The source feature probe reads a configured custom template with double
precision and threading disabled. It compares the advertised features during
analysis and emits their list without compiling the template. The manual
duplicate_companion and abi_disagrees targets fail in analysis for an aliased
companion at the same destination and an ARM64 template provider supplied to
the x86_64 distribution, respectively.
