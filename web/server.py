"""Local web UI for SVG to G-code conversion (stdlib only)."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from lib.converter import convert_svg_bytes, gcode_output_name
from lib.paths import VERSION, resource_path, user_settings_path
from lib.profiles import list_profiles_grouped, normalize_settings
from lib.printer_serial import (
    cancel_send,
    connect_printer,
    example_port,
    get_send_state,
    is_send_active,
    list_serial_ports,
    port_access_hint,
    start_send_async,
)
from lib.settings import active_settings_path, apply_cli_overrides, load_settings

STATIC_DIR = resource_path("web", "static")

HOST = os.environ.get("CNC_HOST", "127.0.0.1")
PORT = int(os.environ.get("CNC_PORT", "8765"))


def _settings_for_api() -> dict:
    return normalize_settings(load_settings(active_settings_path()))


def _user_settings_path() -> Path:
    return user_settings_path()


def _json_response(handler: BaseHTTPRequestHandler, payload: dict, status: int = 200) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _text_response(
    handler: BaseHTTPRequestHandler,
    body: str,
    *,
    status: int = 200,
    content_type: str = "text/plain; charset=utf-8",
    headers: dict[str, str] | None = None,
) -> None:
    encoded = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(encoded)))
    for key, value in (headers or {}).items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.wfile.write(encoded)


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length) if length else b"{}"
    return json.loads(raw.decode("utf-8"))


def _serve_static(handler: BaseHTTPRequestHandler, relative_path: str) -> bool:
    safe = Path(relative_path).name if "/" not in relative_path else relative_path
    if safe.startswith("static/"):
        safe = safe.removeprefix("static/")
    file_path = (STATIC_DIR / safe).resolve()
    if not file_path.is_file() or STATIC_DIR not in file_path.parents:
        return False

    content = file_path.read_bytes()
    content_type, _ = mimetypes.guess_type(str(file_path))
    content_type = content_type or "application/octet-stream"
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(content)))
    handler.end_headers()
    handler.wfile.write(content)
    return True


def _parse_convert_request(payload: dict) -> tuple[bytes, str, dict, dict]:
    """Return svg_bytes, filename, settings, transform_options from API payload."""
    filename = payload.get("filename") or "upload.svg"
    svg_b64 = payload.get("svg_base64") or ""
    options = payload.get("options") or {}

    if not filename.lower().endswith(".svg"):
        raise ValueError("Please upload an .svg file")

    try:
        svg_bytes = base64.b64decode(svg_b64, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid SVG data") from exc

    if not svg_bytes.strip():
        raise ValueError("SVG file is empty")

    settings = _settings_for_api()
    pen_offset = None
    if "pen_offset_x" in options and "pen_offset_y" in options:
        pen_offset = (float(options["pen_offset_x"]), float(options["pen_offset_y"]))

    settings = apply_cli_overrides(
        settings,
        z_hop=options.get("z_hop"),
        work_z=options.get("work_z"),
        travel_z=options.get("travel_z"),
        pen_offset=pen_offset,
        draw_feedrate=options.get("feedrate"),
    )
    if options.get("tolerance") is not None:
        settings.setdefault("svg", {})["tolerance_mm"] = float(options["tolerance"])
    if "fill_hatch" in options:
        settings.setdefault("svg", {})["fill_hatch"] = bool(options["fill_hatch"])
    if options.get("hatch_spacing_mm") is not None:
        settings.setdefault("svg", {})["hatch_spacing_mm"] = float(options["hatch_spacing_mm"])

    if "present_at_end" in options:
        settings.setdefault("gcode", {})["present_at_end"] = bool(options["present_at_end"])
    if "calibration_at_start" in options:
        settings.setdefault("gcode", {})["calibration_at_start"] = bool(
            options["calibration_at_start"]
        )

    transform_options = {
        "strict_bounds": not bool(options.get("allow_out_of_bounds")),
        "auto_scale": bool(options.get("auto_scale", True)),
        "scale": float(options.get("scale", 1.0)),
        "scale_x": float(options.get("scale_x", options.get("scale", 1.0))),
        "scale_y": float(options.get("scale_y", options.get("scale", 1.0))),
        "uniform_scale": bool(options.get("uniform_scale", True)),
        "rotation_deg": float(options.get("rotation_deg", 0.0)),
        "mirror_x": bool(options.get("mirror_x")),
        "mirror_y": bool(options.get("mirror_y")),
        "translate_x_mm": float(options.get("translate_x_mm", 0.0)),
        "translate_y_mm": float(options.get("translate_y_mm", 0.0)),
    }
    return svg_bytes, filename, settings, transform_options


def _result_to_api_dict(result) -> dict:
    stats = result.stats
    meta = result.meta
    bounds = None
    if stats.min_x is not None:
        bounds = {
            "min_x": stats.min_x,
            "max_x": stats.max_x,
            "min_y": stats.min_y,
            "max_y": stats.max_y,
        }

    return {
        "filename": gcode_output_name(result.filename),
        "moves_adjusted": stats.moves_adjusted,
        "pen_offset_x": meta["pen_offset_x_mm"],
        "pen_offset_y": meta["pen_offset_y_mm"],
        "bounds": bounds,
        "scale_factor": result.scale_factor,
        "auto_scale_factor": result.auto_scale_factor,
        "preview": result.preview,
        "fits_bed": result.preview.get("fits_bed") if result.preview else None,
        "time_estimate": result.preview.get("time_estimate") if result.preview else None,
    }


class Svg2CncHandler(BaseHTTPRequestHandler):
    server_version = f"SVG2CNC/{VERSION}"

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path

        if path == "/":
            index = STATIC_DIR / "index.html"
            _text_response(self, index.read_text(encoding="utf-8"), content_type="text/html; charset=utf-8")
            return

        if path == "/api/profiles":
            _json_response(self, {"groups": list_profiles_grouped()})
            return

        if path == "/api/settings":
            _json_response(self, _settings_for_api())
            return

        if path == "/api/ports":
            ports = list_serial_ports()
            hints = {port: port_access_hint(port) for port in ports}
            _json_response(
                self,
                {
                    "ports": ports,
                    "hints": hints,
                    "default_baud": 115200,
                    "example_port": example_port(),
                },
            )
            return

        if path == "/api/send/status":
            state = get_send_state()
            _json_response(
                self,
                {
                    "status": state.status,
                    "total_lines": state.total_lines,
                    "sent_lines": state.sent_lines,
                    "current_line": state.current_line,
                    "message": state.message,
                    "port": state.port,
                    "active": is_send_active(),
                },
            )
            return

        if path == "/api/calibration.gcode":
            from lib.calibration import build_calibration_gcode

            settings = _settings_for_api()
            machine = settings["machine"]
            pen = settings["pen"]
            motion = settings["motion"]
            gcode = build_calibration_gcode(
                center_x=float(machine["bed_width_mm"]) / 2.0,
                center_y=float(machine["bed_depth_mm"]) / 2.0,
                travel_z=float(pen["travel_z_mm"]),
                work_z=float(pen["work_z_mm"]),
                z_feed=int(motion["z_feedrate_mm_min"]),
            )
            _text_response(
                self,
                gcode,
                headers={"Content-Disposition": 'attachment; filename="calibration-offset.gcode"'},
            )
            return

        static_path = path.lstrip("/")
        if _serve_static(self, static_path):
            return

        _json_response(self, {"detail": "Not found"}, status=404)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path

        if path == "/api/settings":
            payload = _read_json_body(self)
            required = ("machine", "pen", "motion", "svg", "gcode")
            if not all(key in payload for key in required):
                _json_response(self, {"detail": "Invalid settings structure"}, status=400)
                return
            payload = normalize_settings(payload)
            settings_path = _user_settings_path()
            settings_path.parent.mkdir(parents=True, exist_ok=True)
            settings_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            _json_response(self, payload)
            return

        if path == "/api/preview":
            self._handle_preview()
            return

        if path == "/api/convert":
            self._handle_convert()
            return

        if path == "/api/send":
            self._handle_send()
            return

        if path == "/api/connect":
            self._handle_connect()
            return

        if path == "/api/send/cancel":
            cancelled = cancel_send()
            _json_response(self, {"cancelled": cancelled})
            return

        _json_response(self, {"detail": "Not found"}, status=404)

    def _handle_connect(self) -> None:
        try:
            payload = _read_json_body(self)
        except json.JSONDecodeError:
            _json_response(self, {"detail": "Invalid JSON body"}, status=400)
            return

        port = payload.get("port") or ""
        baud = payload.get("baud")
        if not port:
            ports = list_serial_ports()
            if not ports:
                _json_response(self, {"detail": "No serial port found"}, status=400)
                return
            port = ports[0]

        hint = port_access_hint(port)
        if hint:
            _json_response(self, {"detail": hint}, status=403)
            return

        try:
            info = connect_printer(port, int(baud) if baud else None)
        except (RuntimeError, OSError) as exc:
            _json_response(self, {"detail": str(exc)}, status=400)
            return

        _json_response(
            self,
            {
                "port": info.port,
                "baud": info.baud,
                "firmware": info.firmware,
                "message": f"Connected at {info.baud} baud",
            },
        )

    def _handle_send(self) -> None:
        try:
            payload = _read_json_body(self)
        except json.JSONDecodeError:
            _json_response(self, {"detail": "Invalid JSON body"}, status=400)
            return

        gcode = payload.get("gcode") or ""
        port = payload.get("port") or ""
        baud_raw = payload.get("baud")
        baud = int(baud_raw) if baud_raw else None

        if not gcode.strip():
            _json_response(self, {"detail": "No G-code to send"}, status=400)
            return
        if not port:
            ports = list_serial_ports()
            if not ports:
                _json_response(
                    self,
                    {"detail": "No serial port found. Plug in the printer with a data USB-C cable."},
                    status=400,
                )
                return
            port = ports[0]

        hint = port_access_hint(port)
        if hint:
            _json_response(self, {"detail": hint}, status=403)
            return

        try:
            start_send_async(gcode, port, baud=baud)
        except RuntimeError as exc:
            _json_response(self, {"detail": str(exc)}, status=409)
            return

        _json_response(self, {"started": True, "port": port, "baud": baud or "auto"})

    def _handle_preview(self) -> None:
        try:
            payload = _read_json_body(self)
        except json.JSONDecodeError:
            _json_response(self, {"detail": "Invalid JSON body"}, status=400)
            return

        try:
            svg_bytes, filename, settings, transform_options = _parse_convert_request(payload)
            transform_options["strict_bounds"] = False
            result = convert_svg_bytes(
                svg_bytes,
                filename,
                settings=settings,
                **transform_options,
            )
        except ValueError as exc:
            _json_response(self, {"detail": str(exc)}, status=400)
            return
        except (FileNotFoundError, RuntimeError) as exc:
            _json_response(self, {"detail": str(exc)}, status=400)
            return

        _json_response(self, _result_to_api_dict(result))

    def _handle_convert(self) -> None:
        try:
            payload = _read_json_body(self)
        except json.JSONDecodeError:
            _json_response(self, {"detail": "Invalid JSON body"}, status=400)
            return

        try:
            svg_bytes, filename, settings, transform_options = _parse_convert_request(payload)
            result = convert_svg_bytes(
                svg_bytes,
                filename,
                settings=settings,
                **transform_options,
            )
        except ValueError as exc:
            _json_response(self, {"detail": str(exc)}, status=400)
            return
        except (FileNotFoundError, RuntimeError) as exc:
            _json_response(self, {"detail": str(exc)}, status=400)
            return

        response_payload = _result_to_api_dict(result)
        response_payload["gcode"] = result.gcode
        _json_response(self, response_payload)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Svg2CncHandler)
    print(f"SVG2CNC web UI running at http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()


if __name__ == "__main__":
    main()
