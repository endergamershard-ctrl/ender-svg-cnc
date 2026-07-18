from __future__ import annotations

from pathlib import Path

from lib.profiles import apply_profile, list_profiles_grouped, normalize_settings
from lib.settings import (
    active_settings_path,
    apply_cli_overrides,
    build_begin_sequence,
    build_end_sequence,
    load_settings,
)


def test_default_settings_load() -> None:
    settings = load_settings()
    assert settings["profile_id"] == "ender-3-v3-se"
    assert settings["machine"]["bed_width_mm"] == 220
    assert settings["gcode"]["disable_heaters"] is True


def test_profile_catalog_grouped() -> None:
    groups = list_profiles_grouped()
    families = {group["family"] for group in groups}
    assert "Ender" in families
    assert "CR" in families


def test_apply_profile_updates_bed(tmp_settings: Path) -> None:
    settings = load_settings(tmp_settings)
    updated = apply_profile(settings, "ender-3-s1-plus")
    assert updated["profile_id"] == "ender-3-s1-plus"
    assert updated["machine"]["bed_width_mm"] == 300
    assert updated["machine"]["park_y_mm"] == 300


def test_cli_overrides() -> None:
    settings = load_settings()
    updated = apply_cli_overrides(
        settings,
        z_hop=4.5,
        work_z=0.2,
        pen_offset=(12.0, -8.0),
        draw_feedrate=1500,
    )
    assert updated["pen"]["z_hop_mm"] == 4.5
    assert updated["pen"]["work_z_mm"] == 0.2
    assert updated["pen"]["offset_x_mm"] == 12.0
    assert updated["pen"]["offset_y_mm"] == -8.0
    assert updated["motion"]["draw_feedrate_mm_min"] == 1500


def test_begin_end_disable_heaters() -> None:
    settings = load_settings()
    begin = build_begin_sequence(settings)
    end = build_end_sequence(settings)
    assert "M104 S0" in begin
    assert "M140 S0" in begin
    assert "M84" in end
    assert "G1 X0 Y220" in end


def test_active_settings_prefers_user_config(user_config: Path) -> None:
    settings = load_settings()
    path = user_config / "user-pen.json"
    path.write_text(
        '{"profile_id":"ender-3-max","machine":{},"pen":{},"motion":{},"svg":{},"gcode":{}}',
        encoding="utf-8",
    )
    assert active_settings_path() == path
    loaded = normalize_settings(load_settings(path))
    assert loaded["profile_id"] == "ender-3-max"
    assert loaded["machine"]["bed_width_mm"] == 300
