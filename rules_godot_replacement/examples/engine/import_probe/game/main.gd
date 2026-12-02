extends Node

func _ready() -> void:
	var imported := load("res://import_probe/payload.revision")
	var marker := FileAccess.open("user://startup.json", FileAccess.WRITE)
	marker.store_string(JSON.stringify({
		"source": imported.get_meta("source"),
		"editor_revision": imported.get_meta("editor_revision"),
	}))
	marker.close()
	get_tree().quit()
