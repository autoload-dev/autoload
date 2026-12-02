extends Node

func _ready() -> void:
	var result := GDExtensionManager.is_extension_loaded("res://probe.gdextension")
	var proof := FileAccess.open("user://extension.json", FileAccess.WRITE)
	if proof != null:
		proof.store_string(JSON.stringify({"loaded": result}))
		proof.close()
	print("DESKTOP_EXTENSION_LOADED=", result)
	get_tree().quit(0 if result else 1)
