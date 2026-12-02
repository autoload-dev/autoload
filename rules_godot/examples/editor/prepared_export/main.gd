extends Node

func _ready() -> void:
	var resource: Resource
	if ResourceUID.has_id(ResourceUID.text_to_id("uid://b1")):
		resource = load("uid://b1")
	var marker := FileAccess.open("user://prepared.json", FileAccess.WRITE)
	if marker == null:
		get_tree().quit(1)
		return
	marker.store_string(JSON.stringify({
		"value": resource.get_meta("prepared_value", -1) if resource != null else -1,
		"hook": FileAccess.get_file_as_string("res://prepared.marker"),
		"import_library_loaded": GDExtensionManager.is_extension_loaded("res://import_native.gdextension"),
	}))
	marker.close()
	get_tree().quit()
