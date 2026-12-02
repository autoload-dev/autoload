@tool
extends EditorExportPlugin

func _get_name() -> String:
	return "RulesGodotMarker"

func _export_begin(_features: PackedStringArray, _debug: bool, _path: String, _flags: int) -> void:
	var source := OS.get_environment("RULES_GODOT_EXPORT_INPUTS").path_join("examples/editor/hook_input.txt")
	var bytes := FileAccess.get_file_as_bytes(source)
	if bytes.is_empty():
		push_error("Missing rules_godot export-hook input")
		return
	add_file("res://build_marker.txt", bytes, false)
