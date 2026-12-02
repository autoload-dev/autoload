@tool
extends EditorExportPlugin

func _get_name() -> String:
	return "PreparedResourceProbe"

func _export_begin(_features: PackedStringArray, _debug: bool, _path: String, _flags: int) -> void:
	var resource_path := "res://value.prepared"
	var counter := -1
	if ResourceLoader.exists(resource_path):
		var resource := load(resource_path)
		if resource != null:
			counter = int(resource.get_meta("prepared_value", -1))
	add_file("res://prepared.marker", str(counter).to_utf8_buffer(), false)
