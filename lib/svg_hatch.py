"""Convert filled SVG shapes into hatch line paths for pen plotting."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Iterable

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

PATH_CMD_RE = re.compile(r"([MmLlHhVvCcQqSsTtAaZz])([^MmLlHhVvCcQqSsTtAaZz]*)")
FLOAT_RE = re.compile(r"-?(?:\d+(?:\.\d*)?|\.\d+)")
TRANSFORM_CMD_RE = re.compile(
    r"(matrix|translate|scale|rotate|skewX|skewY)\s*"
    r"\(\s*(-?(?:\d+(?:\.\d*)?|\.\d+)(?:\s*,\s*-?(?:\d+(?:\.\d*)?|\.\d+))*)\s*\)"
)
STYLE_FILL_RE = re.compile(r"fill\s*:\s*([^;]+)", re.IGNORECASE)
STYLE_STROKE_RE = re.compile(r"stroke\s*:\s*([^;]+)", re.IGNORECASE)
STYLE_FILL_OPACITY_RE = re.compile(r"fill-opacity\s*:\s*([^;]+)", re.IGNORECASE)
SHAPE_TAGS = {"path", "rect", "circle", "ellipse", "polygon", "polyline"}


@dataclass
class _StyleContext:
    fill: str | None = None
    stroke: str | None = None


class _Affine:
    """SVG 2D affine transform stored as [a, b, c, d, e, f]."""

    __slots__ = ("a", "b", "c", "d", "e", "f")

    def __init__(
        self,
        a: float = 1.0,
        b: float = 0.0,
        c: float = 0.0,
        d: float = 1.0,
        e: float = 0.0,
        f: float = 0.0,
    ) -> None:
        self.a = a
        self.b = b
        self.c = c
        self.d = d
        self.e = e
        self.f = f

    @classmethod
    def identity(cls) -> _Affine:
        return cls()

    def multiply(self, other: _Affine) -> _Affine:
        return _Affine(
            a=self.a * other.a + self.c * other.b,
            b=self.b * other.a + self.d * other.b,
            c=self.a * other.c + self.c * other.d,
            d=self.b * other.c + self.d * other.d,
            e=self.a * other.e + self.c * other.f + self.e,
            f=self.b * other.e + self.d * other.f + self.f,
        )

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return (
            self.a * x + self.c * y + self.e,
            self.b * x + self.d * y + self.f,
        )


def _parse_length(value: str | None, default: float = 0.0) -> float:
    if not value:
        return default
    match = FLOAT_RE.search(value)
    return float(match.group(0)) if match else default


def _parse_transform_list(value: str | None) -> _Affine:
    if not value:
        return _Affine.identity()

    matrix = _Affine.identity()
    for cmd, args_text in TRANSFORM_CMD_RE.findall(value):
        nums = [float(n) for n in FLOAT_RE.findall(args_text)]
        if cmd == "matrix" and len(nums) == 6:
            step = _Affine(*nums)
        elif cmd == "translate":
            tx = nums[0] if nums else 0.0
            ty = nums[1] if len(nums) > 1 else 0.0
            step = _Affine(1, 0, 0, 1, tx, ty)
        elif cmd == "scale":
            sx = nums[0] if nums else 1.0
            sy = nums[1] if len(nums) > 1 else sx
            step = _Affine(sx, 0, 0, sy, 0, 0)
        elif cmd == "rotate":
            angle = math.radians(nums[0] if nums else 0.0)
            cos_a = math.cos(angle)
            sin_a = math.sin(angle)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = (
                    _Affine(1, 0, 0, 1, cx, cy)
                    .multiply(_Affine(cos_a, sin_a, -sin_a, cos_a, 0, 0))
                    .multiply(_Affine(1, 0, 0, 1, -cx, -cy))
                )
            else:
                step = _Affine(cos_a, sin_a, -sin_a, cos_a, 0, 0)
        elif cmd == "skewX" and nums:
            step = _Affine(1, 0, math.tan(math.radians(nums[0])), 1, 0, 0)
        elif cmd == "skewY" and nums:
            step = _Affine(1, math.tan(math.radians(nums[0])), 0, 1, 0, 0)
        else:
            continue
        matrix = matrix.multiply(step)
    return matrix


def _style_value(attrib: dict[str, str], css_prop: str, attr_name: str) -> str | None:
    style = attrib.get("style", "")
    if css_prop == "fill":
        match = STYLE_FILL_RE.search(style)
    else:
        match = STYLE_STROKE_RE.search(style)
    if match:
        return match.group(1).strip()
    if attr_name in attrib:
        return attrib[attr_name].strip()
    return None


def _merge_style(attrib: dict[str, str], inherited: _StyleContext) -> _StyleContext:
    fill = _style_value(attrib, "fill", "fill")
    stroke = _style_value(attrib, "stroke", "stroke")
    return _StyleContext(
        fill=fill if fill is not None else inherited.fill,
        stroke=stroke if stroke is not None else inherited.stroke,
    )


def _color_visible(value: str | None, *, default_visible: bool = False) -> bool:
    if value is None:
        return default_visible
    lower = value.strip().lower()
    if lower in {"", "none", "transparent"}:
        return False
    if lower.startswith("url("):
        return False
    return True


def _effective_fill(attrib: dict[str, str], inherited: _StyleContext) -> str | None:
    fill = _style_value(attrib, "fill", "fill")
    if fill is None:
        fill = inherited.fill
    if fill is None:
        fill = "black"

    if not _color_visible(fill):
        return None

    style = attrib.get("style", "")
    opacity_match = STYLE_FILL_OPACITY_RE.search(style)
    opacity_text = opacity_match.group(1) if opacity_match else attrib.get("fill-opacity") or attrib.get("opacity")
    opacity = _parse_length(opacity_text, 1.0)
    if opacity <= 0.01:
        return None
    return fill


def _effective_stroke(attrib: dict[str, str], inherited: _StyleContext) -> str | None:
    stroke = _style_value(attrib, "stroke", "stroke")
    if stroke is None:
        stroke = inherited.stroke
    if stroke is None:
        return None
    if not _color_visible(stroke):
        return None
    return stroke


def _view_box(root: ET.Element) -> tuple[float, float, float, float]:
    raw = root.attrib.get("viewBox", "")
    nums = [float(n) for n in FLOAT_RE.findall(raw)]
    if len(nums) == 4:
        return nums[0], nums[1], nums[2], nums[3]
    width = _parse_length(root.attrib.get("width"), 1.0)
    height = _parse_length(root.attrib.get("height"), 1.0)
    return 0.0, 0.0, width, height


def _physical_mm(value: str | None, fallback: float, *, dpi: float) -> float:
    if not value:
        return fallback
    number = _parse_length(value, fallback)
    lower = value.strip().lower()
    if lower.endswith("mm"):
        return number
    if lower.endswith("cm"):
        return number * 10.0
    if lower.endswith("in"):
        return number * 25.4
    if lower.endswith("pt"):
        return number * 25.4 / 72.0
    if lower.endswith("pc"):
        return number * 25.4 / 6.0
    return number / dpi * 25.4


def _user_units_per_mm(root: ET.Element, *, dpi: float) -> float:
    _, _, vb_w, vb_h = _view_box(root)
    if vb_w <= 0 or vb_h <= 0:
        return 1.0

    width_attr = root.attrib.get("width")
    height_attr = root.attrib.get("height")
    width_mm = _physical_mm(width_attr, vb_w, dpi=dpi)
    height_mm = _physical_mm(height_attr, vb_h, dpi=dpi)
    units_per_mm_x = vb_w / max(width_mm, 1e-6)
    units_per_mm_y = vb_h / max(height_mm, 1e-6)
    return (units_per_mm_x + units_per_mm_y) / 2.0


def _polygon_points(attrib: dict[str, str], tag: str) -> list[tuple[float, float]]:
    if tag.endswith("rect"):
        x = _parse_length(attrib.get("x"))
        y = _parse_length(attrib.get("y"))
        w = _parse_length(attrib.get("width"))
        h = _parse_length(attrib.get("height"))
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]

    if tag.endswith("circle"):
        cx = _parse_length(attrib.get("cx"))
        cy = _parse_length(attrib.get("cy"))
        r = _parse_length(attrib.get("r"))
        return _circle_polygon(cx, cy, r, segments=48)

    if tag.endswith("ellipse"):
        cx = _parse_length(attrib.get("cx"))
        cy = _parse_length(attrib.get("cy"))
        rx = _parse_length(attrib.get("rx"))
        ry = _parse_length(attrib.get("ry"))
        return [
            (
                cx + rx * math.cos(2 * math.pi * i / 48),
                cy + ry * math.sin(2 * math.pi * i / 48),
            )
            for i in range(48)
        ]

    points_attr = attrib.get("points", "")
    nums = [float(n) for n in FLOAT_RE.findall(points_attr)]
    if len(nums) < 4:
        return []
    pts = list(zip(nums[0::2], nums[1::2]))
    if tag.endswith("polyline") and pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts


def _circle_polygon(cx: float, cy: float, r: float, *, segments: int) -> list[tuple[float, float]]:
    return [
        (cx + r * math.cos(2 * math.pi * i / segments), cy + r * math.sin(2 * math.pi * i / segments))
        for i in range(segments)
    ]


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _sample_quadratic(x0: float, y0: float, x1: float, y1: float, x2: float, y2: float) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for i in range(1, 9):
        t = i / 8.0
        mt = 1 - t
        bx = mt * mt * x0 + 2 * mt * t * x1 + t * t * x2
        by = mt * mt * y0 + 2 * mt * t * y1 + t * t * y2
        points.append((bx, by))
    return points


def _sample_cubic(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    x3: float,
    y3: float,
) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for i in range(1, 9):
        t = i / 8.0
        mt = 1 - t
        bx = mt**3 * x0 + 3 * mt**2 * t * x1 + 3 * mt * t**2 * x2 + t**3 * x3
        by = mt**3 * y0 + 3 * mt**2 * t * y1 + 3 * mt * t**2 * y2 + t**3 * y3
        points.append((bx, by))
    return points


def _sample_arc(
    x: float,
    y: float,
    rx: float,
    ry: float,
    angle: float,
    large_arc: bool,
    sweep: bool,
    x2: float,
    y2: float,
) -> list[tuple[float, float]]:
    if rx <= 0 or ry <= 0:
        return [(x2, y2)]

    sin_phi = math.sin(math.radians(angle))
    cos_phi = math.cos(math.radians(angle))
    dx = (x - x2) / 2.0
    dy = (y - y2) / 2.0
    x1p = cos_phi * dx + sin_phi * dy
    y1p = -sin_phi * dx + cos_phi * dy
    rx = abs(rx)
    ry = abs(ry)
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        scale = math.sqrt(lam)
        rx *= scale
        ry *= scale

    sq = max((rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p) / (rx * rx * y1p * y1p + ry * ry * x1p * x1p), 0.0)
    coef = math.sqrt(sq)
    if large_arc == sweep:
        coef = -coef
    cxp = coef * ((rx * y1p) / ry)
    cyp = coef * (-(ry * x1p) / rx)
    cx = cos_phi * cxp - sin_phi * cyp + (x + x2) / 2.0
    cy = sin_phi * cxp + cos_phi * cyp + (y + y2) / 2.0

    def vec_angle(ux: float, uy: float, vx: float, vy: float) -> float:
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    theta1 = vec_angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dtheta = vec_angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2 * math.pi

    segments = max(int(abs(dtheta) / (math.pi / 12)), 4)
    points: list[tuple[float, float]] = []
    for i in range(1, segments + 1):
        t = theta1 + dtheta * i / segments
        px = cx + rx * math.cos(t) * cos_phi - ry * math.sin(t) * sin_phi
        py = cy + rx * math.cos(t) * sin_phi + ry * math.sin(t) * cos_phi
        points.append((px, py))
    return points


def _path_to_subpaths(d: str) -> list[list[tuple[float, float]]]:
    subpaths: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    x = y = 0.0
    start_x = start_y = 0.0
    prev_cx = prev_cy = 0.0
    prev_cmd = ""

    def start_subpath(px: float, py: float) -> None:
        nonlocal start_x, start_y, x, y, current
        if current:
            subpaths.append(current)
        current = [(px, py)]
        x, y = px, py
        start_x, start_y = px, py

    def append_point(px: float, py: float) -> None:
        nonlocal x, y
        current.append((px, py))
        x, y = px, py

    for cmd, args_text in PATH_CMD_RE.findall(d):
        nums = [float(n) for n in FLOAT_RE.findall(args_text)]
        if cmd == "M":
            i = 0
            while i + 1 < len(nums):
                px, py = nums[i], nums[i + 1]
                if i == 0:
                    start_subpath(px, py)
                else:
                    append_point(px, py)
                i += 2
        elif cmd == "m":
            i = 0
            while i + 1 < len(nums):
                px = x + nums[i] if i or current else nums[i]
                py = y + nums[i + 1] if i or current else nums[i + 1]
                if i == 0:
                    start_subpath(px, py)
                else:
                    append_point(px, py)
                i += 2
        elif cmd == "L":
            for i in range(0, len(nums) - 1, 2):
                append_point(nums[i], nums[i + 1])
        elif cmd == "l":
            for i in range(0, len(nums) - 1, 2):
                append_point(x + nums[i], y + nums[i + 1])
        elif cmd == "H":
            for n in nums:
                append_point(n, y)
        elif cmd == "h":
            for n in nums:
                append_point(x + n, y)
        elif cmd == "V":
            for n in nums:
                append_point(x, n)
        elif cmd == "v":
            for n in nums:
                append_point(x, y + n)
        elif cmd in {"C", "c"}:
            i = 0
            while i + 5 < len(nums):
                if cmd == "C":
                    x1, y1, x2, y2, x3, y3 = nums[i : i + 6]
                else:
                    x1, y1 = x + nums[i], y + nums[i + 1]
                    x2, y2 = x + nums[i + 2], y + nums[i + 3]
                    x3, y3 = x + nums[i + 4], y + nums[i + 5]
                for px, py in _sample_cubic(x, y, x1, y1, x2, y2, x3, y3):
                    append_point(px, py)
                prev_cx, prev_cy = x2, y2
                i += 6
        elif cmd in {"Q", "q"}:
            i = 0
            while i + 3 < len(nums):
                if cmd == "Q":
                    x1, y1, x2, y2 = nums[i : i + 4]
                else:
                    x1, y1 = x + nums[i], y + nums[i + 1]
                    x2, y2 = x + nums[i + 2], y + nums[i + 3]
                for px, py in _sample_quadratic(x, y, x1, y1, x2, y2):
                    append_point(px, py)
                prev_cx, prev_cy = x1, y1
                i += 4
        elif cmd in {"S", "s"}:
            i = 0
            while i + 3 < len(nums):
                cx1 = x + (x - prev_cx) if prev_cmd in {"C", "c", "S", "s"} else x
                cy1 = y + (y - prev_cy) if prev_cmd in {"C", "c", "S", "s"} else y
                if cmd == "S":
                    x2, y2, x3, y3 = nums[i : i + 4]
                else:
                    x2, y2 = x + nums[i], y + nums[i + 1]
                    x3, y3 = x + nums[i + 2], y + nums[i + 3]
                for px, py in _sample_cubic(x, y, cx1, cy1, x2, y2, x3, y3):
                    append_point(px, py)
                prev_cx, prev_cy = x2, y2
                i += 4
        elif cmd in {"T", "t"}:
            i = 0
            while i + 1 < len(nums):
                x1 = x + (x - prev_cx) if prev_cmd in {"Q", "q", "T", "t"} else x
                y1 = y + (y - prev_cy) if prev_cmd in {"Q", "q", "T", "t"} else y
                if cmd == "T":
                    x2, y2 = nums[i], nums[i + 1]
                else:
                    x2, y2 = x + nums[i], y + nums[i + 1]
                for px, py in _sample_quadratic(x, y, x1, y1, x2, y2):
                    append_point(px, py)
                prev_cx, prev_cy = x1, y1
                i += 2
        elif cmd in {"A", "a"}:
            i = 0
            while i + 6 < len(nums):
                rx, ry, angle = nums[i], nums[i + 1], nums[i + 2]
                large_arc = int(nums[i + 3]) != 0
                sweep = int(nums[i + 4]) != 0
                if cmd == "A":
                    x2, y2 = nums[i + 5], nums[i + 6]
                else:
                    x2, y2 = x + nums[i + 5], y + nums[i + 6]
                for px, py in _sample_arc(x, y, rx, ry, angle, large_arc, sweep, x2, y2):
                    append_point(px, py)
                i += 7
        elif cmd in {"Z", "z"}:
            if current and (x, y) != (start_x, start_y):
                append_point(start_x, start_y)
            x, y = start_x, start_y
        prev_cmd = cmd

    if current:
        subpaths.append(current)
    return subpaths


def _is_closed_polygon(polygon: list[tuple[float, float]]) -> bool:
    if len(polygon) < 3:
        return False
    x0, y0 = polygon[0]
    x1, y1 = polygon[-1]
    return math.hypot(x1 - x0, y1 - y0) < max(1.0, 0.01 * max(abs(x0), abs(y0), abs(x1), abs(y1)))


def _shape_subpaths(elem: ET.Element, tag: str) -> list[list[tuple[float, float]]]:
    if tag == "path":
        return _path_to_subpaths(elem.attrib.get("d", ""))
    polygon = _polygon_points(elem.attrib, tag)
    return [polygon] if polygon else []


def _transform_polygon(
    polygon: list[tuple[float, float]],
    matrix: _Affine,
) -> list[tuple[float, float]]:
    return [matrix.apply(x, y) for x, y in polygon]


def _segment_intersection_y(
    p1: tuple[float, float],
    p2: tuple[float, float],
    y: float,
) -> float | None:
    x1, y1 = p1
    x2, y2 = p2
    if abs(y1 - y2) < 1e-9:
        return None
    if (y < min(y1, y2) - 1e-9) or (y > max(y1, y2) + 1e-9):
        return None
    t = (y - y1) / (y2 - y1)
    if t < -1e-9 or t > 1 + 1e-9:
        return None
    return x1 + t * (x2 - x1)


def hatch_polygon(
    polygon: list[tuple[float, float]],
    *,
    spacing: float,
    angle_deg: float = 0.0,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    if len(polygon) < 3 or spacing <= 0:
        return []

    angle = math.radians(angle_deg)
    cos_a = math.cos(angle)
    sin_a = math.sin(angle)

    def rotate(px: float, py: float) -> tuple[float, float]:
        return px * cos_a - py * sin_a, px * sin_a + py * cos_a

    def unrotate(px: float, py: float) -> tuple[float, float]:
        return px * cos_a + py * sin_a, -px * sin_a + py * cos_a

    rotated = [rotate(x, y) for x, y in polygon]
    min_y = min(p[1] for p in rotated)
    max_y = max(p[1] for p in rotated)
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []

    y = min_y + spacing / 2.0
    while y <= max_y:
        xs: list[float] = []
        for i in range(len(rotated)):
            p1 = rotated[i]
            p2 = rotated[(i + 1) % len(rotated)]
            hit = _segment_intersection_y(p1, p2, y)
            if hit is not None:
                xs.append(hit)
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            if i + 1 >= len(xs):
                break
            a = unrotate(xs[i], y)
            b = unrotate(xs[i + 1], y)
            if math.hypot(b[0] - a[0], b[1] - a[1]) > spacing * 0.05:
                lines.append((a, b))
        y += spacing
    return lines


def _lines_to_path_d(lines: Iterable[tuple[tuple[float, float], tuple[float, float]]]) -> str:
    parts: list[str] = []
    for (x1, y1), (x2, y2) in lines:
        parts.append(f"M{x1:.3f},{y1:.3f}L{x2:.3f},{y2:.3f}")
    return " ".join(parts)


def _hatch_subpaths(
    subpaths: list[list[tuple[float, float]]],
    matrix: _Affine,
    *,
    spacing: float,
    angle_deg: float,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for subpath in subpaths:
        if len(subpath) < 3:
            continue
        if not _is_closed_polygon(subpath):
            continue
        world_polygon = _transform_polygon(subpath, matrix)
        lines.extend(hatch_polygon(world_polygon, spacing=spacing, angle_deg=angle_deg))
    return lines


def _walk_for_hatch(
    elem: ET.Element,
    matrix: _Affine,
    inherited: _StyleContext,
    *,
    parent: ET.Element | None,
    hatch_group: ET.Element,
    spacing: float,
    angle_deg: float,
) -> None:
    tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
    if tag in {"defs", "metadata", "title", "clipPath", "mask", "symbol", "use"}:
        return

    local_matrix = matrix
    if elem.attrib.get("transform"):
        local_matrix = matrix.multiply(_parse_transform_list(elem.attrib.get("transform")))

    style = _merge_style(elem.attrib, inherited)

    if tag in {"svg", "g"}:
        for child in list(elem):
            _walk_for_hatch(
                child,
                local_matrix,
                style,
                parent=elem,
                hatch_group=hatch_group,
                spacing=spacing,
                angle_deg=angle_deg,
            )
        return

    if tag not in SHAPE_TAGS:
        return

    fill = _effective_fill(elem.attrib, style)
    stroke = _effective_stroke(elem.attrib, style)
    hatch_outlines = fill is None and stroke is not None

    if fill is None and not hatch_outlines:
        return

    subpaths = _shape_subpaths(elem, tag)
    lines = _hatch_subpaths(subpaths, local_matrix, spacing=spacing, angle_deg=angle_deg)
    if not lines:
        return

    ET.SubElement(
        hatch_group,
        f"{{{SVG_NS}}}path",
        {
            "d": _lines_to_path_d(lines),
            "fill": "none",
            "stroke": stroke or fill or "black",
            "stroke-width": elem.attrib.get("stroke-width", "0.35"),
        },
    )

    if parent is not None:
        parent.remove(elem)


def apply_svg_hatch(
    svg_bytes: bytes,
    *,
    enabled: bool,
    spacing_mm: float = 1.0,
    angle_deg: float = 0.0,
    dpi: float = 96.0,
) -> bytes:
    if not enabled:
        return svg_bytes

    root = ET.fromstring(svg_bytes)
    units_per_mm = _user_units_per_mm(root, dpi=dpi)
    spacing = max(spacing_mm * units_per_mm, 0.05)
    hatch_group = ET.Element(f"{{{SVG_NS}}}g", {"id": "svg2cnc-hatch", "fill": "none"})

    root_style = _merge_style(root.attrib, _StyleContext())
    _walk_for_hatch(
        root,
        _Affine.identity(),
        root_style,
        parent=None,
        hatch_group=hatch_group,
        spacing=spacing,
        angle_deg=angle_deg,
    )

    if len(list(hatch_group)) > 0:
        root.append(hatch_group)

    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
