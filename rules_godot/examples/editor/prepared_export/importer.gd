@tool
extends EditorImportPlugin

func _get_importer_name() -> String:
	return "rules_godot.prepared"

func _get_visible_name() -> String:
	return "Prepared Import Fixture"

func _get_recognized_extensions() -> PackedStringArray:
	return ["prepared"]

func _get_save_extension() -> String:
	return "res"

func _get_resource_type() -> String:
	return "Resource"

func _get_preset_count() -> int:
	return 1

func _get_preset_name(_preset_index: int) -> String:
	return "Default"

func _get_import_options(_path: String, _preset_index: int) -> Array[Dictionary]:
	return []

func _get_option_visibility(_path: String, _option_name: StringName, _options: Dictionary) -> bool:
	return true

func _import(source: String, save_path: String, _options: Dictionary, _variants: Array[String], _generated: Array[String]) -> Error:
	var native := OS.get_environment("RULES_GODOT_PREPARED_NATIVE_SCALE").to_int()
	if native == 0:
		return ERR_UNCONFIGURED
	var configured := int(ProjectSettings.get_setting("prepared/multiplier", 0))
	if configured == 0:
		return ERR_UNCONFIGURED
	var value := FileAccess.get_file_as_string(source).strip_edges().to_int()
	var resource := Resource.new()
	resource.set_meta("prepared_value", value * configured * native)
	return ResourceSaver.save(resource, save_path + ".res")
