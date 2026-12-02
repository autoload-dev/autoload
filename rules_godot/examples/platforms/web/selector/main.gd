extends Node

func _ready() -> void:
	var result := {
		"os": OS.get_name(),
		"extension": GDExtensionManager.is_extension_loaded("res://selector.gdextension"),
		"profile_feature": OS.has_feature("rules_selector_specific"),
		"template_release": OS.has_feature("template_release"),
	}
	print("RULES_GODOT_A05_GAME ", JSON.stringify(result))
