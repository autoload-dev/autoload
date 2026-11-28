"""Tests of the web packager over a stand-in template, pack and facts."""

import json
import shutil
import tempfile
import unittest
import zipfile
from argparse import Namespace
from pathlib import Path

from tools.platforms import package_web
from tools.platforms.shell_common import Facts

_SHELL = """<title>$GODOT_PROJECT_NAME</title>
$GODOT_HEAD_INCLUDE
<body style="background:$GODOT_SPLASH_COLOR" class="$GODOT_SPLASH_CLASSES"><img src="$GODOT_SPLASH">
<script src="$GODOT_URL"></script>
<script>const GODOT_CONFIG = $GODOT_CONFIG; const threads = $GODOT_THREADS_ENABLED;</script>
"""

_FACTS = {
    "options": {
        "html/canvas_resize_policy": 1,
        "html/experimental_virtual_keyboard": False,
        "html/focus_canvas_on_start": False,
        "html/export_icon": True,
        "html/head_include": '<meta name="theme-color" content="#242424">',
        "progressive_web_app/enabled": False,
        "progressive_web_app/ensure_cross_origin_isolation_headers": True,
        "threads/godot_pool_size": 4,
        "threads/emscripten_pool_size": 8,
        "variant/thread_support": False,
        "variant/extensions_support": False,
    },
    "settings": {
        "application/config/name": "Game",
        "application/boot_splash/bg_color": [0.2, 0.4, 0.6, 1.0],
        "application/boot_splash/show_image": True,
        "application/boot_splash/stretch_mode": 1,
        "application/boot_splash/use_filter": False,
    },
    "versions": {},
    "name_translations": {},
}


_ANALYSIS_DEFAULTS = {
    "progressive_web_app/enabled": False,
    "progressive_web_app/ensure_cross_origin_isolation_headers": True,
}


# Godot 4.7's web exporter, as the engine profile's web_export holds it.
_PROFILE = {
    "page_name": "index",
    "pwa_template_files": ["godot.service.worker.js", "godot.offline.html"],
    "pwa_icon_sizes": [144, 180, 512],
    "displays": ["fullscreen", "standalone", "minimal-ui", "browser"],
    "orientations": ["any", "landscape", "portrait"],
    "default_name": "Godot Game",
    "cache_name_length": 16,
    "cached_before_icons": [".html", ".js", ".offline.html"],
    "cached_page_icons": [".icon.png", ".apple-touch-icon.png"],
    "cached_after_icons": [".audio.worklet.js", ".audio.position.worklet.js"],
    "on_demand_files": [".wasm", ".pck"],
    "extension_files": [".side.wasm"],
}

_WEB = package_web.Exporter.load(_PROFILE)


class AnalysisDefaultsTest(unittest.TestCase):
    def test_godots_defaults_match_the_profile(self) -> None:
        facts = Facts(_FACTS | {"option_defaults": dict(_ANALYSIS_DEFAULTS)})
        package_web.check_analysis_defaults(facts, _ANALYSIS_DEFAULTS)

    def test_a_changed_godot_default_fails_and_names_both(self) -> None:
        changed = _ANALYSIS_DEFAULTS | {
            "progressive_web_app/ensure_cross_origin_isolation_headers": False
        }
        with self.assertRaisesRegex(
            SystemExit,
            "progressive_web_app/ensure_cross_origin_isolation_headers: rules_godot's engine "
            "profile has the default true, Godot's exporter false",
        ):
            package_web.check_analysis_defaults(
                Facts(_FACTS | {"option_defaults": changed}), _ANALYSIS_DEFAULTS
            )


class PageTest(unittest.TestCase):
    def test_placeholders_follow_the_export_as_godot_fills_them(self) -> None:
        page = package_web.page(
            _SHELL,
            Facts(_FACTS),
            package_web.Delivery(Path("."), file_sizes={"index.pck": 3, "index.wasm": 5}),
            _WEB,
        )
        self.assertIn("<title>Game</title>", page)
        self.assertIn(
            'href="index.icon.png" />\n<link rel="apple-touch-icon" href="index.apple-touch-icon.png"/>\n<meta name="theme-color"',
            page,
        )
        self.assertIn(
            'background:#336699" class="show-image--true fullsize--true use-filter--false"><img src="index.png">',
            page,
        )
        self.assertIn(
            'const GODOT_CONFIG = {"args":[],"canvasResizePolicy":1,"emscriptenPoolSize":8,'
            '"ensureCrossOriginIsolationHeaders":true,"executable":"index","experimentalVK":false,'
            '"fileSizes":{"index.pck":3,"index.wasm":5},"focusCanvas":false,"gdextensionLibs":[],'
            '"godotPoolSize":4}; const threads = false;',
            page,
        )

    def test_every_line_ends_with_a_newline_as_godots_replacement_writes_it(self) -> None:
        self.assertEqual(
            "a\nb\n\n",
            package_web.page(
                "a\nb\n", Facts(_FACTS), package_web.Delivery(Path(".")), _WEB
            ),
        )


_PWA_FACTS = _FACTS | {
    "options": _FACTS["options"]
    | {
        "progressive_web_app/enabled": True,
        "progressive_web_app/display": 2,
        "progressive_web_app/orientation": 1,
        "progressive_web_app/background_color": [0.0, 0.0, 1.0, 1.0],
    },
}


