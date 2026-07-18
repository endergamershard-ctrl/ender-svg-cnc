"""Post-process G-code for pen offset and bed bounds checking."""

from __future__ import annotations

import re
from dataclasses import dataclass

MOVE_RE = re.compile(r"^(G0|G1)\b(.*)$", re.IGNORECASE)
WORD_RE = re.compile(r"([A-Za-z])(-?(?:\d+(?:\.\d*)?|\.\d+))")
HEAT_CMD_RE = re.compile(r"^M(104|109|140|190|102)\b", re.IGNORECASE)


@dataclass
class PostProcessStats:
    lines_total: int = 0
    moves_adjusted: int = 0
    min_x: float | None = None
    max_x: float | None = None
    min_y: float | None = None
    max_y: float | None = None


def _track_bounds(stats: PostProcessStats, x: float, y: float) -> None:
    stats.min_x = x if stats.min_x is None else min(stats.min_x, x)
    stats.max_x = x if stats.max_x is None else max(stats.max_x, x)
    stats.min_y = y if stats.min_y is None else min(stats.min_y, y)
    stats.max_y = y if stats.max_y is None else max(stats.max_y, y)


def _format_number(value: float) -> str:
    rounded = round(value, 3)
    text = f"{rounded:.3f}".rstrip("0").rstrip(".")
    return text if text else "0"


def apply_pen_offset(
    gcode_text: str,
    *,
    offset_x_mm: float,
    offset_y_mm: float,
    bed_width_mm: float,
    bed_depth_mm: float,
    margin_mm: float,
    strict_bounds: bool = True,
) -> tuple[str, PostProcessStats]:
    """Shift XY moves so pen tip lands on SVG coordinates."""
    stats = PostProcessStats()
    out_lines: list[str] = []
    min_bound = margin_mm
    max_x_bound = bed_width_mm - margin_mm
    max_y_bound = bed_depth_mm - margin_mm
    violations: list[str] = []

    current_x: float | None = None
    current_y: float | None = None

    for raw_line in gcode_text.splitlines():
        stats.lines_total += 1
        line = raw_line.strip()
        if not line or line.startswith(";"):
            out_lines.append(raw_line)
            continue

        match = MOVE_RE.match(line)
        if not match:
            out_lines.append(raw_line)
            continue

        command = match.group(1).upper()
        remainder = match.group(2)
        words = WORD_RE.findall(remainder)

        new_words: list[str] = []
        line_x = current_x
        line_y = current_y
        changed = False

        for axis, value_text in words:
            axis = axis.upper()
            value = float(value_text)
            if axis == "X":
                line_x = round(value - offset_x_mm, 3)
                new_words.append(f"X{_format_number(line_x)}")
                changed = True
            elif axis == "Y":
                line_y = round(value - offset_y_mm, 3)
                new_words.append(f"Y{_format_number(line_y)}")
                changed = True
            else:
                new_words.append(f"{axis}{value_text}")

        if line_x is not None:
            current_x = line_x
        if line_y is not None:
            current_y = line_y

        if changed:
            stats.moves_adjusted += 1
            if current_x is not None and current_y is not None:
                _track_bounds(stats, current_x, current_y)
                if (
                    current_x < min_bound - 1e-6
                    or current_x > max_x_bound + 1e-6
                    or current_y < min_bound - 1e-6
                    or current_y > max_y_bound + 1e-6
                ):
                    violations.append(
                        f"Line {stats.lines_total}: nozzle at "
                        f"X{_format_number(current_x)} Y{_format_number(current_y)} "
                        f"outside bed ({min_bound}-{max_x_bound}, "
                        f"{min_bound}-{max_y_bound})"
                    )

            rebuilt = command + " " + " ".join(new_words)
            out_lines.append(rebuilt)
        else:
            out_lines.append(raw_line)

    if violations and strict_bounds:
        sample = "\n".join(violations[:5])
        extra = ""
        if len(violations) > 5:
            extra = f"\n... and {len(violations) - 5} more."
        raise ValueError(
            "G-code exceeds printable bed after pen offset correction:\n"
            f"{sample}{extra}"
        )

    return "\n".join(out_lines) + ("\n" if gcode_text.endswith("\n") else ""), stats


def strip_heating_commands(gcode_text: str) -> str:
    """Remove or neutralize any G-code that would heat the nozzle or bed."""
    out_lines: list[str] = []
    for raw_line in gcode_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            out_lines.append(raw_line)
            continue
        if HEAT_CMD_RE.match(line):
            cmd = line.split()[0].upper()
            if cmd in {"M104", "M109"}:
                out_lines.append("M104 S0 ; pen mode — no hotend heating")
            elif cmd in {"M140", "M190"}:
                out_lines.append("M140 S0 ; pen mode — no bed heating")
            elif cmd == "M102":
                out_lines.append("; stripped M102 (pen mode — no heating)")
            continue
        out_lines.append(raw_line)
    return "\n".join(out_lines) + ("\n" if gcode_text.endswith("\n") else "")
