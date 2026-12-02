extends Node

func _ready() -> void:
	var image := load("res://tile.svg") as Texture2D
	var tracked_uid := ResourceUID.text_to_id("uid://ba")
	var marker := FileAccess.open("user://texture.json", FileAccess.WRITE)
	if marker == null or image == null:
		get_tree().quit(1)
		return
	marker.store_string(JSON.stringify({
		"width": image.get_width(), "pinned_uid": ResourceUID.get_id_path(tracked_uid),
	}))
	marker.close()
	get_tree().quit()
