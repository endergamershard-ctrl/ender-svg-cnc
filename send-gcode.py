#!/usr/bin/env python3
"""Send a G-code file to the Ender 3 V3 SE over USB serial."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lib.printer_serial import (
    autodetect_connection,
    connect_printer,
    list_serial_ports,
    port_access_hint,
    send_gcode,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stream G-code to Ender 3 V3 SE over USB (OctoPrint-style serial).",
    )
    parser.add_argument("gcode", type=Path, nargs="?", help="G-code file to send")
    parser.add_argument(
        "--port",
        help="Serial port (Linux: /dev/ttyUSB0, Windows: COM3). Auto-detects if omitted.",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=0,
        help="Baud rate (0 = autodetect like OctoPrint)",
    )
    parser.add_argument("--list-ports", action="store_true", help="List serial ports and exit")
    parser.add_argument(
        "--test-connection",
        action="store_true",
        help="Only test connection / baud autodetect, do not send G-code",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_ports:
        ports = list_serial_ports()
        if not ports:
            print("No serial ports found. Is the printer plugged in with a data USB-C cable?")
            return 1
        for port in ports:
            hint = port_access_hint(port)
            suffix = f"  ({hint})" if hint else ""
            print(f"{port}{suffix}")
        return 0

    port = args.port
    if not port:
        ports = list_serial_ports()
        if not ports:
            print("No serial port found. Use --list-ports or specify --port.", file=sys.stderr)
            return 1
        port = ports[0]
        print(f"Using port: {port}")

    hint = port_access_hint(port)
    if hint:
        print(hint, file=sys.stderr)
        return 1

    baud = args.baud or None

    if args.test_connection or args.gcode is None:
        try:
            info = connect_printer(port, baud)
        except (RuntimeError, OSError) as exc:
            print(f"Connection failed: {exc}", file=sys.stderr)
            return 1
        print(f"Connected at {info.baud} baud on {info.port}")
        if info.firmware:
            print(info.firmware)
        return 0

    gcode_path = args.gcode.expanduser().resolve()
    if not gcode_path.is_file():
        parser.error(f"G-code not found: {gcode_path}")

    gcode = gcode_path.read_text(encoding="utf-8")
    print(f"Sending {gcode_path.name} to {port}…")
    print("Keep this terminal open until the job finishes.")

    def progress(sent: int, total: int, line: str) -> None:
        if sent == 1 or sent == total or sent % 25 == 0:
            print(f"  [{sent}/{total}] {line[:60]}")

    try:
        info = send_gcode(gcode, port, baud=baud, on_progress=progress)
    except (FileNotFoundError, PermissionError, RuntimeError, TimeoutError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Done at {info.baud} baud.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
