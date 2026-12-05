extends Node


func _ready() -> void:
	if not ClassDB.class_exists("BazelProbe"):
		push_error("The custom module of the source-built engine is missing")
		get_tree().quit(1)
		return
	var probe = ClassDB.instantiate("BazelProbe")
	print("rules_godot: BazelProbe answer %s" % probe.call("answer"))
	print("rules_godot: engine name %s" % probe.call("engine_name"))
	if probe.call("answer") != 42:
		push_error("The custom module of the source-built engine returned a wrong value")
		get_tree().quit(1)
		return
	if probe.call("engine_name") != "Godot Engine with Bazel patch":
		push_error("The engine source patch was not applied")
		get_tree().quit(1)
		return
	var marker := FileAccess.open("user://probe.json", FileAccess.WRITE)
	if marker == null:
		push_error("Could not write the source-engine probe")
		get_tree().quit(1)
		return
	marker.store_string(JSON.stringify({
		"answer": probe.call("answer"),
		"code_edit": ClassDB.class_exists("CodeEdit"),
		"engine_name": probe.call("engine_name"),
		"minor": Engine.get_version_info()["minor"],
		"tree": ClassDB.class_exists("Tree"),
	}))
	marker.close()
	get_tree().quit(0)
