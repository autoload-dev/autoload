@tool
extends EditorPlugin


func _enter_tree() -> void:
    _check.call_deferred()


func _check() -> void:
    # Let the editor populate its class and UID caches and prepare resources
    # before asking the compiler to load scripts.
    var filesystem := EditorInterface.get_resource_filesystem()
    await get_tree().process_frame
    while filesystem.is_scanning():
        await get_tree().process_frame

    var args := OS.get_cmdline_user_args()
    var paths: Array = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
    var loaded: Array[Resource] = []
    var missing: Array[String] = []
    for path: String in paths:
        var script := ResourceLoader.load(path, "GDScript")
        if script == null:
            missing.append(path)
        else:
            loaded.append(script)

    var report := FileAccess.open(args[1], FileAccess.WRITE)
    if report == null:
        get_tree().quit(1)
        return
    report.store_string(JSON.stringify({"checked": loaded.size() + missing.size(), "missing": missing}))
    report.close()
    get_tree().quit()
