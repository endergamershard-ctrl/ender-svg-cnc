"""Estimate plot time from G-code."""

from __future__ import annotations

import re

from lib.gcode_transform import MOVE_RE, WORD_RE

Z_MOVE_RE = re.compile(r"^G[01]\s+.*\bZ", re.IGNORECASE)


def _move_distance(
    x0: float | None,
    y0: float | None,
    z0: float,
    x1: float | None,
    y1: float | None,
    z1: float,
) -> tuple[float, float, float]:
    dx = abs((x1 or x0 or 0) - (x0 or 0)) if x1 is not None or x0 is not None else 0.0
    dy = abs((y1 or y0 or 0) - (y0 or 0)) if y1 is not None or y0 is not None else 0.0
    dz = abs(z1 - z0)
    xy = (dx**2 + dy**2) ** 0.5
    return xy, dz, xy + dz


def estimate_gcode_time(
    gcode_text: str,
    *,
    draw_feedrate_mm_min: float = 3000.0,
    travel_feedrate_mm_min: float = 6000.0,
    z_feedrate_mm_min: float = 3000.0,
    work_z_mm: float = 0.1,
    travel_z_mm: float = 5.0,
) -> dict:
    """Return draw/travel distances and estimated seconds."""
    draw_feed = max(draw_feedrate_mm_min, 1.0)
    travel_feed = max(travel_feedrate_mm_min, 1.0)
    z_feed = max(z_feedrate_mm_min, 1.0)

    draw_xy_mm = 0.0
    travel_xy_mm = 0.0
    z_mm = 0.0
    draw_sec = 0.0
    travel_sec = 0.0
    z_sec = 0.0

    current_x: float | None = None
    current_y: float | None = None
    current_z = travel_z_mm
    pen_down = False

    for raw_line in gcode_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue

        feed = travel_feed
        f_match = re.search(r"\bF([\d.]+)", line, re.IGNORECASE)
        if f_match:
            feed = max(float(f_match.group(1)), 1.0)

        if Z_MOVE_RE.match(line):
            z_val = current_z
            for axis, value_text in WORD_RE.findall(line):
                if axis.upper() == "Z":
                    z_val = float(value_text)
            xy, dz, _ = _move_distance(
                current_x, current_y, current_z, current_x, current_y, z_val
            )
            z_mm += dz
            z_sec += (dz / z_feed) * 60.0
            pen_down = abs(z_val - work_z_mm) < abs(z_val - travel_z_mm)
            current_z = z_val
            continue

        match = MOVE_RE.match(line)
        if not match:
            continue

        line_x = current_x
        line_y = current_y
        line_z = current_z
        for axis, value_text in WORD_RE.findall(match.group(2)):
            axis = axis.upper()
            value = float(value_text)
            if axis == "X":
                line_x = value
            elif axis == "Y":
                line_y = value
            elif axis == "Z":
                line_z = value
                pen_down = abs(value - work_z_mm) < abs(value - travel_z_mm)

        if line_x is None or line_y is None:
            continue

        xy, dz, _ = _move_distance(
            current_x, current_y, current_z, line_x, line_y, line_z
        )
        move_feed = feed if pen_down else travel_feed
        if pen_down:
            draw_xy_mm += xy
            draw_sec += (xy / move_feed) * 60.0
        else:
            travel_xy_mm += xy
            travel_sec += (xy / move_feed) * 60.0
        if dz > 1e-6:
            z_mm += dz
            z_sec += (dz / z_feed) * 60.0

        current_x, current_y, current_z = line_x, line_y, line_z

    total_sec = draw_sec + travel_sec + z_sec
    return {
        "seconds": total_sec,
        "draw_mm": draw_xy_mm,
        "travel_mm": travel_xy_mm,
        "z_mm": z_mm,
        "draw_seconds": draw_sec,
        "travel_seconds": travel_sec,
        "z_seconds": z_sec,
    }
