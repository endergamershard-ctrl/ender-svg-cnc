"""Load user settings and build svg2gcode machine configuration."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from lib.paths import migrate_legacy_user_settings, resource_path, user_settings_path
from lib.profiles import normalize_settings

DEFAULT_SETTINGS_PATH = resource_path("settings", "ender3-v3-se-pen.default.json")


def active_settings_path() -> Path:
    """Prefer user config, migrating a legacy repo-local file once if needed."""
    migrate_legacy_user_settings()
    user_path = user_settings_path()
    if user_path.is_file():
        return user_path
    return DEFAULT_SETTINGS_PATH


def deep_merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge overrides into base."""
    merged = copy.deepcopy(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_settings(path: Path | None = None) -> dict[str, Any]:
    settings_path = path or DEFAULT_SETTINGS_PATH
    with settings_path.open(encoding="utf-8") as handle:
        settings = json.load(handle)
    return normalize_settings(settings)


def apply_cli_overrides(
    settings: dict[str, Any],
    *,
    z_hop: float | None = None,
    work_z: float | None = None,
    travel_z: float | None = None,
    pen_offset: tuple[float, float] | None = None,
    draw_feedrate: float | None = None,
) -> dict[str, Any]:
    updated = copy.deepcopy(settings)
    pen = updated.setdefault("pen", {})
    motion = updated.setdefault("motion", {})

    if z_hop is not None:
        pen["z_hop_mm"] = z_hop
    if work_z is not None:
        pen["work_z_mm"] = work_z
    if travel_z is not None:
        pen["travel_z_mm"] = travel_z
    if pen_offset is not None:
        pen["offset_x_mm"], pen["offset_y_mm"] = pen_offset
    if draw_feedrate is not None:
        motion["draw_feedrate_mm_min"] = draw_feedrate

    return updated


def _lift_z(settings: dict[str, Any]) -> float:
    pen = settings["pen"]
    work_z = float(pen["work_z_mm"])
    z_hop = float(pen["z_hop_mm"])
    travel_z = float(pen["travel_z_mm"])
    return max(work_z + z_hop, travel_z)


def heater_off_lines() -> list[str]:
    """Marlin commands to keep hotend and bed off (pen plotter mode)."""
    return [
        "; Pen plotter — hotend and bed stay off",
        "M104 S0",
        "M140 S0",
        "M107",
    ]


def build_begin_sequence(settings: dict[str, Any]) -> str:
    pen = settings["pen"]
    motion = settings["motion"]
    travel_z = float(pen["travel_z_mm"])
    z_feed = int(motion["z_feedrate_mm_min"])

    lines = [
        "G28",
        "G90",
        *heater_off_lines(),
        f"G1 Z{travel_z:.3f} F{z_feed}",
    ]
    return "\n".join(lines)


def build_end_sequence(settings: dict[str, Any]) -> str:
    pen = settings["pen"]
    motion = settings["motion"]
    gcode = settings.get("gcode", {})
    lift_z = _lift_z(settings) + 5.0
    z_feed = int(motion["z_feedrate_mm_min"])

    lines = [f"G1 Z{lift_z:.3f} F{z_feed}"]
    if gcode.get("present_at_end", True):
        machine = settings.get("machine", {})
        park_y = float(machine.get("park_y_mm", machine.get("bed_depth_mm", 220)))
        lines.append(f"G1 X0 Y{park_y:.3f} F3000")
    lines.extend(heater_off_lines())
    lines.append("M84")
    return "\n".join(lines)


def build_tool_on_sequence(settings: dict[str, Any]) -> str:
    pen = settings["pen"]
    motion = settings["motion"]
    work_z = float(pen["work_z_mm"])
    z_feed = int(motion["z_feedrate_mm_min"])
    return f"G1 Z{work_z:.3f} F{z_feed}"


def build_tool_off_sequence(settings: dict[str, Any]) -> str:
    motion = settings["motion"]
    lift_z = _lift_z(settings)
    z_feed = int(motion["z_feedrate_mm_min"])
    return f"G1 Z{lift_z:.3f} F{z_feed}"


def build_svg2gcode_settings(settings: dict[str, Any]) -> dict[str, Any]:
    svg = settings["svg"]
    gcode = settings.get("gcode", {})
    motion = settings["motion"]
    machine_cfg = settings.get("machine", {})

    conversion: dict[str, Any] = {
        "tolerance": float(svg["tolerance_mm"]),
        "feedrate": float(motion["draw_feedrate_mm_min"]),
        "dpi": float(svg["dpi"]),
        "origin": [0.0, 0.0],
    }

    dimensions = svg.get("dimensions_mm")
    if dimensions:
        width, depth = dimensions
        conversion["dimensions"] = [float(width), float(depth)]

    return {
        "conversion": conversion,
        "machine": {
            "supported_functionality": {
                "circular_interpolation": bool(gcode.get("circular_interpolation", False)),
            },
            "tool_on_sequence": build_tool_on_sequence(settings),
            "tool_off_sequence": build_tool_off_sequence(settings),
            "begin_sequence": None,
            "end_sequence": None,
        },
        "postprocess": {
            "checksums": False,
            "line_numbers": False,
        },
        "_meta": {
            "bed_width_mm": float(machine_cfg.get("bed_width_mm", 220)),
            "bed_depth_mm": float(machine_cfg.get("bed_depth_mm", 220)),
            "margin_mm": float(machine_cfg.get("margin_mm", 5)),
            "pen_offset_x_mm": float(settings["pen"]["offset_x_mm"]),
            "pen_offset_y_mm": float(settings["pen"]["offset_y_mm"]),
        },
    }


def write_svg2gcode_settings(settings: dict[str, Any], path: Path) -> dict[str, Any]:
    payload = build_svg2gcode_settings(settings)
    export_payload = {
        "conversion": payload["conversion"],
        "machine": payload["machine"],
        "postprocess": payload["postprocess"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(export_payload, handle, indent=2)
    return payload
