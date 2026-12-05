extends Node

func _ready() -> void:
	var result := {
		"os": OS.get_name(),
		"args": OS.get_cmdline_user_args(),
		"extension": GDExtensionManager.is_extension_loaded("res://selector.gdextension"),
		"profile_feature": OS.has_feature("rules_linux_specific"),
		"template_release": OS.has_feature("template_release"),
		"native": OS.get_environment("RULES_GODOT_A05_MARKER"),
		"companion": OS.get_environment("RULES_GODOT_A04_COMPANION"),
	}
	var encoded := JSON.stringify(result)
	print("RULES_GODOT_LINUX_SELECTOR ", encoded)
	var marker := FileAccess.open("user://selector.json", FileAccess.WRITE)
	if marker == null:
		get_tree().quit(1)
		return
	marker.store_string(encoded)
	marker.close()
	get_tree().quit()
