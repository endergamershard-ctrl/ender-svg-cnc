from __future__ import annotations

import pytest

from lib.gcode_post import apply_pen_offset, strip_heating_commands


def test_strip_heating_commands() -> None:
    raw = "G1 X10 Y10\nM104 S200\nM140 S60\nM102 S1\nG1 X20 Y20\n"
    cleaned = strip_heating_commands(raw)
    assert "M104 S0" in cleaned
    assert "M140 S0" in cleaned
    assert "M102 S1" not in cleaned
    assert "stripped M102" in cleaned
    assert "G1 X10 Y10" in cleaned


def test_pen_offset_shifts_xy() -> None:
    raw = "G1 X50 Y50 F3000\n"
    out, stats = apply_pen_offset(
        raw,
        offset_x_mm=10,
        offset_y_mm=-5,
        bed_width_mm=220,
        bed_depth_mm=220,
        margin_mm=5,
    )
    assert "X40" in out
    assert "Y55" in out
    assert stats.moves_adjusted == 1


def test_strict_bounds_raises() -> None:
    raw = "G1 X0 Y0 F3000\n"
    with pytest.raises(ValueError, match="exceeds printable bed"):
        apply_pen_offset(
            raw,
            offset_x_mm=0,
            offset_y_mm=0,
            bed_width_mm=220,
            bed_depth_mm=220,
            margin_mm=5,
            strict_bounds=True,
        )
