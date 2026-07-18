#!/usr/bin/env python3
"""Generate a calibration G-code file and compute pen offset from measurements."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lib.calibration import build_calibration_gcode
from lib.paths import user_config_dir
from lib.settings import DEFAULT_SETTINGS_PATH, load_settings


def compute_offset(
    nozzle_x: float,
    nozzle_y: float,
    pen_x: float,
    pen_y: float,
) -> tuple[float, float]:
    """Return pen offset: pen_position = nozzle_position + offset."""
    return pen_x - nozzle_x, pen_y - nozzle_y


def update_settings_offset(settings_path: Path, offset_x: float, offset_y: float) -> None:
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    data.setdefault("pen", {})
    data["pen"]["offset_x_mm"] = round(offset_x, 3)
    data["pen"]["offset_y_mm"] = round(offset_y, 3)
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate calibration G-code and/or compute pen offset from measurements."
        ),
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=user_config_dir() / "calibration-offset.gcode",
        help="Calibration G-code output path (default: user config directory)",
    )
    parser.add_argument(
        "--settings",
        type=Path,
        default=DEFAULT_SETTINGS_PATH,
        help="Settings JSON to read/write",
    )
    parser.add_argument(
        "--measure",
        nargs=4,
        metavar=("NOZZLE_X", "NOZZLE_Y", "PEN_X", "PEN_Y"),
        type=float,
        help="Compute offset from nozzle and pen mark positions (mm)",
    )
    parser.add_argument(
        "--write-settings",
        action="store_true",
        help="When used with --measure, save offset into settings JSON",
    )
    parser.add_argument(
        "--gcode-only",
        action="store_true",
        help="Only write calibration G-code; skip interactive instructions",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    settings = load_settings(args.settings.expanduser().resolve())
    machine = settings["machine"]
    pen = settings["pen"]
    motion = settings["motion"]

    center_x = float(machine["bed_width_mm"]) / 2.0
    center_y = float(machine["bed_depth_mm"]) / 2.0
    gcode = build_calibration_gcode(
        center_x=center_x,
        center_y=center_y,
        travel_z=float(pen["travel_z_mm"]),
        work_z=float(pen["work_z_mm"]),
        z_feed=int(motion["z_feedrate_mm_min"]),
    )

    output_path = args.output.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(gcode, encoding="utf-8")
    print(f"Wrote calibration G-code: {output_path}")

    if not args.gcode_only:
        print()
        print("Calibration steps:")
        print("1. Put paper on the bed and run the G-code on your printer.")
        print(f"2. Nozzle stops at bed center ({center_x:.1f}, {center_y:.1f}) mm.")
        print("3. Mark where the PEN TIP touches the paper.")
        print("4. Measure pen mark position relative to the same origin (front-left).")
        print("5. Compute offset:")
        print(
            "   python calibrate-offset.py --measure NOZZLE_X NOZZLE_Y PEN_X PEN_Y "
            "--write-settings"
        )
        print()
        print("Offset definition: pen = nozzle + offset")

    if args.measure:
        nozzle_x, nozzle_y, pen_x, pen_y = args.measure
        offset_x, offset_y = compute_offset(nozzle_x, nozzle_y, pen_x, pen_y)
        print()
        print(f"Computed pen offset: X={offset_x:.3f} mm, Y={offset_y:.3f} mm")
        print(
            "Use in settings as "
            f'"offset_x_mm": {offset_x:.3f}, "offset_y_mm": {offset_y:.3f}'
        )
        if args.write_settings:
            settings_path = args.settings.expanduser().resolve()
            update_settings_offset(settings_path, offset_x, offset_y)
            print(f"Updated {settings_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
