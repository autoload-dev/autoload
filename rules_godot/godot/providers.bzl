"""Public providers for Godot build artifacts."""

GodotEditorInfo = provider(doc = "GodotEditorInfo build contract.", fields = ["version", "capabilities", "tool", "api_digest"])

GodotTemplateInfo = provider(doc = "GodotTemplateInfo build contract.", fields = ["version", "variant", "platform", "capabilities", "abi", "artifacts", "link_info"])

GodotProfileInfo = provider(doc = "GodotProfileInfo build contract.", fields = ["script_mode", "feature_tags", "texture_formats"])

GodotContentInfo = provider(doc = "GodotContentInfo build contract.", fields = ["entries", "manifests", "payloads", "authoring", "requirements", "profiles"])

GodotExtensionInfo = provider(doc = "GodotExtensionInfo build contract.", fields = ["descriptor", "path", "entry_symbol"])

GodotBindingInfo = provider(doc = "GodotBindingInfo build contract.", fields = ["extension", "mode", "native", "target_abi", "companions"])

GodotEditorPluginInfo = provider(doc = "GodotEditorPluginInfo build contract.", fields = ["root", "config", "content", "extensions"])

GodotProjectInfo = provider(doc = "GodotProjectInfo build contract.", fields = ["config", "content", "requirements"])

GodotPackInfo = provider(doc = "GodotPackInfo build contract.", fields = ["pck", "inventory", "profile", "requirements"])

GodotDesktopInfo = provider(doc = "GodotDesktopInfo build contract.", fields = ["executable", "pack", "runtime_files", "distribution"])
