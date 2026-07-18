from __future__ import annotations

from pathlib import Path

from lib.converter import convert_svg, convert_svg_bytes, gcode_output_name


def test_convert_example_svg(example_svg: Path, tmp_settings: Path) -> None:
    result = convert_svg(example_svg, tmp_settings, auto_scale=True)
    assert "G28" in result.gcode
    assert "M104 S0" in result.gcode
    assert "M140 S0" in result.gcode
    assert result.preview is not None
    assert "draw" in result.preview
    assert result.preview["time_estimate"]["seconds"] >= 0
    assert result.stats.moves_adjusted >= 0


def test_convert_bytes_and_name(example_svg: Path, tmp_settings: Path) -> None:
    payload = example_svg.read_bytes()
    result = convert_svg_bytes(payload, "demo.SVG", settings_path=tmp_settings)
    assert gcode_output_name(result.filename) == "demo.gcode"
    assert result.gcode.startswith("G28")


def test_calibration_at_start(example_svg: Path, tmp_settings: Path) -> None:
    result = convert_svg(
        example_svg,
        tmp_settings,
        calibration_at_start=True,
    )
    assert "Pen calibration mark at job start" in result.gcode


def test_rotation_and_mirror(example_svg: Path, tmp_settings: Path) -> None:
    result = convert_svg(
        example_svg,
        tmp_settings,
        auto_scale=True,
        rotation_deg=90,
        mirror_x=True,
        scale=0.8,
    )
    assert result.preview is not None
    assert result.scale_factor > 0
