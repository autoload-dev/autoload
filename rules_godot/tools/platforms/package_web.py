"""
Write Godot's web export of a pack from a web template, as EditorExportPlatformWeb does.

export_project names every file after the page: the template's files, with godot
replaced by the page's name, the PCK, the boot splash and the page's icons. It fills
the HTML shell's $GODOT_* placeholders line by line from the export options and project
settings (_fix_html). This tool does the same with what Godot decided for the pack's
export, the facts, and the images Godot rendered for it. The directory and a
deterministic ZIP of it are the outputs.

A progressive web app adds the service worker, the offline page, the web manifest and its
icons, as _build_pwa writes them. The service worker's cache version is a digest of the
files it caches rather than Godot's export time, so it changes exactly when they do.

Sections: Page, Progressive web app, Files.
"""

import argparse
import dataclasses
import hashlib
import json
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from tools.platforms.shell_common import Facts, color_html
from tools.platforms.zip_archive import write_zip


@dataclasses.dataclass(frozen=True)
class Exporter:
    """
    The values of Godot's web exporter, from rules_godot's engine profile of the Godot minor
    (web_export in godot/private/engine/profiles.bzl).

    What stays in this tool is how Godot uses them, such as the order it fills the page
    in, which the parity test compares with Godot's export.
    """

    page_name: str
    pwa_template_files: tuple[str, ...]
    pwa_icon_sizes: tuple[int, ...]
    displays: tuple[str, ...]
    orientations: tuple[str, ...]
    default_name: str
    cache_name_length: int
    cached_before_icons: tuple[str, ...]
    cached_page_icons: tuple[str, ...]
    cached_after_icons: tuple[str, ...]
    on_demand_files: tuple[str, ...]
    extension_files: tuple[str, ...]

    @classmethod
    def load(cls, data: Mapping[str, Any]) -> Exporter:
        """The exporter of the profile's web_export, which also holds values for analysis."""
        return cls(
            page_name=str(data["page_name"]),
            pwa_template_files=tuple(data["pwa_template_files"]),
            pwa_icon_sizes=tuple(int(size) for size in data["pwa_icon_sizes"]),
            displays=tuple(data["displays"]),
            orientations=tuple(data["orientations"]),
            default_name=str(data["default_name"]),
            cache_name_length=int(data["cache_name_length"]),
            cached_before_icons=tuple(data["cached_before_icons"]),
            cached_page_icons=tuple(data["cached_page_icons"]),
            cached_after_icons=tuple(data["cached_after_icons"]),
            on_demand_files=tuple(data["on_demand_files"]),
            extension_files=tuple(data["extension_files"]),
        )


@dataclasses.dataclass(frozen=True)
class Delivery:
    """
    What the export delivers: its directory, the extensions' side modules beside the page,
    and the sizes of the files the page loads.
    """

    site: Path
    libraries: tuple[str, ...] = ()
    file_sizes: Mapping[str, int] = dataclasses.field(default_factory=dict)


# ==== Page ====================================================================


def replace_lines(text: str, replacements: Mapping[str, str]) -> str:
    """Replace placeholders in each line as _replace_strings does: in order, every line ended."""
    lines = []
    for line in text.split("\n"):
        for key, value in replacements.items():
            line = line.replace(key, value)
        lines.append(line + "\n")
    return "".join(lines)


def _read(path: Path) -> str:
    # Godot reads and writes these files' bytes: no newline translation either way.
    with path.open(encoding="utf-8", newline="") as source:
        return source.read()


