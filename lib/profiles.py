"""Creality printer profiles for pen-plotter bed geometry."""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from typing import Any

from lib.paths import resource_path

PROFILES_PATH = resource_path("settings", "creality-profiles.json")
DEFAULT_PROFILE_ID = "ender-3-v3-se"


@lru_cache(maxsize=1)
def _load_catalog() -> dict[str, dict[str, Any]]:
    with PROFILES_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)
    return {profile["id"]: profile for profile in data["profiles"]}


def list_profiles() -> list[dict[str, Any]]:
    profiles = list(_load_catalog().values())
    profiles.sort(key=lambda p: (p.get("family", ""), p.get("name", "")))
    return profiles


def list_profiles_grouped() -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for profile in list_profiles():
        family = profile.get("family", "Other")
        groups.setdefault(family, []).append(
            {
                "id": profile["id"],
                "name": profile["name"],
                "bed_width_mm": profile["bed_width_mm"],
                "bed_depth_mm": profile["bed_depth_mm"],
            }
        )
    return [
        {"family": family, "profiles": items}
        for family, items in sorted(groups.items())
    ]


def get_profile(profile_id: str) -> dict[str, Any] | None:
    return _load_catalog().get(profile_id)


def default_profile_id() -> str:
    return DEFAULT_PROFILE_ID


def resolve_profile_id(settings: dict[str, Any]) -> str:
    profile_id = settings.get("profile_id")
    if profile_id and profile_id in _load_catalog():
        return profile_id
    return DEFAULT_PROFILE_ID


def machine_from_profile(profile: dict[str, Any]) -> dict[str, Any]:
    margin = float(profile.get("margin_mm", 5))
    depth = float(profile["bed_depth_mm"])
    return {
        "name": profile["name"],
        "bed_width_mm": float(profile["bed_width_mm"]),
        "bed_depth_mm": depth,
        "margin_mm": margin,
        "park_y_mm": float(profile.get("park_y_mm", depth)),
    }


def apply_profile(settings: dict[str, Any], profile_id: str | None = None) -> dict[str, Any]:
    """Return settings with machine geometry synced to the selected Creality profile."""
    updated = copy.deepcopy(settings)
    pid = profile_id or resolve_profile_id(updated)
    profile = get_profile(pid)
    if profile is None:
        pid = DEFAULT_PROFILE_ID
        profile = get_profile(pid)
    assert profile is not None

    updated["profile_id"] = pid
    updated["machine"] = machine_from_profile(profile)
    return updated


def normalize_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Ensure profile_id exists and machine matches the profile."""
    return apply_profile(settings, resolve_profile_id(settings))
