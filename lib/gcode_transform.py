"""Parse and transform G-code XY coordinates."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

MOVE_RE = re.compile(r"^(G0|G1)\b(.*)$", re.IGNORECASE)
WORD_RE = re.compile(r"([A-Za-z])(-?(?:\d+(?:\.\d*)?|\.\d+))")


@dataclass
class Bounds:
    min_x: float
    max_x: float
    min_y: float
    max_y: float

    @property
    def width(self) -> float:
        return max(self.max_x - self.min_x, 1e-6)

    @property
    def height(self) -> float:
        return max(self.max_y - self.min_y, 1e-6)

    @property
    def center_x(self) -> float:
        return (self.min_x + self.max_x) / 2.0

    @property
    def center_y(self) -> float:
        return (self.min_y + self.max_y) / 2.0


def _format_number(value: float) -> str:
    rounded = round(value, 3)
    text = f"{rounded:.3f}".rstrip("0").rstrip(".")
    return text if text else "0"


def compute_xy_bounds(gcode_text: str) -> Bounds | None:
    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")
    current_x: float | None = None
    current_y: float | None = None
    found = False

    for raw_line in gcode_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        match = MOVE_RE.match(line)
        if not match:
            continue
        for axis, value_text in WORD_RE.findall(match.group(2)):
            value = float(value_text)
            if axis.upper() == "X":
                current_x = value
            elif axis.upper() == "Y":
                current_y = value
        if current_x is not None and current_y is not None:
            found = True
            min_x = min(min_x, current_x)
            max_x = max(max_x, current_x)
            min_y = min(min_y, current_y)
            max_y = max(max_y, current_y)

    if not found:
        return None
    return Bounds(min_x=min_x, max_x=max_x, min_y=min_y, max_y=max_y)


def _pen_target_range(
    *,
    bed_width_mm: float,
    bed_depth_mm: float,
    margin_mm: float,
    offset_x_mm: float,
    offset_y_mm: float,
) -> tuple[float, float, float, float]:
    """Pen-tip coordinate range so nozzle stays inside bed margins."""
    return (
        margin_mm + offset_x_mm,
        bed_width_mm - margin_mm + offset_x_mm,
        margin_mm + offset_y_mm,
        bed_depth_mm - margin_mm + offset_y_mm,
    )


def compute_auto_scale(
    gcode_text: str,
    *,
    bed_width_mm: float,
    bed_depth_mm: float,
    margin_mm: float,
    offset_x_mm: float = 0.0,
    offset_y_mm: float = 0.0,
) -> float:
    """Uniform scale to fit pen path on bed (accounting for pen offset)."""
    bounds = compute_xy_bounds(gcode_text)
    if bounds is None:
        return 1.0

    min_x, max_x, min_y, max_y = _pen_target_range(
        bed_width_mm=bed_width_mm,
        bed_depth_mm=bed_depth_mm,
        margin_mm=margin_mm,
        offset_x_mm=offset_x_mm,
        offset_y_mm=offset_y_mm,
    )
    target_w = max(max_x - min_x, 1e-6)
    target_h = max(max_y - min_y, 1e-6)
    return min(target_w / bounds.width, target_h / bounds.height, 1.0)


def _map_xy(
    x: float,
    y: float,
    *,
    pivot_x: float,
    pivot_y: float,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    angle_deg: float = 0.0,
    mirror_x: bool = False,
    mirror_y: bool = False,
    translate_x: float = 0.0,
    translate_y: float = 0.0,
) -> tuple[float, float]:
    dx = x - pivot_x
    dy = y - pivot_y

    if mirror_x:
        dx = -dx
    if mirror_y:
        dy = -dy

    dx *= scale_x
    dy *= scale_y

    if abs(angle_deg) > 1e-9:
        rad = math.radians(angle_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        rx = dx * cos_a - dy * sin_a
        ry = dx * sin_a + dy * cos_a
        dx, dy = rx, ry

    return pivot_x + dx + translate_x, pivot_y + dy + translate_y


def transform_xy_gcode(
    gcode_text: str,
    *,
    pivot_x: float,
    pivot_y: float,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    angle_deg: float = 0.0,
    mirror_x: bool = False,
    mirror_y: bool = False,
    translate_x: float = 0.0,
    translate_y: float = 0.0,
) -> str:
    """Apply layout transform to G0/G1 XY moves."""
    unchanged = (
        abs(scale_x - 1.0) < 1e-9
        and abs(scale_y - 1.0) < 1e-9
        and abs(angle_deg) < 1e-9
        and not mirror_x
        and not mirror_y
        and abs(translate_x) < 1e-9
        and abs(translate_y) < 1e-9
    )
    if unchanged:
        return gcode_text

    current_x: float | None = None
    current_y: float | None = None
    out_lines: list[str] = []

    for raw_line in gcode_text.splitlines():
        line = raw_line.strip()
        if not line:
            out_lines.append(raw_line)
            continue
        if line.startswith(";"):
            out_lines.append(raw_line)
            continue

        match = MOVE_RE.match(line)
        if not match:
            out_lines.append(raw_line)
            continue

        command = match.group(1).upper()
        words = WORD_RE.findall(match.group(2))
        other_words: list[str] = []
        line_x = current_x
        line_y = current_y
        has_xy = False

        for axis, value_text in words:
            axis = axis.upper()
            value = float(value_text)
            if axis == "X":
                line_x = value
                has_xy = True
            elif axis == "Y":
                line_y = value
                has_xy = True
            else:
                other_words.append(f"{axis}{value_text}")

        if has_xy and line_x is not None and line_y is not None:
            nx, ny = _map_xy(
                line_x,
                line_y,
                pivot_x=pivot_x,
                pivot_y=pivot_y,
                scale_x=scale_x,
                scale_y=scale_y,
                angle_deg=angle_deg,
                mirror_x=mirror_x,
                mirror_y=mirror_y,
                translate_x=translate_x,
                translate_y=translate_y,
            )
            current_x, current_y = nx, ny
            rebuilt = [f"X{_format_number(nx)}", f"Y{_format_number(ny)}", *other_words]
            out_lines.append(command + " " + " ".join(rebuilt))
        else:
            out_lines.append(raw_line)

    return "\n".join(out_lines) + ("\n" if gcode_text.endswith("\n") else "")


def auto_scale_and_center_gcode(
    gcode_text: str,
    *,
    bed_width_mm: float,
    bed_depth_mm: float,
    margin_mm: float,
    offset_x_mm: float = 0.0,
    offset_y_mm: float = 0.0,
) -> tuple[str, float]:
    """Uniform scale + center drawing to fit the printable bed (pen coordinates)."""
    bounds = compute_xy_bounds(gcode_text)
    if bounds is None:
        return gcode_text, 1.0

    scale = compute_auto_scale(
        gcode_text,
        bed_width_mm=bed_width_mm,
        bed_depth_mm=bed_depth_mm,
        margin_mm=margin_mm,
        offset_x_mm=offset_x_mm,
        offset_y_mm=offset_y_mm,
    )

    min_x, max_x, min_y, max_y = _pen_target_range(
        bed_width_mm=bed_width_mm,
        bed_depth_mm=bed_depth_mm,
        margin_mm=margin_mm,
        offset_x_mm=offset_x_mm,
        offset_y_mm=offset_y_mm,
    )
    target_center_x = (min_x + max_x) / 2.0
    target_center_y = (min_y + max_y) / 2.0

    scaled = transform_xy_gcode(
        gcode_text,
        pivot_x=bounds.center_x,
        pivot_y=bounds.center_y,
        scale_x=scale,
        scale_y=scale,
    )

    scaled_bounds = compute_xy_bounds(scaled)
    if scaled_bounds is None:
        return scaled, scale

    translate_x = target_center_x - scaled_bounds.center_x
    translate_y = target_center_y - scaled_bounds.center_y
    centered = transform_xy_gcode(
        scaled,
        pivot_x=0.0,
        pivot_y=0.0,
        translate_x=translate_x,
        translate_y=translate_y,
    )
    return centered, scale
