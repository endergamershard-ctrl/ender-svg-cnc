"""Shared pytest fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_SVG = ROOT / "examples" / "test.svg"


@pytest.fixture
def example_svg() -> Path:
    return EXAMPLE_SVG


@pytest.fixture
def tmp_settings(tmp_path: Path) -> Path:
    source = ROOT / "settings" / "ender3-v3-se-pen.default.json"
    path = tmp_path / "settings.json"
    path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return path


@pytest.fixture
def user_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    config = tmp_path / "config"
    config.mkdir()
    monkeypatch.setenv("ENDER_SVG_CNC_CONFIG", str(config))
    return config
