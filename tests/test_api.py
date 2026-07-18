from __future__ import annotations

import base64
import json
import threading
from http.client import HTTPConnection
from pathlib import Path

import pytest

from web.server import Svg2CncHandler
from http.server import ThreadingHTTPServer


@pytest.fixture
def api_server(user_config: Path, example_svg: Path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Svg2CncHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    yield {
        "host": host,
        "port": port,
        "svg": example_svg,
        "config": user_config,
    }
    server.shutdown()
    server.server_close()


def _request(server, method: str, path: str, body: dict | None = None):
    conn = HTTPConnection(server["host"], server["port"], timeout=30)
    headers = {"Content-Type": "application/json"}
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    conn.request(method, path, body=payload, headers=headers)
    response = conn.getresponse()
    raw = response.read()
    conn.close()
    content_type = response.getheader("Content-Type") or ""
    if "application/json" in content_type:
        data = json.loads(raw.decode("utf-8"))
    else:
        data = raw.decode("utf-8")
    return response.status, data


def test_settings_and_profiles_api(api_server) -> None:
    status, profiles = _request(api_server, "GET", "/api/profiles")
    assert status == 200
    assert profiles["groups"]

    status, settings = _request(api_server, "GET", "/api/settings")
    assert status == 200
    assert settings["profile_id"] == "ender-3-v3-se"

    settings["pen"]["z_hop_mm"] = 3.5
    status, saved = _request(api_server, "POST", "/api/settings", settings)
    assert status == 200
    assert saved["pen"]["z_hop_mm"] == 3.5
    assert (api_server["config"] / "user-pen.json").is_file()


def test_preview_and_convert_api(api_server) -> None:
    svg_b64 = base64.b64encode(api_server["svg"].read_bytes()).decode("ascii")
    payload = {
        "filename": "test.svg",
        "svg_base64": svg_b64,
        "options": {
            "auto_scale": True,
            "allow_out_of_bounds": False,
        },
    }
    status, preview = _request(api_server, "POST", "/api/preview", payload)
    assert status == 200
    assert preview["preview"]
    assert "gcode" not in preview

    status, converted = _request(api_server, "POST", "/api/convert", payload)
    assert status == 200
    assert "G28" in converted["gcode"]
    assert converted["filename"].endswith(".gcode")


def test_ports_api(api_server) -> None:
    status, data = _request(api_server, "GET", "/api/ports")
    assert status == 200
    assert "ports" in data
    assert "example_port" in data


def test_static_vendor_assets(api_server) -> None:
    conn = HTTPConnection(api_server["host"], api_server["port"], timeout=10)
    conn.request("GET", "/static/vendor/three/three.module.js")
    response = conn.getresponse()
    body = response.read()
    conn.close()
    assert response.status == 200
    assert len(body) > 1000
