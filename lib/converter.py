"""Core SVG to G-code conversion logic."""

from __future__ import annotations

import copy
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from lib.gcode_post import PostProcessStats, apply_pen_offset, strip_heating_commands
from lib.gcode_preview import build_toolpath_preview
from lib.gcode_time import estimate_gcode_time
from lib.gcode_transform import (
    auto_scale_and_center_gcode,
    compute_auto_scale,
    transform_xy_gcode,
)
from lib.paths import resolve_svg2gcode_bin
from lib.settings import (
    DEFAULT_SETTINGS_PATH,
    apply_cli_overrides,
    build_begin_sequence,
    build_end_sequence,
    load_settings,
    write_svg2gcode_settings,
)
from lib.svg_hatch import apply_svg_hatch


@dataclass
class TransformOptions:
    auto_scale: bool = True
    scale: float = 1.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    uniform_scale: bool = True
    rotation_deg: float = 0.0
    mirror_x: bool = False
    mirror_y: bool = False
    translate_x_mm: float = 0.0
    translate_y_mm: float = 0.0


@dataclass
class ConversionResult:
    gcode: str
    stats: PostProcessStats
    meta: dict[str, float]
    filename: str
    scale_factor: float = 1.0
    auto_scale_factor: float = 1.0
    preview: dict | None = None


