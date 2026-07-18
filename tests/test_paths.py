from __future__ import annotations

import sys
from pathlib import Path


def test_user_config_dir_override(user_config: Path) -> None:
    from lib.paths import user_config_dir, user_settings_path

    assert user_config_dir() == user_config
    assert user_settings_path() == user_config / "user-pen.json"


def test_migrate_legacy_user_settings(user_config: Path, tmp_path: Path) -> None:
    from lib.paths import migrate_legacy_user_settings, user_settings_path

    legacy = tmp_path / "legacy-user-pen.json"
    legacy.write_text('{"profile_id":"ender-3-v3-se"}\n', encoding="utf-8")
    migrated = migrate_legacy_user_settings(legacy)
    assert migrated == user_settings_path()
    assert migrated is not None
    assert migrated.read_text(encoding="utf-8").startswith("{")


def test_resolve_svg2gcode_bin() -> None:
    from lib.paths import resolve_svg2gcode_bin

    path = resolve_svg2gcode_bin()
    assert path.is_file()
    if sys.platform == "win32":
        assert path.name.endswith(".exe")
    else:
        assert path.name == "svg2gcode"