def _write(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as destination:
        destination.write(text)


def godot_json(value: Any) -> str:
    """Return value as Godot's JSON.stringify writes it: sorted keys, no spaces."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _godot_bool(value: object) -> str:
    """Return a bool as Godot's String(Variant) writes it."""
    return "true" if value else "false"


def is_pwa(facts: Facts) -> bool:
    return bool(facts.option("progressive_web_app/enabled"))


def page_config(facts: Facts, delivery: Delivery, web: Exporter) -> dict[str, Any]:
    """Return the Engine configuration _fix_html writes into the page."""
    worker = (
        {"serviceWorker": f"{web.page_name}.service.worker.js"} if is_pwa(facts) else {}
    )
    return worker | {
        "canvasResizePolicy": facts.option("html/canvas_resize_policy"),
        "experimentalVK": facts.option("html/experimental_virtual_keyboard"),
        "focusCanvas": facts.option("html/focus_canvas_on_start"),
        # The extensions' side modules, which load from beside the page.
        "gdextensionLibs": list(delivery.libraries),
        "executable": web.page_name,
        # An export without debug flags passes the engine no arguments.
        "args": [],
        "fileSizes": dict(delivery.file_sizes),
        "ensureCrossOriginIsolationHeaders": facts.option(
            "progressive_web_app/ensure_cross_origin_isolation_headers"
        ),
        "godotPoolSize": facts.option("threads/godot_pool_size"),
        "emscriptenPoolSize": facts.option("threads/emscripten_pool_size"),
    }


def _head_include(facts: Facts, web: Exporter) -> str:
    head = ""
    if facts.option("html/export_icon"):
        head += (
            f'<link id="-gd-engine-icon" rel="icon" type="image/png" href="{web.page_name}.icon.png" />\n'
            f'<link rel="apple-touch-icon" href="{web.page_name}.apple-touch-icon.png"/>\n'
        )
    if is_pwa(facts):
        head += f'<link rel="manifest" href="{web.page_name}.manifest.json">\n'
    return head + str(facts.option("html/head_include") or "")


def _splash_classes(facts: Facts) -> str:
    # A stretch mode other than disabled (0) shows the splash at full size.
    stretch = facts.setting("application/boot_splash/stretch_mode")
    return " ".join(
        [
            "show-image--"
            + _godot_bool(facts.setting("application/boot_splash/show_image")),
            "fullsize--" + _godot_bool(stretch != 0),
            "use-filter--"
            + _godot_bool(facts.setting("application/boot_splash/use_filter")),
        ]
    )


def page(shell: str, facts: Facts, delivery: Delivery, web: Exporter) -> str:
    """
    Return the HTML shell with its placeholders filled, as _fix_html fills them.

    Godot replaces every placeholder in each line, in the order it inserted them into its
    hash map, and ends every line, the last one included, with a newline. That order
    replaces $GODOT_SPLASH_COLOR before $GODOT_SPLASH, which starts it.
    """
    replacements = {
        "$GODOT_URL": web.page_name + ".js",
        "$GODOT_PROJECT_NAME": str(facts.setting("application/config/name") or ""),
        "$GODOT_HEAD_INCLUDE": _head_include(facts, web),
        "$GODOT_CONFIG": godot_json(page_config(facts, delivery, web)),
        "$GODOT_SPLASH_COLOR": "#"
        + color_html(facts.setting("application/boot_splash/bg_color")),
        "$GODOT_SPLASH_CLASSES": _splash_classes(facts),
        "$GODOT_SPLASH": web.page_name + ".png",
        "$GODOT_THREADS_ENABLED": _godot_bool(facts.option("variant/thread_support")),
    }
    return replace_lines(shell, replacements)


# ==== Progressive web app =====================================================


def _project_name(facts: Facts, web: Exporter) -> str:
    return str(facts.setting("application/config/name") or "") or web.default_name


def _cached_files(
    facts: Facts, web: Exporter, libraries: Sequence[str] = ()
) -> tuple[list[str], list[str]]:
    """
    The files the service worker caches on install, and those it caches on demand.

    An application that delivers extensions caches the engine's side module and theirs on
    demand, whichever pack brought them.
    """
    icons = web.cached_page_icons if facts.option("html/export_icon") else ()
    installed = [*web.cached_before_icons, *icons, *web.cached_after_icons]
    on_demand = [*web.on_demand_files, *(web.extension_files if libraries else ())]
    return [web.page_name + suffix for suffix in installed], [
        web.page_name + suffix for suffix in on_demand
    ] + list(libraries)


def _cache_version(site: Path, files: list[str]) -> str:
    """A digest of the cached files, in Godot's place for the export's time."""
    digest = hashlib.sha256()
    for name in files:
        digest.update(name.encode() + b"\0" + (site / name).read_bytes())
    return digest.hexdigest()[:20]


def service_worker(template: str, facts: Facts, delivery: Delivery, web: Exporter) -> str:
    """Return Godot's service worker with its placeholders filled, as _build_pwa does."""
    installed, on_demand = _cached_files(facts, web, delivery.libraries)
    replacements = {
        "___GODOT_VERSION___": _cache_version(delivery.site, installed + on_demand),
        "___GODOT_NAME___": _project_name(facts, web)[: web.cache_name_length],
        "___GODOT_OFFLINE_PAGE___": f"{web.page_name}.offline.html",
        "___GODOT_ENSURE_CROSSORIGIN_ISOLATION_HEADERS___": _godot_bool(
            facts.option("progressive_web_app/ensure_cross_origin_isolation_headers")
        ),
        "___GODOT_CACHE___": godot_json(installed),
        "___GODOT_OPT_CACHE___": godot_json(on_demand),
    }
    return replace_lines(template, replacements)


def manifest(facts: Facts, web: Exporter) -> str:
    """Return the web manifest _build_pwa writes."""
    display = min(
        max(int(facts.option("progressive_web_app/display")), 0), len(web.displays) - 1
    )
    orientation = min(
        max(int(facts.option("progressive_web_app/orientation")), 0),
        len(web.orientations) - 1,
    )
    return godot_json(
        {
            "name": _project_name(facts, web),
            "start_url": f"./{web.page_name}.html",
            "display": web.displays[display],
            "orientation": web.orientations[orientation],
            "background_color": "#"
            + color_html(facts.option("progressive_web_app/background_color")),
            "icons": [
                {
                    "sizes": f"{size}x{size}",
                    "type": "image/png",
                    "src": f"{web.page_name}.{size}x{size}.png",
                }
                for size in web.pwa_icon_sizes
            ],
        }
    )


def _lines(*lines: str) -> str:
    return "".join(line + "\n" for line in lines)


# Godot's page installs the service worker when the page is not cross-origin isolated and
# reloads as soon as the worker is registered, before it controls the next load: that load
# is not isolated either, finds the worker registered and gives up ("Service worker already
# exists."), so a first visit never starts. These replacements make the reload wait until
# the worker is active, let a load the worker does not control yet wait for it too, and stop
# after two reloads in a tab that never becomes isolated. A page that is isolated, by the
# host's headers or by the worker, loads as before.
_ISOLATION_RELOAD = (
    (
        _lines(
            "\t\t\t\t\tif (registration != null) {",
            "\t\t\t\t\t\treturn Promise.reject(new Error('Service worker already exists.'));",
            "\t\t\t\t\t}",
            "\t\t\t\t\treturn registration;",
            "\t\t\t\t}).then(() => engine.installServiceWorker()),",
        ),
        _lines(
            "\t\t\t\t\tif (registration != null && navigator.serviceWorker.controller) {",
            "\t\t\t\t\t\treturn Promise.reject(new Error('Service worker already exists.'));",
            "\t\t\t\t\t}",
            "\t\t\t\t\treturn registration || engine.installServiceWorker();",
            "\t\t\t\t}).then(() => navigator.serviceWorker.ready),",
        ),
    ),
    (
        _lines(
            "\t\t\t\t// Reload if there was no error.",
            "\t\t\t\twindow.location.reload();",
        ),
        _lines(
            "\t\t\t\t// Reload if there was no error, twice at most in a tab.",
            "\t\t\t\tconst reloads = Number(sessionStorage.getItem('godot-isolation-reloads') || 0);",
            "\t\t\t\tif (reloads >= 2) {",
            "\t\t\t\t\treturn Promise.reject(new Error('The service worker did not make the page cross-origin isolated.'));",
            "\t\t\t\t}",
            "\t\t\t\tsessionStorage.setItem('godot-isolation-reloads', String(reloads + 1));",
            "\t\t\t\twindow.location.reload();",
        ),
    ),
)


def isolation_reload(page: str) -> str:
    """
    Return Godot's page with the reload that isolates it waiting for the service worker.

    The one deliberate difference from Godot's page; a page without Godot's code, such as a
    custom shell of other code, stays as it is.
    """
    if not all(original in page for original, _ in _ISOLATION_RELOAD):
        return page
    for original, replacement in _ISOLATION_RELOAD:
        page = page.replace(original, replacement, 1)
    return page


def check_analysis_defaults(facts: Facts, defaults: Mapping[str, Any]) -> None:
    """
    Fail where Godot's default of an option differs from the one analysis read.

    Analysis decides the application's cross-origin isolation from these defaults, which
    rules_godot's engine profile keeps per Godot minor.
    """
    for option, profile in defaults.items():
        godot = facts.option_defaults.get(option)
        if godot != profile:
            raise SystemExit(
                f"{option}: rules_godot's engine profile has the default {godot_json(profile)}, "
                f"Godot's exporter {godot_json(godot)}; update web_analysis_defaults in "
                "godot/private/engine/profiles.bzl"
            )


def check_pwa_icons(facts: Facts, web: Exporter) -> None:
    """Fail, as Godot's export does, where an icon option names a file Godot cannot load."""
    for size in web.pwa_icon_sizes:
        path = facts.unreadable.get(f"pwa_{size}.png")
        if path:
            raise SystemExit(
                f'progressive_web_app/icon_{size}x{size}: Could not read file: "{path}".'
            )


def write_pwa(
    args: argparse.Namespace, facts: Facts, delivery: Delivery, web: Exporter
) -> None:
    """Write the progressive web app's files beside the page."""
    site = delivery.site
    check_pwa_icons(facts, web)
    for size in web.pwa_icon_sizes:
        shutil.copyfile(
            args.images / f"pwa_{size}.png", site / f"{web.page_name}.{size}x{size}.png"
        )
    if args.offline_page:
        shutil.copyfile(args.offline_page, site / f"{web.page_name}.offline.html")
    template = _read(args.runtime / "godot.service.worker.js")
    _write(
        site / f"{web.page_name}.service.worker.js",
        service_worker(template, facts, delivery, web),
    )
    (site / f"{web.page_name}.manifest.json").write_bytes(
        manifest(facts, web).encode("utf-8")
    )


def _hosting_note(facts: Facts) -> None:
    if not facts.option("variant/thread_support"):
        return
    supplied = is_pwa(facts) and facts.option(
        "progressive_web_app/ensure_cross_origin_isolation_headers"
    )
    print(
        "note: the application runs threads, so its host must make it cross-origin isolated: "
        + (
            "its service worker supplies the headers where the host sets none"
            if supplied
            else "serve it with Cross-Origin-Opener-Policy: same-origin and "
            "Cross-Origin-Embedder-Policy: require-corp, or enable "
            "progressive_web_app/ensure_cross_origin_isolation_headers"
        ),
        file=sys.stderr,
    )


# ==== Files ===================================================================


def copy_template(runtime: Path, site: Path, pwa: bool, web: Exporter) -> None:
    """Copy the template's files, renamed after the page, as _extract_template does."""
    skipped = () if pwa else web.pwa_template_files
    for source in sorted(runtime.glob("godot.*")):
        if source.name not in skipped:
            shutil.copyfile(source, site / source.name.replace("godot", web.page_name, 1))


def copy_images(images: Path, site: Path, facts: Facts, web: Exporter) -> None:
    """Copy the boot splash and, where the page shows them, its icons."""
    shutil.copyfile(images / "splash.png", site / f"{web.page_name}.png")
    if facts.option("html/export_icon"):
        shutil.copyfile(images / "icon.png", site / f"{web.page_name}.icon.png")
        shutil.copyfile(
            images / "apple-touch-icon.png",
            site / f"{web.page_name}.apple-touch-icon.png",
        )


def _renderer_note(facts: Facts) -> None:
    method = facts.setting("rendering/renderer/rendering_method")
    if method not in (None, "gl_compatibility"):
        print(
            f"note: the project selects the {method} renderer; the web runs the "
            "Compatibility renderer (rendering/renderer/rendering_method.web)",
            file=sys.stderr,
        )


def _deliver(args: argparse.Namespace, site: Path, web: Exporter) -> Delivery:
    """Copy the extensions' libraries, as Godot's export does beside the page, and the PCK."""
    for library in args.extension:
        shutil.copyfile(library, site / library.name)
    shutil.copyfile(args.pack, site / f"{web.page_name}.pck")
    loaded = [f"{web.page_name}.pck", f"{web.page_name}.wasm"]
    return Delivery(
        site=site,
        libraries=tuple(library.name for library in args.extension),
        file_sizes={name: (site / name).stat().st_size for name in loaded},
    )


def export(args: argparse.Namespace) -> None:
    web = Exporter.load(json.loads(args.profile.read_text(encoding="utf-8")))
    facts = Facts(json.loads(args.facts.read_text(encoding="utf-8")))
    check_analysis_defaults(facts, json.loads(args.analysis_defaults))
    site: Path = args.output
    site.mkdir(parents=True, exist_ok=True)
    copy_template(args.runtime, site, is_pwa(facts), web)
    delivery = _deliver(args, site, web)
    shell = _read(args.shell or args.runtime / "godot.html")
    filled = page(shell, facts, delivery, web)
    if is_pwa(facts) and facts.option(
        "progressive_web_app/ensure_cross_origin_isolation_headers"
    ):
        filled = isolation_reload(filled)
    _write(site / f"{web.page_name}.html", filled)
    copy_images(args.images, site, facts, web)
    if is_pwa(facts):
        write_pwa(args, facts, delivery, web)
    _renderer_note(facts)
    _hosting_note(facts)
    write_zip(
        args.archive,
        {path.name: path for path in sorted(site.iterdir())},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime", type=Path, required=True, help="the template's directory"
    )
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--facts", type=Path, required=True)
    parser.add_argument(
        "--profile",
        type=Path,
        required=True,
        help="the engine profile's web_export, as JSON",
    )
    parser.add_argument(
        "--analysis-defaults",
        required=True,
        help="JSON of the option defaults analysis read from the engine profile",
    )
    parser.add_argument(
        "--images", type=Path, required=True, help="the images Godot rendered"
    )
    parser.add_argument("--shell", type=Path, help="the pack's own HTML shell")
    parser.add_argument("--offline-page", type=Path, help="the pack's own offline page")
    parser.add_argument(
        "--extension",
        type=Path,
        action="append",
        default=[],
        help="an extension's side module",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    export(parser.parse_args())


if __name__ == "__main__":
    main()
