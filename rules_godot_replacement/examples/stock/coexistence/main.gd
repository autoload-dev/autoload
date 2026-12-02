extends Node

const Indices = preload("res://indices.gd")

func _ready() -> void:
	var arguments := OS.get_cmdline_user_args()
	var second := "conflict" if "--collide" in arguments else "beta"
	var order: Array[String] = ["alpha", second]
	if "--reverse" in arguments:
		order.reverse()
	var resources := OS.get_executable_path().get_base_dir().get_base_dir().path_join("Resources")
	var result := Indices.mount(resources, order)
	if result.get("error", "").is_empty():
		var known := []
		for row in ProjectSettings.get_global_class_list():
			known.append(str(row.get("class", "")))
		result["both_classes"] = "CoexistAlpha" in known and "CoexistBeta" in known
		var calls := []
		for uid in ["uid://ba", "uid://bb"]:
			var identity := ResourceUID.text_to_id(uid)
			if not ResourceUID.has_id(identity):
				continue
			var script := load(uid) as Script
			if script != null:
				calls.append(script.new().proof())
		result["both_uids_load"] = calls == ["alpha", "beta"]
		result["reversed"] = "--reverse" in arguments
	else:
		result["alpha_mounted"] = ResourceLoader.exists("res://addons/alpha.gd")
	var marker := FileAccess.open("user://coexistence.json", FileAccess.WRITE)
	if marker == null:
		get_tree().quit(1)
		return
	marker.store_string(JSON.stringify(result))
	marker.close()
	get_tree().quit()
