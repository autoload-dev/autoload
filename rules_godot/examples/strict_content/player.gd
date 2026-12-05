extends StrictCounter

const Bridge = preload("res://bridge.gd")


func values() -> Array[int]:
    return [Services.adjust(count()), SceneServices.adjust(count())]
