extends Node

func _ready() -> void:
    var marker := FileAccess.open("user://startup.json", FileAccess.WRITE)
    marker.store_string(JSON.stringify({"driver_proof": FileAccess.get_file_as_string("res://driver-proof.txt").strip_edges()}))
    marker.close()
    get_tree().quit()
