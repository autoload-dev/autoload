# Documentation

The [ruleset guide](../rules_godot/README.md) serves ruleset consumers.
Root and example READMEs are public-facing. Write usage guides with copyable commands and
visible outcomes. Keep long-lived maintainer material in the [internal reference](internal/AGENTS.md).

Give each fact one owning page and link to the relevant section. Keep commands copyable;
use explicit placeholders such as `//path/to:target` when a user must supply a label.
When moving documentation, update links, generator inputs and owning instructions together.
Preserve a concrete setup and usage path for each supported operating system and feature.

For ordinary prose changes, the pre-push hook runs the documentation conventions. API source changes
use the [API documentation recipe](internal/verification-recipes.md#api-documentation)
and the API skill required by the root guidance.