def _run_svg2gcode(svg_path: Path, settings: dict) -> tuple[str, dict]:
    svg2gcode_bin = resolve_svg2gcode_bin()

    with tempfile.TemporaryDirectory(prefix="svg2cnc-") as tmp_dir:
        tmp = Path(tmp_dir)
        settings_file = tmp / "svg2gcode.settings.json"
        raw_gcode_file = tmp / "raw.gcode"
        input_svg = tmp / "input.svg"

        svg_cfg = settings.get("svg", {})
        svg_bytes = apply_svg_hatch(
            svg_path.read_bytes(),
            enabled=bool(svg_cfg.get("fill_hatch", False)),
            spacing_mm=float(svg_cfg.get("hatch_spacing_mm", 1.0)),
            angle_deg=float(svg_cfg.get("hatch_angle_deg", 0.0)),
            dpi=float(svg_cfg.get("dpi", 96.0)),
        )
        input_svg.write_bytes(svg_bytes)

        payload = write_svg2gcode_settings(settings, settings_file)

        cmd = [
            str(svg2gcode_bin),
            "--settings",
            str(settings_file),
            str(input_svg),
            "-o",
            str(raw_gcode_file),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "unknown error"
            raise RuntimeError(f"svg2gcode failed: {message}")

        return raw_gcode_file.read_text(encoding="utf-8"), payload["_meta"]


def _apply_transform(
    raw_gcode: str,
    meta: dict[str, float],
    transform: TransformOptions,
) -> tuple[str, float, float]:
    """Return transformed pen-path G-code and (applied_scale, auto_scale)."""
    offset_x = meta["pen_offset_x_mm"]
    offset_y = meta["pen_offset_y_mm"]
    bed_w = meta["bed_width_mm"]
    bed_d = meta["bed_depth_mm"]
    margin = meta["margin_mm"]

    auto_scale_factor = 1.0
    gcode = raw_gcode

    if transform.auto_scale:
        gcode, auto_scale_factor = auto_scale_and_center_gcode(
            gcode,
            bed_width_mm=bed_w,
            bed_depth_mm=bed_d,
            margin_mm=margin,
            offset_x_mm=offset_x,
            offset_y_mm=offset_y,
        )
    else:
        auto_scale_factor = compute_auto_scale(
            gcode,
            bed_width_mm=bed_w,
            bed_depth_mm=bed_d,
            margin_mm=margin,
            offset_x_mm=offset_x,
            offset_y_mm=offset_y,
        )

    user_scale_x = max(transform.scale_x if not transform.uniform_scale else transform.scale, 0.01)
    user_scale_y = max(transform.scale_y if not transform.uniform_scale else transform.scale, 0.01)
    pivot_x = bed_w / 2.0 + offset_x
    pivot_y = bed_d / 2.0 + offset_y

    gcode = transform_xy_gcode(
        gcode,
        pivot_x=pivot_x,
        pivot_y=pivot_y,
        scale_x=user_scale_x,
        scale_y=user_scale_y,
        angle_deg=transform.rotation_deg,
        mirror_x=transform.mirror_x,
        mirror_y=transform.mirror_y,
        translate_x=transform.translate_x_mm,
        translate_y=transform.translate_y_mm,
    )

    applied_scale = auto_scale_factor * ((user_scale_x * user_scale_y) ** 0.5)
    return gcode, applied_scale, auto_scale_factor


def convert_svg_path(
    svg_path: Path,
    settings: dict,
    *,
    strict_bounds: bool = True,
    transform: TransformOptions | None = None,
    include_begin_end: bool = True,
) -> ConversionResult:
    transform = transform or TransformOptions()
    raw_gcode, meta = _run_svg2gcode(svg_path, settings)
    transformed, applied_scale, auto_scale_factor = _apply_transform(
        raw_gcode, meta, transform
    )

    final_gcode, stats = apply_pen_offset(
        transformed,
        offset_x_mm=meta["pen_offset_x_mm"],
        offset_y_mm=meta["pen_offset_y_mm"],
        bed_width_mm=meta["bed_width_mm"],
        bed_depth_mm=meta["bed_depth_mm"],
        margin_mm=meta["margin_mm"],
        strict_bounds=strict_bounds,
    )

    if include_begin_end:
        begin = build_begin_sequence(settings)
        end = build_end_sequence(settings)
        body = final_gcode.strip()
        if settings.get("gcode", {}).get("calibration_at_start", False):
            from lib.calibration import build_calibration_start_snippet

            body = build_calibration_start_snippet(settings) + body
        final_gcode = begin + "\n" + body + "\n" + end + "\n"

    final_gcode = strip_heating_commands(final_gcode)

    pen = settings["pen"]
    preview = build_toolpath_preview(
        final_gcode,
        bed_width_mm=meta["bed_width_mm"],
        bed_depth_mm=meta["bed_depth_mm"],
        work_z_mm=float(pen["work_z_mm"]),
        travel_z_mm=float(pen["travel_z_mm"]),
    )
    preview["margin_mm"] = meta["margin_mm"]
    preview["scale_factor"] = applied_scale
    preview["auto_scale_factor"] = auto_scale_factor
    if stats.min_x is not None:
        preview["model_bounds"] = {
            "min_x": stats.min_x,
            "max_x": stats.max_x,
            "min_y": stats.min_y,
            "max_y": stats.max_y,
            "width": stats.max_x - stats.min_x,
            "height": stats.max_y - stats.min_y,
        }
    preview["fits_bed"] = stats.min_x is not None and not (
        stats.min_x < meta["margin_mm"] - 1e-6
        or stats.max_x > meta["bed_width_mm"] - meta["margin_mm"] + 1e-6
        or stats.min_y < meta["margin_mm"] - 1e-6
        or stats.max_y > meta["bed_depth_mm"] - meta["margin_mm"] + 1e-6
    )
    motion = settings["motion"]
    time_est = estimate_gcode_time(
        final_gcode,
        draw_feedrate_mm_min=float(motion["draw_feedrate_mm_min"]),
        travel_feedrate_mm_min=float(motion.get("travel_feedrate_mm_min", 6000)),
        z_feedrate_mm_min=float(motion["z_feedrate_mm_min"]),
        work_z_mm=float(pen["work_z_mm"]),
        travel_z_mm=float(pen["travel_z_mm"]),
    )
    preview["time_estimate"] = time_est

    return ConversionResult(
        gcode=final_gcode,
        stats=stats,
        meta=meta,
        filename=svg_path.name,
        scale_factor=applied_scale,
        auto_scale_factor=auto_scale_factor,
        preview=preview,
    )


def convert_svg(
    svg_path: Path,
    settings_path: Path | None = None,
    *,
    settings: dict | None = None,
    z_hop: float | None = None,
    work_z: float | None = None,
    travel_z: float | None = None,
    pen_offset: tuple[float, float] | None = None,
    draw_feedrate: float | None = None,
    strict_bounds: bool = True,
    auto_scale: bool = True,
    scale: float = 1.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    uniform_scale: bool = True,
    rotation_deg: float = 0.0,
    mirror_x: bool = False,
    mirror_y: bool = False,
    translate_x_mm: float = 0.0,
    translate_y_mm: float = 0.0,
    calibration_at_start: bool | None = None,
) -> ConversionResult:
    if settings is None:
        settings = load_settings(settings_path)
    else:
        settings = copy.deepcopy(settings)
    settings = apply_cli_overrides(
        settings,
        z_hop=z_hop,
        work_z=work_z,
        travel_z=travel_z,
        pen_offset=pen_offset,
        draw_feedrate=draw_feedrate,
    )
    if calibration_at_start is not None:
        settings.setdefault("gcode", {})["calibration_at_start"] = calibration_at_start

    return convert_svg_path(
        svg_path,
        settings,
        strict_bounds=strict_bounds,
        transform=TransformOptions(
            auto_scale=auto_scale,
            scale=scale,
            scale_x=scale_x,
            scale_y=scale_y,
            uniform_scale=uniform_scale,
            rotation_deg=rotation_deg,
            mirror_x=mirror_x,
            mirror_y=mirror_y,
            translate_x_mm=translate_x_mm,
            translate_y_mm=translate_y_mm,
        ),
    )


def convert_svg_bytes(
    svg_bytes: bytes,
    filename: str,
    settings_path: Path | None = None,
    *,
    settings: dict | None = None,
    **kwargs,
) -> ConversionResult:
    with tempfile.TemporaryDirectory(prefix="svg2cnc-upload-") as tmp_dir:
        tmp = Path(tmp_dir)
        safe_name = Path(filename).name or "upload.svg"
        if not safe_name.lower().endswith(".svg"):
            safe_name += ".svg"
        svg_path = tmp / safe_name
        svg_path.write_bytes(svg_bytes)
        result = convert_svg(svg_path, settings_path, settings=settings, **kwargs)
        result.filename = safe_name
        return result


def gcode_output_name(svg_filename: str) -> str:
    stem = Path(svg_filename).stem or "output"
    return f"{stem}.gcode"
