extends Node

const ATLAS := "res://atlas.png"
const MODEL := "res://triangle.gltf"

func _ready() -> void:
	var scene := load(MODEL) as PackedScene
	var texture_uid_resolves := false
	var scene_uses_texture := false
	if scene:
		for dependency in ResourceLoader.get_dependencies(MODEL):
			var uid := ResourceUID.text_to_id(dependency.get_slice("::", 0))
			if ResourceUID.has_id(uid) and ResourceUID.get_id_path(uid) == ATLAS:
				texture_uid_resolves = true
		var model := scene.instantiate()
		var meshes := model.find_children("*", "MeshInstance3D", true, false)
		var mesh: MeshInstance3D
		if model is MeshInstance3D:
			mesh = model
		elif not meshes.is_empty():
			mesh = meshes[0]
		if mesh:
			var material := mesh.get_active_material(0) as BaseMaterial3D
			scene_uses_texture = material != null and material.albedo_texture == load(ATLAS)
		model.free()
	if not texture_uid_resolves or not scene_uses_texture:
		printerr("Atlas UID resolves: %s, scene uses atlas: %s" % [texture_uid_resolves, scene_uses_texture])
		get_tree().quit(1)
		return
	print("Compiled scene resolved its atlas by UID")
	get_tree().quit()
