#!/usr/bin/env python3
"""Convert SVG files to pen-plotter G-code for Ender 3 V3 SE."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lib.converter import convert_svg, gcode_output_name
from lib.settings import DEFAULT_SETTINGS_PATH


def parse_pen_offset(value: str) -> tuple[float, float]:
    parts = value.split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("pen offset must be X,Y (e.g. 18,-12)")
    try:
        return float(parts[0]), float(parts[1])
    except ValueError as exc:
        raise argparse.ArgumentTypeError("pen offset values must be numbers") from exc


def default_output_path(svg_path: Path) -> Path:
    return svg_path.with_suffix(".gcode")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert SVG to single-layer pen plotter G-code for Ender 3 V3 SE.",
    )
    parser.add_argument("svg", type=Path, help="Input SVG file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output G-code path (default: same name as SVG with .gcode)",
    )
    parser.add_argument(
        "--settings",
        type=Path,
        default=DEFAULT_SETTINGS_PATH,
        help=f"Settings JSON (default: {DEFAULT_SETTINGS_PATH})",
    )
    parser.add_argument("--z-hop", type=float, help="Z-hop height in mm (overrides settings)")
    parser.add_argument("--work-z", type=float, help="Drawing Z height in mm")
    parser.add_argument("--travel-z", type=float, help="Travel/safe Z height in mm")
    parser.add_argument(
        "--pen-offset",
        type=parse_pen_offset,
        metavar="X,Y",
        help="Pen offset from nozzle in mm (e.g. 18,-12)",
    )
    parser.add_argument(
        "--feedrate",
        type=float,
        help="Drawing feedrate in mm/min",
    )
    parser.add_argument(
        "--allow-out-of-bounds",
        action="store_true",
        help="Do not fail when nozzle moves outside the bed margin",
    )
    parser.add_argument(
        "--calibration-at-start",
        action="store_true",
        help="Tap pen at bed center before drawing (verify pen offset)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    svg_path = args.svg.expanduser().resolve()
    if not svg_path.is_file():
        parser.error(f"SVG not found: {svg_path}")

    output_path = args.output or default_output_path(svg_path)
    settings_path = args.settings.expanduser().resolve()
    if not settings_path.is_file():
        parser.error(f"Settings not found: {settings_path}")

    try:
        result = convert_svg(
            svg_path,
            settings_path,
            z_hop=args.z_hop,
            work_z=args.work_z,
            travel_z=args.travel_z,
            pen_offset=args.pen_offset,
            draw_feedrate=args.feedrate,
            strict_bounds=not args.allow_out_of_bounds,
            calibration_at_start=args.calibration_at_start or None,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(result.gcode, encoding="utf-8")
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    meta = result.meta
    stats = result.stats
    print(f"Wrote {output_path}")
    print(
        f"Adjusted {stats.moves_adjusted} XY moves; "
        f"pen offset ({meta['pen_offset_x_mm']}, {meta['pen_offset_y_mm']}) mm"
    )
    if stats.min_x is not None:
        print(
            f"Nozzle travel bounds: "
            f"X {stats.min_x:.2f}-{stats.max_x:.2f}, "
            f"Y {stats.min_y:.2f}-{stats.max_y:.2f}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
