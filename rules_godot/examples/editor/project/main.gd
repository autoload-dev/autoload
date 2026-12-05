extends Node

func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	print("EDITOR_EXAMPLE_GAME=", ExampleScore.total())
	if "--once" in args:
		get_tree().quit(0 if ExampleScore.total() == 42 else 1)
	elif "--verify-import" in args:
		var number := load("res://numbers/answer.number")
		var answer: int = number.get_meta("answer") if number != null else -1
		_finish({"answer": answer, "tagged": bool(number.get_meta("tagged")) if number != null else false})
	elif "--verify-hook" in args:
		_finish({"marker": FileAccess.get_file_as_string("res://build_marker.txt").strip_edges()})

func _finish(result: Dictionary) -> void:
	var marker := FileAccess.open("user://proof.json", FileAccess.WRITE)
	if marker == null:
		get_tree().quit(1)
		return
	marker.store_string(JSON.stringify(result))
	marker.close()
	get_tree().quit()
