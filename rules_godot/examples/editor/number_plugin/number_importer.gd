@tool
extends EditorImportPlugin

func _get_importer_name() -> String:
	return "rules_godot.number"

func _get_visible_name() -> String:
	return "Rules Godot Number"

func _get_recognized_extensions() -> PackedStringArray:
	return ["number"]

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

func _import(source_file: String, save_path: String, _options: Dictionary, _platform_variants: Array[String], _gen_files: Array[String]) -> Error:
	var factor_path := source_file.get_basename() + ".factor"
	if not FileAccess.file_exists(factor_path):
		return ERR_FILE_NOT_FOUND
	var number := FileAccess.get_file_as_string(source_file).strip_edges().to_int()
	var factor := FileAccess.get_file_as_string(factor_path).strip_edges().to_int()
	var result := Resource.new()
	result.set_meta("answer", number * factor)
	result.set_meta("tagged", "number_profile_test" in OS.get_environment("RULES_GODOT_CONTENT_PROFILE"))
	return ResourceSaver.save(result, save_path + ".res")
