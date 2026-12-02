extends Node

func _ready() -> void:
	var source := "vram.png" if "--compressed" in OS.get_cmdline_user_args() else "picture.png"
	var texture := load("res://" + source) as Texture2D
	var sidecar := ConfigFile.new()
	if texture == null or sidecar.load("res://" + source + ".import") != OK:
		get_tree().quit(1)
		return
	var marker := FileAccess.open("user://profile.json", FileAccess.WRITE)
	if marker == null:
		get_tree().quit(1)
		return
	marker.store_string(JSON.stringify({
		"width": texture.get_width(),
		"compressed": sidecar.has_section_key("remap", "path.s3tc"),
	}))
	marker.close()
	get_tree().quit()
