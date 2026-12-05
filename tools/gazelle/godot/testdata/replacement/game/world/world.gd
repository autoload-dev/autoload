extends Node

const Logic = preload("../scripts/logic.gd")

func help_text() -> String:
	return FileAccess.get_file_as_string("res://data/guide.txt")

func payload(name: String) -> String:
	return FileAccess.get_file_as_string("res://payload/" + name + ".txt")
