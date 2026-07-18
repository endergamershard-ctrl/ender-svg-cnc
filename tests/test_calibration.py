from __future__ import annotations

from lib.calibration import build_calibration_gcode, build_calibration_start_snippet
from lib.settings import load_settings


def test_calibration_gcode_has_safety() -> None:
    gcode = build_calibration_gcode(
        center_x=110,
        center_y=110,
        travel_z=5,
        work_z=0.1,
        z_feed=3000,
    )
    assert "G28" in gcode
    assert "M104 S0" in gcode
    assert "G1 X110.000 Y110.000" in gcode


def test_calibration_start_snippet() -> None:
    settings = load_settings()
    snippet = build_calibration_start_snippet(settings)
    assert "Pen calibration mark" in snippet
    assert "G1 X110.000 Y110.000" in snippet
