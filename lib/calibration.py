"""Pen offset calibration G-code generation."""

from lib.settings import heater_off_lines


def build_calibration_start_snippet(settings: dict) -> str:
    """Short center pen-down mark inserted after homing, before the drawing."""
    machine = settings["machine"]
    pen = settings["pen"]
    motion = settings["motion"]
    center_x = float(machine["bed_width_mm"]) / 2.0
    center_y = float(machine["bed_depth_mm"]) / 2.0
    travel_z = float(pen["travel_z_mm"])
    work_z = float(pen["work_z_mm"])
    z_feed = int(motion["z_feedrate_mm_min"])
    travel_feed = int(motion.get("travel_feedrate_mm_min", 3000))
    return "\n".join(
        [
            "; Pen calibration mark at job start",
            f"G1 Z{travel_z:.3f} F{z_feed}",
            f"G1 X{center_x:.3f} Y{center_y:.3f} F{travel_feed}",
            f"G1 Z{work_z:.3f} F{z_feed}  ; pen down — check mark vs nozzle",
            f"G1 Z{travel_z:.3f} F{z_feed}  ; pen up",
            "",
        ]
    )


def build_calibration_gcode(
    *,
    center_x: float,
    center_y: float,
    travel_z: float,
    work_z: float,
    z_feed: int,
) -> str:
    return "\n".join(
        [
            "; Pen offset calibration for Ender 3 V3 SE",
            "; Homes, moves nozzle to bed center, then lowers pen.",
            "G28",
            "G90",
            *heater_off_lines(),
            f"G1 Z{travel_z:.3f} F{z_feed}",
            f"G1 X{center_x:.3f} Y{center_y:.3f} F3000",
            f"G1 Z{work_z:.3f} F{z_feed}",
            "; Mark where the PEN TIP lands on the paper.",
            "; Measure offset from nozzle center to pen mark.",
            "G1 Z10 F3000",
            "G1 X0 Y220 F3000",
            "M84",
            "",
        ]
    )
