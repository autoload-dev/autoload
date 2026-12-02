extends Node

func _ready() -> void:
	var marker := FileAccess.open("user://consumer.json", FileAccess.WRITE)
	marker.store_string(JSON.stringify({
		"extension_loaded": GDExtensionManager.is_extension_loaded("res://companion.gdextension"),
	}))
	marker.close()
	get_tree().quit()
