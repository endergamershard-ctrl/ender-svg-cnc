"""Parse G-code into toolpath segments and compute bounds."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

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
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        return self.max_y - self.min_y

    @property
    def center_x(self) -> float:
        return (self.min_x + self.max_x) / 2.0

    @property
    def center_y(self) -> float:
        return (self.min_y + self.max_y) / 2.0


@dataclass
class PathSegment:
    x1: float
    y1: float
    z1: float
    x2: float
    y2: float
    z2: float
    draw: bool


@dataclass
class Toolpath:
    segments: list[PathSegment] = field(default_factory=list)
    bounds: Bounds | None = None


def _parse_words(remainder: str) -> dict[str, float]:
    return {axis.upper(): float(value) for axis, value in WORD_RE.findall(remainder)}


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
        words = _parse_words(match.group(2))
        if "X" in words:
            current_x = words["X"]
        if "Y" in words:
            current_y = words["Y"]
        if current_x is not None and current_y is not None:
            found = True
            min_x = min(min_x, current_x)
            max_x = max(max_x, current_x)
            min_y = min(min_y, current_y)
            max_y = max(max_y, current_y)

    if not found:
        return None
    return Bounds(min_x=min_x, max_x=max_x, min_y=min_y, max_y=max_y)


def extract_toolpath(gcode_text: str, *, draw_z_threshold: float = 1.0) -> Toolpath:
    """Build segments for 3D preview. draw_z_threshold separates draw vs travel Z."""
    segments: list[PathSegment] = []
    current_x = current_y = current_z = 0.0
    pen_down = False

    for raw_line in gcode_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue

        if line.upper().startswith("G0") or line.upper().startswith("G1"):
            match = MOVE_RE.match(line)
            if not match:
                continue
            words = _parse_words(match.group(2))
            next_x = words.get("X", current_x)
            next_y = words.get("Y", current_y)
            next_z = words.get("Z", current_z)

            moved_xy = next_x != current_x or next_y != current_y
            if "Z" in words:
                pen_down = next_z <= draw_z_threshold

            if moved_xy:
                segments.append(
                    PathSegment(
                        x1=current_x,
                        y1=current_y,
                        z1=current_z,
                        x2=next_x,
                        y2=next_y,
                        z2=next_z,
                        draw=pen_down,
                    )
                )

            current_x, current_y, current_z = next_x, next_y, next_z

    bounds = compute_xy_bounds(gcode_text)
    return Toolpath(segments=segments, bounds=bounds)


def toolpath_to_json(toolpath: Toolpath) -> dict:
    return {
        "bounds": (
            {
                "min_x": toolpath.bounds.min_x,
                "max_x": toolpath.bounds.max_x,
                "min_y": toolpath.bounds.min_y,
                "max_y": toolpath.bounds.max_y,
            }
            if toolpath.bounds
            else None
        ),
        "segments": [
            {
                "x1": s.x1,
                "y1": s.y1,
                "z1": s.z1,
                "x2": s.x2,
                "y2": s.y2,
                "z2": s.z2,
                "draw": s.draw,
            }
            for s in toolpath.segments
        ],
    }
