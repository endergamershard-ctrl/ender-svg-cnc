"""Resolve application, resource, and user-config paths across platforms."""

from __future__ import annotations

import os
import sys
from pathlib import Path


APP_NAME = "ender-svg-cnc"
VERSION = "0.1.0"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False)) and hasattr(sys, "_MEIPASS")


def app_root() -> Path:
    """Directory that contains bin/, settings/, web/, examples/."""
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def executable_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return app_root()


def resource_path(*parts: str) -> Path:
    return app_root().joinpath(*parts)


def user_config_dir() -> Path:
    override = os.environ.get("ENDER_SVG_CNC_CONFIG")
    if override:
        path = Path(override).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path

    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        path = base / APP_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
        path = base / APP_NAME

    path.mkdir(parents=True, exist_ok=True)
    return path


def user_settings_path() -> Path:
    return user_config_dir() / "user-pen.json"


def migrate_legacy_user_settings(legacy_path: Path | None = None) -> Path | None:
    """Copy a repo-local user-pen.json into the user config dir once."""
    destination = user_settings_path()
    if destination.is_file():
        return destination

    candidate = legacy_path or (app_root() / "settings" / "user-pen.json")
    if not candidate.is_file():
        return None

    destination.write_text(candidate.read_text(encoding="utf-8"), encoding="utf-8")
    return destination


def bundled_svg2gcode_candidates() -> list[Path]:
    names = ("svg2gcode.exe", "svg2gcode") if sys.platform == "win32" else ("svg2gcode", "svg2gcode.exe")
    roots = [app_root() / "bin", executable_dir() / "bin", executable_dir()]
    candidates: list[Path] = []
    for root in roots:
        for name in names:
            candidates.append(root / name)
    return candidates


def resolve_svg2gcode_bin() -> Path:
    override = os.environ.get("SVG2GCODE_BIN")
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(f"SVG2GCODE_BIN is set but not found: {path}")

    for candidate in bundled_svg2gcode_candidates():
        if candidate.is_file():
            return candidate

    expected = "bin/svg2gcode.exe" if sys.platform == "win32" else "bin/svg2gcode"
    raise FileNotFoundError(
        f"svg2gcode binary not found at {app_root() / expected}. "
        "Run the installer for your platform or set SVG2GCODE_BIN."
    )
