@tool
extends Node


static func _static_init() -> void:
    mark("static_init")


func _init() -> void:
    mark("init")


func _ready() -> void:
    mark("ready")


func adjust(value: int) -> int:
    return value + 1


static func mark(callback: String) -> void:
    var file := FileAccess.open("res://%s.marker" % callback, FileAccess.WRITE)
    if file != null:
        file.store_line(callback)
