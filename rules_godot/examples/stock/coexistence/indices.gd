extends RefCounted

const UID_CACHE := "res://.godot/uid_cache.bin"
const CLASS_CACHE := "res://.godot/global_script_class_cache.cfg"

# The product promises simultaneous use of these named DLCs. Validate all
# of them against the installed files and each other before mounting any.
static func mount(resources: String, order: Array[String]) -> Dictionary:
	var paths := {}
	var uids := {}
	var classes := {}
	var base_pack := resources.path_join("game.pck")
	var base := _read_inventory(resources.path_join("base.inventory.json"))
	var base_digest := FileAccess.get_sha256(base_pack)
	if base_digest.is_empty() or base.get("pck_sha256") != base_digest:
		return {"error": "base inventory mismatch"}
	var error := _extend(base, paths, uids, classes)
	if not error.is_empty():
		return {"error": error}
	var packs: Array[String] = []
	for name in order:
		var file := resources.path_join("packs/" + name + ".pck")
		var inventory := _read_inventory(resources.path_join("packs/" + name + ".inventory.json"))
		var digest := FileAccess.get_sha256(file)
		if digest.is_empty() or inventory.get("against") != base_digest or inventory.get("pck_sha256") != digest:
			return {"error": "DLC inventory mismatch: " + name}
		error = _extend(inventory, paths, uids, classes)
		if not error.is_empty():
			return {"error": error}
		packs.append(file)

	# Individual DLC indices describe the base plus one DLC. Overlay a
	# union after mounting the promised set so Godot reads one index.
	var index := _write_index(uids, classes)
	if index.is_empty():
		return {"error": "unable to write joint index"}
	for file in packs:
		if not ProjectSettings.load_resource_pack(file, true):
			return {"error": "unable to mount DLC"}
	if not ProjectSettings.load_resource_pack(index, true):
		return {"error": "unable to mount joint index"}
	return {"error": ""}


static func _read_inventory(path: String) -> Dictionary:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if parsed is Dictionary and parsed.get("schema") == 1:
		return parsed
	return {}


static func _extend(inventory: Dictionary, paths: Dictionary, uids: Dictionary, classes: Dictionary) -> String:
	var local := {}
	for entry in inventory.get("entries", []):
		var path: String = entry["path"]
		if path in [UID_CACHE, CLASS_CACHE]:
			continue
		local[path] = true
		for ending in [".import", ".remap"]:
			if path.ends_with(ending):
				local[path.trim_suffix(ending)] = true
	for path in local:
		if path in paths:
			return "runtime path collision: " + path
		paths[path] = true
	for uid in inventory.get("uids", {}):
		if uid in uids:
			return "UID collision: " + uid
		uids[uid] = inventory["uids"][uid]
	for name in inventory.get("global_classes", {}):
		if name in classes:
			return "global class collision: " + name
		classes[name] = inventory["global_classes"][name]
	return ""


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
