extends Node3D

func _ready() -> void:
	var left: Mesh = $Left.mesh
	var right: Mesh = $Right.mesh
	var marker := FileAccess.open("user://mesh.json", FileAccess.WRITE)
	marker.store_string(JSON.stringify({
		"shared_model": left != null and left == right,
		"left_vertices": _vertex_count(left),
		"right_vertices": _vertex_count(right),
	}))
	marker.close()
	get_tree().quit()

func _vertex_count(mesh: Mesh) -> int:
	if mesh == null:
		return 0
	var count := 0
	for surface in mesh.get_surface_count():
		count += mesh.surface_get_arrays(surface)[Mesh.ARRAY_VERTEX].size()
	return count
