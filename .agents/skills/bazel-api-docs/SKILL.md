---
name: bazel-api-docs
description: Write or review consumer documentation for public Bazel APIs in Autoload. Use for changed Starlark definitions, Bzlmod setup, toolchains, generated targets, or gaps in extracted rules_godot reference.
---

# Document a public Bazel API

Start with the call site. Find a BUILD file, MODULE.bazel, or rule implementation
that uses the API through its supported load path. Identify what the caller is
trying to produce, what they must supply, and how they tell it worked. Read that
example and the implementation before writing the contract.

For the ruleset, use the [Starlark API index](../../../rules_godot/docs/api-index.md)
to find the supported entry point. For an add-on, start with its README and
`bcr/smoke/BUILD.bazel`. A generated repository may load implementation files
externally. Document the consumer's Bzlmod tags and generated target labels,
and preserve the implementation files' required load visibility.

## Add or change an API

Write the reference on the definition so Bazel can extract it from the public
load path. Prefer a single public load path per symbol. When one moves, update
the index, examples, tests and generators using the old path.

| If the caller uses | Put the contract here |
| --- | --- |
| A rule, aspect or symbolic macro | Declaration `doc` and each public `attr.*(doc = ...)` |
| A public function or legacy macro | Docstring with `Args:` and `Returns:` when it returns a value |
| A provider | `provider(doc = ..., fields = {...})`, including each field's type or shape, optionality and purpose |
| A repository rule or module extension | Declaration `doc`, each tag's `tag_class(doc = ...)` and the public attributes |
| A build setting, generated label or toolchain type | Its declaration where supported and the usage guide for its label, setup and valid values |

Describe the effect at the point of use. For example, `runtime_deps` names
content targets whose resources must ship because code loads them dynamically.
Give the required providers, the caller-visible outputs or generated targets,
and the conditions that change the result. Explain empty/default behavior when
it matters. State where a path is rooted, which platform configures an input,
and whether a parameter accepts `select()` when the distinction affects the
caller. Follow the repository's `doc` placement and docstring conventions.

For attributes inherited by symbolic macros, inspect the merged interface. Keep
the upstream description for a truly forwarded attribute. Document any local
override, explicitly excluded attribute, or forwarded attribute with a different
effect. Link to Bazel for unchanged common attributes. Explain generated repo
names, `use_repo` and registration at a Bzlmod entry point so consumers can
actually use what it declares.

## Write or repair a usage guide

Keep setup, composition and troubleshooting in the guide. Give a maintained
example with its file context, prerequisites, command and observable result.
Use consumer labels such as `@autoload_rules_godot//godot:defs.bzl`. If a
demonstration needs the Autoload checkout, say so and give its package location.
Keep links usable when the module README and guides are read from a release
archive. Use the best existing example instead of copying source signatures
or maintaining an attribute table by hand.

## Review or verify a contract

1. Compare the public load paths and generated labels to the index and example.
   Check the effective attrs, including overrides and inherited attrs. Check
   each provider field and each extension tag as an independent lookup.
2. Run `bazel test //tests/api:contract_test` in `rules_godot/` for the
   reviewed ruleset contract. Inspect the corresponding
   `bazel-bin/tests/api/*.textproto` when a signature or annotation changes.
   Read the definition and its inherited source for entries Bazel cannot
   extract, such as the Android macro with the upstream private library.
3. For an add-on, inspect its public declarations and the BUILD or MODULE
   call site that exercises the change. Verify the smallest meaningful
   consumer command when the usage or behavior changes.

See the [API documentation recipe](../../../docs/internal/verification-recipes.md#api-documentation)
for current extraction coverage and the [upstream references](references/upstream.md)
when changing documentation tooling.
