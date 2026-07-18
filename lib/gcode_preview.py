"""Build 3D preview data from pen-plotter G-code."""

from __future__ import annotations

from lib.gcode_transform import MOVE_RE, WORD_RE


def build_toolpath_preview(
    gcode_text: str,
    *,
    bed_width_mm: float,
    bed_depth_mm: float,
    work_z_mm: float,
    travel_z_mm: float,
) -> dict:
    """Return JSON-serializable line segments for Three.js (nozzle coordinates)."""
    draw_segments: list[list[float]] = []
    travel_segments: list[list[float]] = []

    current_x: float | None = None
    current_y: float | None = None
    current_z = travel_z_mm
    pen_down = False
    active_draw: list[float] = []
    active_travel: list[float] = []

    def flush_draw() -> None:
        nonlocal active_draw
        if len(active_draw) >= 6:
            draw_segments.append(active_draw)
        active_draw = []

    def flush_travel() -> None:
        nonlocal active_travel
        if len(active_travel) >= 6:
            travel_segments.append(active_travel)
        active_travel = []

    for raw_line in gcode_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue

        upper = line.upper()
        if upper.startswith("G1 Z") or upper.startswith("G0 Z"):
            z_match = WORD_RE.search(line[2:])
            if z_match and z_match.group(1).upper() == "Z":
                new_z = float(z_match.group(2))
                was_down = pen_down
                pen_down = abs(new_z - work_z_mm) < abs(new_z - travel_z_mm)
                current_z = new_z
                if was_down != pen_down:
                    flush_draw()
                    flush_travel()
            continue

        match = MOVE_RE.match(line)
        if not match:
            continue

        line_x = current_x
        line_y = current_y
        for axis, value_text in WORD_RE.findall(match.group(2)):
            value = float(value_text)
            if axis.upper() == "X":
                line_x = value
            elif axis.upper() == "Y":
                line_y = value
            elif axis.upper() == "Z":
                current_z = value
                pen_down = abs(value - work_z_mm) < abs(value - travel_z_mm)

        if line_x is None or line_y is None:
            continue

        target = active_draw if pen_down else active_travel
        if not target:
            if pen_down:
                flush_travel()
            else:
                flush_draw()
            target = active_draw if pen_down else active_travel

        # Hatch / z-hop jobs often draw one XY segment per pen-down cycle.
        # Seed the segment with the current nozzle position as the line start.
        if (
            pen_down
            and target is active_draw
            and len(target) < 3
            and current_x is not None
            and current_y is not None
            and (abs(current_x - line_x) > 1e-6 or abs(current_y - line_y) > 1e-6)
        ):
            target.extend([current_x, current_y, current_z])

        if target and len(target) >= 3:
            last_x, last_y, last_z = target[-3], target[-2], target[-1]
            if abs(last_x - line_x) > 1e-6 or abs(last_y - line_y) > 1e-6:
                target.extend([line_x, line_y, current_z])
        else:
            target.extend([line_x, line_y, current_z])

        current_x, current_y = line_x, line_y

    flush_draw()
    flush_travel()

    return {
        "bed": {"width": bed_width_mm, "depth": bed_depth_mm},
        "work_z": work_z_mm,
        "travel_z": travel_z_mm,
        "draw": draw_segments,
        "travel": travel_segments,
    }
