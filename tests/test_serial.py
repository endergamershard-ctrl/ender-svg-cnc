from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

from lib.printer_serial import (
    example_port,
    list_serial_ports,
    parse_gcode_lines,
    port_access_hint,
)


def test_parse_gcode_lines_strips_comments() -> None:
    lines = parse_gcode_lines("G28 ; home\n\n; comment\nG1 X10 Y10\n")
    assert lines == ["G28", "G1 X10 Y10"]


def test_example_port_is_platform_specific() -> None:
    port = example_port()
    if sys.platform == "win32":
        assert port.startswith("COM")
    else:
        assert port.startswith("/dev/")


def test_list_serial_ports_windows_com() -> None:
    fake = MagicMock()
    fake.device = "COM5"
    fake.description = "USB-SERIAL CH340"
    fake.manufacturer = "wch.cn"
    with (
        patch("lib.printer_serial.sys.platform", "win32"),
        patch("lib.printer_serial.list_ports.comports", return_value=[fake]),
        patch("lib.printer_serial._linux_ports", return_value=[]),
    ):
        ports = list_serial_ports()
    assert ports == ["COM5"]


def test_port_access_hint_windows_permission() -> None:
    with (
        patch("lib.printer_serial.sys.platform", "win32"),
        patch("lib.printer_serial.serial.Serial", side_effect=Exception("x")),
    ):
        # SerialException path
        import serial

        with patch(
            "lib.printer_serial.serial.Serial",
            side_effect=serial.SerialException("Access is denied"),
        ):
            hint = port_access_hint("COM3")
    assert hint is not None
    assert "CH340" in hint or "Close other apps" in hint
