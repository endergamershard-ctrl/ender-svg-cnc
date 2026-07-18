"""Launch the local web UI and open a browser tab."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer

from lib.paths import VERSION
from web.server import HOST, PORT, Svg2CncHandler


def _port_available(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def _find_port(host: str, preferred: int) -> int:
    if _port_available(host, preferred):
        return preferred
    for port in range(preferred + 1, preferred + 20):
        if _port_available(host, port):
            return port
    raise RuntimeError(
        f"Could not find a free port near {preferred}. "
        "Stop the other SVG2CNC instance or set CNC_PORT."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Start Creality SVG CNC and open the browser.")
    parser.add_argument("--host", default=os.environ.get("CNC_HOST", HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("CNC_PORT", str(PORT))))
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open a browser tab automatically",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print version and exit",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        print(VERSION)
        return 0

    host = args.host
    try:
        port = _find_port(host, args.port)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if port != args.port:
        print(f"Port {args.port} is busy; using {port} instead.")

    url = f"http://{host}:{port}"
    server = ThreadingHTTPServer((host, port), Svg2CncHandler)
    print(f"Creality SVG CNC {VERSION}")
    print(f"Web UI running at {url}")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:

        def _open() -> None:
            time.sleep(0.4)
            webbrowser.open(url)

        threading.Thread(target=_open, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
