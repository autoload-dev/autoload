extends Node

func _ready() -> void:
	var result := {
		"first": OS.has_feature("rules_demo_first"),
		"second": OS.has_feature("rules_demo_second"),
		"unknown": OS.has_feature("rules_demo_unknown"),
	}
	var marker := FileAccess.open("user://features.json", FileAccess.WRITE)
	if marker == null:
		get_tree().quit(1)
		return
	marker.store_string(JSON.stringify(result))
	marker.close()
	get_tree().quit()
