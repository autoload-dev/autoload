extends Node

func _ready() -> void:
    var probe := RulesGodotBuildProbe.new()
    var marker := FileAccess.open("user://startup.json", FileAccess.WRITE)
    marker.store_string(JSON.stringify({"revision": probe.revision()}))
    marker.close()
    get_tree().quit()
