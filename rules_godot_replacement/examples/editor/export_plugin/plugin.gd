@tool
extends EditorPlugin

var hook: EditorExportPlugin

func _enter_tree() -> void:
	hook = preload("marker.gd").new()
	add_export_plugin(hook)

func _exit_tree() -> void:
	remove_export_plugin(hook)
