extends RefCounted

# The release distributes each inventory alongside its immutable PCK.
static func mount(base: String, base_inventory: String, addon: String, addon_inventory: String) -> bool:
    var installed = JSON.parse_string(FileAccess.get_file_as_string(base_inventory))
    var downloaded = JSON.parse_string(FileAccess.get_file_as_string(addon_inventory))
    if not installed is Dictionary or not downloaded is Dictionary:
        return false
    if installed.get("schema") != 1 or downloaded.get("schema") != 1:
        return false
    var digest := FileAccess.get_sha256(base)
    if digest.is_empty() or digest != installed.get("pck_sha256") or digest != downloaded.get("against"):
        return false
    if FileAccess.get_sha256(addon) != downloaded.get("pck_sha256"):
        return false
    return ProjectSettings.load_resource_pack(addon, true)