class ProgressiveWebAppTest(unittest.TestCase):
    def test_manifest_follows_the_options_as_godot_writes_it(self) -> None:
        self.assertEqual(
            '{"background_color":"#0000ff","display":"minimal-ui","icons":['
            '{"sizes":"144x144","src":"index.144x144.png","type":"image/png"},'
            '{"sizes":"180x180","src":"index.180x180.png","type":"image/png"},'
            '{"sizes":"512x512","src":"index.512x512.png","type":"image/png"}],'
            '"name":"Game","orientation":"landscape","start_url":"./index.html"}',
            package_web.manifest(Facts(_PWA_FACTS), _WEB),
        )

    def test_an_icon_godot_cannot_load_fails_as_godots_export_does(self) -> None:
        facts = Facts(_PWA_FACTS | {"unreadable": {"pwa_180.png": "res://icon.txt"}})
        with self.assertRaisesRegex(
            SystemExit,
            'progressive_web_app/icon_180x180: Could not read file: "res://icon.txt".',
        ):
            package_web.check_pwa_icons(facts, _WEB)
        package_web.check_pwa_icons(Facts(_PWA_FACTS), _WEB)

    def test_the_isolation_reload_waits_for_the_service_worker(self) -> None:
        godot = (
            "\t\t\t\t\tif (registration != null) {\n"
            "\t\t\t\t\t\treturn Promise.reject(new Error('Service worker already exists.'));\n"
            "\t\t\t\t\t}\n"
            "\t\t\t\t\treturn registration;\n"
            "\t\t\t\t}).then(() => engine.installServiceWorker()),\n"
            "\t\t\t]).then(() => {\n"
            "\t\t\t\t// Reload if there was no error.\n"
            "\t\t\t\twindow.location.reload();\n"
        )
        page = package_web.isolation_reload(godot)
        self.assertIn("registration != null && navigator.serviceWorker.controller", page)
        self.assertIn(".then(() => navigator.serviceWorker.ready)", page)
        self.assertIn("if (reloads >= 2)", page)
        # A page without Godot's code stays as it is.
        self.assertEqual("<html></html>", package_web.isolation_reload("<html></html>"))

    def test_an_application_with_extensions_caches_their_side_modules_on_demand(
        self,
    ) -> None:
        installed, on_demand = package_web._cached_files(
            Facts(_PWA_FACTS), _WEB, ["libsqlite.wasm"]
        )
        self.assertNotIn("libsqlite.wasm", installed)
        self.assertEqual(
            ["index.wasm", "index.pck", "index.side.wasm", "libsqlite.wasm"], on_demand
        )
        _, without = package_web._cached_files(Facts(_PWA_FACTS), _WEB)
        self.assertEqual(["index.wasm", "index.pck"], without)

    def test_the_page_lists_the_extensions_side_modules(self) -> None:
        config = package_web.page_config(
            Facts(_FACTS), package_web.Delivery(Path("."), ("libsqlite.wasm",)), _WEB
        )
        self.assertEqual(["libsqlite.wasm"], config["gdextensionLibs"])

    def test_cache_version_follows_the_cached_files(self) -> None:
        site = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, site, True)
        installed, on_demand = package_web._cached_files(Facts(_PWA_FACTS), _WEB)
        for name in installed + on_demand:
            (site / name).write_text(name)
        template = "const CACHE_VERSION = '___GODOT_VERSION___';"
        first = package_web.service_worker(
            template, Facts(_PWA_FACTS), package_web.Delivery(site), _WEB
        )
        self.assertEqual(
            first,
            package_web.service_worker(
                template, Facts(_PWA_FACTS), package_web.Delivery(site), _WEB
            ),
        )
        (site / "index.pck").write_text("another pack")
        self.assertNotEqual(
            first,
            package_web.service_worker(
                template, Facts(_PWA_FACTS), package_web.Delivery(site), _WEB
            ),
        )


class ExportTest(unittest.TestCase):
    def test_files_are_named_after_the_page(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        runtime = root / "template"
        runtime.mkdir()
        for name in [
            "godot.js",
            "godot.wasm",
            "godot.audio.worklet.js",
            "godot.service.worker.js",
            "godot.offline.html",
        ]:
            (runtime / name).write_text(name)
        (runtime / "godot.html").write_text(_SHELL)
        images = root / "images"
        images.mkdir()
        for name in ["icon.png", "apple-touch-icon.png", "splash.png"]:
            (images / name).write_text(name)
        (root / "pack.pck").write_text("pck")
        (root / "facts.json").write_text(json.dumps(_FACTS))
        (root / "profile.json").write_text(json.dumps(_PROFILE))
        package_web.export(
            Namespace(
                runtime=runtime,
                pack=root / "pack.pck",
                facts=root / "facts.json",
                profile=root / "profile.json",
                analysis_defaults="{}",
                images=images,
                shell=None,
                offline_page=None,
                extension=[],
                output=root / "site",
                archive=root / "site.zip",
            )
        )
        names = sorted(path.name for path in (root / "site").iterdir())
        self.assertEqual(
            [
                "index.apple-touch-icon.png",
                "index.audio.worklet.js",
                "index.html",
                "index.icon.png",
                "index.js",
                "index.pck",
                "index.png",
                "index.wasm",
            ],
            names,
        )
        self.assertEqual(names, sorted(zipfile.ZipFile(root / "site.zip").namelist()))


if __name__ == "__main__":
    unittest.main()
