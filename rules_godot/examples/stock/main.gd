extends Node

func _ready() -> void:
    var greeting := FileAccess.get_file_as_string("res://text/greeting.txt").strip_edges()
    var state := {"greeting": greeting, "length": greeting.length()}
    if "--check-dlc" in OS.get_cmdline_user_args():
        var dir := OS.get_executable_path().get_base_dir()
        if OS.has_feature("macos"):
            dir = dir.path_join("../Resources").simplify_path()
        var before := load("res://main.gd")
        state["mounted"] = preload("res://mount.gd").mount(
            dir.path_join("game.pck"), dir.path_join("base.inventory.json"),
            dir.path_join("packs/winter.pck"), dir.path_join("winter.inventory.json"))
        var snow = ResourceLoader.load("uid://bc3abe")
        state["temperature"] = snow.new().temperature() if snow != null else 0
        state["base_resource_retained"] = before == load("uid://b224422")
        state["class_registered"] = ProjectSettings.get_global_class_list().any(
            func(item): return item["class"] == "WinterClimate")
    var result := FileAccess.open("user://startup.json", FileAccess.WRITE)
    result.store_string(JSON.stringify(state))
    result.close()
    get_tree().quit()
