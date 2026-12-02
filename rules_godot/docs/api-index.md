# Public Starlark API inventory

Run these commands from the rules_godot checkout to replace either inventory
in the shared work ledger. The importer reads committed Git blobs by full
commit ID. The local scope defaults to `HEAD` and accepts `--ref`. The
Autoload scope reads `origin/main` in the supplied local clone. It uses the
clone's existing remote-tracking ref and leaves both checkouts untouched.

```sh
python3 tools/index_api.py local
python3 tools/index_api.py autoload /path/to/autoload
python3 tools/work.py search godot_engines --kind api
python3 tools/work.py show 'api:local:@autoload_rules_godot//godot:defs.bzl%godot_web_distribution'
```

Starlark records use `api:<scope>:<load-label>%<symbol>`. The record's
revision and repo-relative source location identify the public definition or
assignment. The body identifies the entrypoint declaration, aliases and loads
on the way to the implementation, and source locations for extracted
attributes. The importer removes keys absent from the refreshed inventory in
the same SQLite transaction as the upserts. A refresh operates on one scope.

## Coverage

- Local entrypoints come from explicit public `.bzl` exports in BUILD files
  outside examples, tests and private packages. The local reviewed contract
  in `tests/api/contract.json` supplies consumer-facing attribute types,
  defaults and result descriptions for matching entries, plus the designated
  support targets. For example, the Web distribution's public load label is
  `//godot:defs.bzl` and its implementation is in `web/defs.bzl`.
- Autoload entrypoints come from `_BCR_DOCS` in `rules_godot/BUILD.bazel`.
  This covers the embedded ruleset module. Add-on modules and repository
  tooling are outside that declaration.
- The importer reads top-level functions and assignments, follows explicit
  re-exports, and captures function signatures, provider fields, module
  extension tags, literal attributes, simple shared attribute dictionaries,
  symbolic macro inheritance and docstrings. External re-exports retain
  their external label and symbol.
- Extraction uses Python's syntax tree for the source forms present in these
  repositories. It leaves unsupported attribute expressions under
  `unexpanded_attributes` with their source locations. Defaults and
  constraints involving symbols or calls retain their source spelling.
  Bazel's implicit/common attributes, configured values, generated targets
  and runtime behavior require separate evidence. For Autoload, output and
  result descriptions come from docstrings or explicit `provides`.
