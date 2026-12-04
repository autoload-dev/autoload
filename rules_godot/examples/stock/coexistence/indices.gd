extends RefCounted

const UID_CACHE := "res://.godot/uid_cache.bin"
const CLASS_CACHE := "res://.godot/global_script_class_cache.cfg"

static func _read_inventory(path: String) -> Dictionary:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if parsed is Dictionary and parsed.get("schema") == 1:
		return parsed
	return {}


static func _runtime_paths(inventory: Dictionary) -> Dictionary:
	var paths := {}
	for entry in inventory.get("entries", []):
		var path: String = entry["path"]
		if path in [UID_CACHE, CLASS_CACHE]:
			continue
		paths[path] = true
		if path.ends_with(".import"):
			paths[path.trim_suffix(".import")] = true
		elif path.ends_with(".remap"):
			paths[path.trim_suffix(".remap")] = true
	return paths


static func _merge(current: Dictionary, additional: Dictionary, message: String) -> String:
	for key in additional:
		if key in current:
			return message + key
		current[key] = additional[key]
	return ""


static func _extend(inventory: Dictionary, indices: Dictionary) -> String:
	var error := _merge(indices.paths, _runtime_paths(inventory), "runtime path collision: ")
	if not error.is_empty():
		return error
	error = _merge(indices.uids, inventory.get("uids", {}), "UID collision: ")
	if not error.is_empty():
		return error
	return _merge(indices.classes, inventory.get("global_classes", {}), "global class collision: ")


static func _matches_pack(inventory: Dictionary, digest: String) -> bool:
	return not digest.is_empty() and inventory.get("pck_sha256") == digest


static func _validate_dlc(resources: String, name: String, base_digest: String, indices: Dictionary) -> Dictionary:
	var file := resources.path_join("packs/" + name + ".pck")
	var inventory := _read_inventory(resources.path_join("packs/" + name + ".inventory.json"))
	var digest := FileAccess.get_sha256(file)
	if not _matches_pack(inventory, digest) or inventory.get("against") != base_digest:
		return {"error": "DLC inventory mismatch: " + name}
	return {"file": file, "error": _extend(inventory, indices)}


static func _validated_packs(resources: String, order: Array[String], indices: Dictionary) -> Dictionary:
	var base := _read_inventory(resources.path_join("base.inventory.json"))
	var base_digest := FileAccess.get_sha256(resources.path_join("game.pck"))
	if not _matches_pack(base, base_digest):
		return {"error": "base inventory mismatch"}
	var error := _extend(base, indices)
	if not error.is_empty():
		return {"error": error}
	var packs: Array[String] = []
	for name in order:
		var result := _validate_dlc(resources, name, base_digest, indices)
		if not result.error.is_empty():
			return {"error": result.error}
		packs.append(result.file)
	return {"packs": packs, "error": ""}


static func _write_index(uids: Dictionary, classes: Dictionary) -> String:
	var prefix := "user://coexistence-%s" % OS.get_process_id()
	var uid_file := prefix + ".uid-cache"
	var class_file := prefix + ".class-cache"
	var index := prefix + ".pck"
	var stream := FileAccess.open(uid_file, FileAccess.WRITE)
	if stream == null:
		return ""
	stream.store_32(uids.size())
	var keys := uids.keys()
	keys.sort()
	for uid in keys:
		var path := str(uids[uid]).to_utf8_buffer()
		stream.store_64(ResourceUID.text_to_id(uid))
		stream.store_32(path.size())
		stream.store_buffer(path)
	stream.close()
	var cache := ConfigFile.new()
	var rows := []
	keys = classes.keys()
	keys.sort()
	for name in keys:
		rows.append(classes[name])
	cache.set_value("", "list", rows)
	if cache.save(class_file) != OK:
		return ""
	var packer := PCKPacker.new()
	if packer.pck_start(index) != OK:
		return ""
	if packer.add_file(UID_CACHE, uid_file) != OK or packer.add_file(CLASS_CACHE, class_file) != OK:
		return ""
	return index if packer.flush() == OK else ""


# Validate the promised set against installed files and each other before mounting any DLC.
static func mount(resources: String, order: Array[String]) -> Dictionary:
	var indices := {"paths": {}, "uids": {}, "classes": {}}
	var validated := _validated_packs(resources, order, indices)
	if not validated.error.is_empty():
		return {"error": validated.error}

	# Individual DLC indices describe the base plus one DLC. Overlay a
	# union after mounting the promised set so Godot reads one index.
	var index := _write_index(indices.uids, indices.classes)
	if index.is_empty():
		return {"error": "unable to write joint index"}
	for file in validated.packs:
		if not ProjectSettings.load_resource_pack(file, true):
			return {"error": "unable to mount DLC"}
	if not ProjectSettings.load_resource_pack(index, true):
		return {"error": "unable to mount joint index"}
	return {"error": ""}
