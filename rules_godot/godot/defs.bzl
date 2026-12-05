"""Public Godot build rules."""

load("//godot/private:content.bzl", _assets = "godot_asset_set", _content = "godot_content", _profile = "godot_content_profile", _project = "godot_project")
load("//godot/private:desktop.bzl", _linux_distribution = "godot_linux_distribution", _pack_test = "godot_pack_test")
load("//godot/private:editor.bzl", _editor = "godot_editor", _editor_plugin = "godot_editor_plugin", _export_pack = "godot_export_pack", _import = "godot_import", _test = "godot_test")
load("//godot/private:engine.bzl", _binding = "godot_extension_binding", _extension = "godot_gdextension", _prebuilt = "godot_prebuilt_engine")
load("//godot/private:engine_source.bzl", _engine = "godot_engine")
load("//godot/private:pack.bzl", _pack = "godot_pack")
load("//web:defs.bzl", _web_distribution = "godot_web_distribution")

godot_asset_set = _assets
godot_content = _content
godot_content_profile = _profile
godot_project = _project
godot_pack = _pack
godot_prebuilt_engine = _prebuilt
godot_extension_binding = _binding
godot_gdextension = _extension

godot_engine = _engine

godot_linux_distribution = _linux_distribution
godot_pack_test = _pack_test

godot_web_distribution = _web_distribution

godot_editor_plugin = _editor_plugin
godot_editor = _editor
godot_test = _test
godot_import = _import
godot_export_pack = _export_pack
