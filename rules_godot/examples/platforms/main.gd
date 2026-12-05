extends Node

func _ready() -> void:
    var extension_path := "res://probe.gdextension"
    var extension_ok := GDExtensionManager.is_extension_loaded(extension_path)
    if not extension_ok:
        extension_ok = GDExtensionManager.load_extension(extension_path) == GDExtensionManager.LOAD_STATUS_OK
    var result := {"os": OS.get_name(), "extension": extension_ok}
    if OS.has_feature("android"):
        var sdk := Engine.get_singleton("RulesGodotSdk")
        result["sdk_callback"] = sdk != null and sdk.hasCallback()
    if OS.has_feature("web"):
        var installed := ProjectSettings.load_resource_pack("/winter.pck", false)
        result["dlc"] = installed and FileAccess.get_file_as_string("res://winter.txt").strip_edges() == "winter"
    var marker := JSON.stringify(result)
    print("RULES_GODOT_PLATFORM ", marker)
    var file := FileAccess.open("user://platform.json", FileAccess.WRITE)
    if file:
        file.store_string(marker)
        file.close()
