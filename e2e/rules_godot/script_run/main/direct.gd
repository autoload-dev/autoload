extends SceneTree

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	if args != PackedStringArray(["declared value"]):
		push_error("Expected one argument 'declared value', got %s" % [args])
		quit(1)
		return

	var image = load("res://main/icon.svg")
	if not image is Texture2D or image.get_width() != 16:
		push_error("Expected res://main/icon.svg to import as a 16px-wide Texture2D")
		quit(1)
		return

	print("rules_godot: direct project imports and arguments OK")
	quit()
