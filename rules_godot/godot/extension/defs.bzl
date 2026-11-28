"""Extensions and the extension libraries they load."""

load("//godot/extension/private:extension.bzl", _godot_extension = "godot_extension")
load("//godot/extension/private:extension_library.bzl", _godot_extension_library = "godot_extension_library")

godot_extension = _godot_extension
godot_extension_library = _godot_extension_library
