# Upstream references for API tooling

- [Bazel's .bzl style](https://bazel.build/rules/bzl-style#docstring) and
  [Stardoc authoring](https://github.com/bazelbuild/stardoc/blob/master/docs/writing_stardoc.md)
  describe the annotation syntax and function docstring sections.
- [Bazel load visibility](https://bazel.build/concepts/visibility#load-visibility)
  explains why a Starlark module's load visibility and a BUILD target's
  visibility are separate.
- [Bazel 9.3 documentation extraction](https://bazel.build/versions/9.3.0/reference/be/general#starlark_doc_extract)
  describes the textproto source and required Starlark dependencies.
- For release packaging, compare [bazel-lib's release script](https://github.com/bazel-contrib/bazel-lib/blob/main/.github/workflows/release_prep.sh)
  with [Autoload's release script](../../../../.github/workflows/release_prep.sh)
  and its registry templates. Inspect the current release pipeline before
  describing where a rendered reference is available.
