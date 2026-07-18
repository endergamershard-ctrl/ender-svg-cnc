"""OctoPrint-style serial connection for Marlin printers (pyserial)."""

from __future__ import annotations

import glob
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import serial
from serial.tools import list_ports

DEFAULT_BAUD = 115200

# OctoPrint autodetect order + Ender 3 V3 SE community firmware rates
AUTODETECT_BAUDS = (
    115200,
    150000,
    128000,
    250000,
    230400,
    57600,
    38400,
    19200,
    9600,
)

HANDSHAKE_COMMANDS = ("M110 N0", "M105", "M115")


@dataclass
class SendState:
    status: str = "idle"
    total_lines: int = 0
    sent_lines: int = 0
    current_line: str = ""
    message: str = ""
    port: str = ""
    baud: int = 0


@dataclass
class ConnectionInfo:
    port: str
    baud: int
    firmware: str = ""


@dataclass
class _SendJob:
    lock: threading.Lock = field(default_factory=threading.Lock)
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    state: SendState = field(default_factory=SendState)


_JOB = _SendJob()
_LAST_CONNECTION: ConnectionInfo | None = None


def _linux_ports() -> list[str]:
    ports: list[str] = []
    for pattern in ("/dev/serial/by-id/*", "/dev/ttyUSB*", "/dev/ttyACM*"):
        ports.extend(sorted(glob.glob(pattern)))
    return ports


def _comport_filter(info: object) -> bool:
    device = str(getattr(info, "device", "") or "")
    description = str(getattr(info, "description", "") or "").lower()
    manufacturer = str(getattr(info, "manufacturer", "") or "").lower()
    if sys.platform == "win32":
        return device.upper().startswith("COM")
    if "ttyUSB" in device or "ttyACM" in device:
        return True
    keywords = ("ch340", "cp210", "ftdi", "usb serial", "uart", "arduino", "creality")
    blob = f"{description} {manufacturer}"
    return any(key in blob for key in keywords)


def list_serial_ports() -> list[str]:
    ports: list[str] = []
    if sys.platform.startswith("linux"):
        ports.extend(_linux_ports())

    for info in list_ports.comports():
        if _comport_filter(info) and info.device not in ports:
            ports.append(info.device)

    # Stable unique order: Linux by-id first, then remaining.
    seen: set[str] = set()
    unique: list[str] = []
    for port in ports:
        if port not in seen:
            seen.add(port)
            unique.append(port)
    return unique


def example_port() -> str:
    if sys.platform == "win32":
        return "COM3"
    if sys.platform == "darwin":
        return "/dev/tty.usbserial-*"
    return "/dev/ttyUSB0"


def port_access_hint(port: str) -> str | None:
    if not port:
        return None
    try:
        with serial.Serial(port, exclusive=True):
            return None
    except serial.SerialException as exc:
        message = str(exc)
        lower = message.lower()
        if "permission" in lower or "denied" in lower or "access is denied" in lower:
            if sys.platform == "win32":
                return (
                    f"No permission to access {port}. Close other apps using the port "
                    "(Creality Print, Pronterface, another terminal) and try again. "
                    "Install the CH340/CP210x driver if the port is missing."
                )
            if sys.platform.startswith("linux"):
                return (
                    f"No permission to access {port}. Add your user to the dialout/uucp "
                    "group, then log out and back in:\n"
                    "  sudo usermod -aG dialout,uucp $USER"
                )
            return f"No permission to access {port}: {message}"
        return message
    except OSError as exc:
        return str(exc)


def parse_gcode_lines(gcode: str) -> list[str]:
    lines: list[str] = []
    for raw in gcode.splitlines():
        line = raw.strip()
        if not line:
            continue
        if ";" in line:
            line = line.split(";", 1)[0].strip()
        if line:
            lines.append(line.upper())
    return lines


def _open_serial(port: str, baud: int) -> serial.Serial:
    return serial.Serial(
        port=port,
        baudrate=baud,
        timeout=2.0,
        write_timeout=10.0,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        xonxoff=False,
        rtscts=False,
        dsrdtr=False,
    )


def _reset_ch340(ser: serial.Serial) -> None:
    """Toggle DTR like OctoPrint/Pronterface to wake CH340 boards."""
    try:
        ser.dtr = False
        time.sleep(0.1)
        ser.dtr = True
    except (AttributeError, serial.SerialException):
        pass
    time.sleep(2.0)
    ser.reset_input_buffer()
    ser.reset_output_buffer()


def _readline(ser: serial.Serial, timeout: float = 2.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = ser.readline().decode("utf-8", errors="ignore").strip()
        if line:
            return line
    return ""


def _wait_for_ok(ser: serial.Serial, timeout: float = 5.0) -> list[str]:
    responses: list[str] = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = _readline(ser, timeout=max(0.1, deadline - time.time()))
        if not line:
            continue
        responses.append(line)
        lower = line.lower()
        if lower.startswith("error:"):
            raise RuntimeError(line)
        if "ok" in lower.split():
            return responses
        if lower.startswith("wait") or "busy" in lower:
            continue
    raise TimeoutError("Timed out waiting for printer ok")


def _handshake(ser: serial.Serial) -> str | None:
    firmware_line = None
    for command in HANDSHAKE_COMMANDS:
        ser.write(f"{command}\n".encode("ascii"))
        try:
            responses = _wait_for_ok(ser, timeout=3.0)
        except TimeoutError:
            continue
        for line in responses:
            if line.startswith("FIRMWARE_NAME") or "Marlin" in line:
                firmware_line = line
        return firmware_line or "ok"
    raise TimeoutError("Printer did not respond to handshake (tried M110/M105/M115)")


def autodetect_connection(port: str) -> ConnectionInfo:
    errors: list[str] = []
    for baud in AUTODETECT_BAUDS:
        try:
            with _open_serial(port, baud) as ser:
                _reset_ch340(ser)
                firmware = _handshake(ser) or ""
                return ConnectionInfo(port=port, baud=baud, firmware=firmware)
        except (serial.SerialException, TimeoutError, RuntimeError, OSError) as exc:
            errors.append(f"{baud}: {exc}")
            continue

    detail = "; ".join(errors[:4])
    raise RuntimeError(
        f"Could not connect on {port}. Tried baud rates {', '.join(map(str, AUTODETECT_BAUDS))}. "
        f"Details: {detail}"
    )


def connect_printer(port: str, baud: int | None = None) -> ConnectionInfo:
    global _LAST_CONNECTION
    if baud:
        with _open_serial(port, baud) as ser:
            _reset_ch340(ser)
            firmware = _handshake(ser) or ""
        info = ConnectionInfo(port=port, baud=baud, firmware=firmware)
    else:
        info = autodetect_connection(port)

    _LAST_CONNECTION = info
    return info


def send_gcode(
    gcode: str,
    port: str,
    *,
    baud: int | None = None,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> ConnectionInfo:
    global _LAST_CONNECTION

    lines = parse_gcode_lines(gcode)
    if not lines:
        raise ValueError("G-code is empty")

    if baud:
        connection = connect_printer(port, baud)
    elif _LAST_CONNECTION and _LAST_CONNECTION.port == port:
        connection = _LAST_CONNECTION
    else:
        connection = autodetect_connection(port)

    with _open_serial(connection.port, connection.baud) as ser:
        _reset_ch340(ser)
        _handshake(ser)

        for index, line in enumerate(lines, start=1):
            if cancel_event and cancel_event.is_set():
                raise InterruptedError("Send cancelled")

            ser.write(f"{line}\n".encode("ascii"))
            _wait_for_ok(ser, timeout=120.0)

            if on_progress:
                on_progress(index, len(lines), line)

    _LAST_CONNECTION = connection
    return connection


def get_send_state() -> SendState:
    with _JOB.lock:
        return SendState(
            status=_JOB.state.status,
            total_lines=_JOB.state.total_lines,
            sent_lines=_JOB.state.sent_lines,
            current_line=_JOB.state.current_line,
            message=_JOB.state.message,
            port=_JOB.state.port,
            baud=_JOB.state.baud,
        )


def is_send_active() -> bool:
    with _JOB.lock:
        return _JOB.state.status == "sending"


def cancel_send() -> bool:
    with _JOB.lock:
        if _JOB.state.status != "sending":
            return False
        _JOB.cancel.set()
        return True


def start_send_async(gcode: str, port: str, baud: int | None = None) -> None:
    with _JOB.lock:
        if _JOB.state.status == "sending":
            raise RuntimeError("A print is already being sent to the printer")
        _JOB.cancel.clear()
        _JOB.state = SendState(
            status="sending",
            total_lines=len(parse_gcode_lines(gcode)),
            sent_lines=0,
            port=port,
            baud=baud or 0,
            message="Connecting (OctoPrint-style autodetect)…",
        )

        def _run() -> None:
            def progress(sent: int, total: int, line: str) -> None:
                with _JOB.lock:
                    _JOB.state.sent_lines = sent
                    _JOB.state.total_lines = total
                    _JOB.state.current_line = line
                    _JOB.state.message = f"Sending line {sent}/{total}"

            try:
                connection = send_gcode(
                    gcode,
                    port,
                    baud=baud if baud else None,
                    cancel_event=_JOB.cancel,
                    on_progress=progress,
                )
                with _JOB.lock:
                    _JOB.state.status = "done"
                    _JOB.state.baud = connection.baud
                    _JOB.state.message = (
                        f"Finished at {connection.baud} baud"
                        + (f" — {connection.firmware}" if connection.firmware else "")
                    )
            except InterruptedError:
                with _JOB.lock:
                    _JOB.state.status = "cancelled"
                    _JOB.state.message = "Send cancelled"
            except Exception as exc:  # noqa: BLE001
                with _JOB.lock:
                    _JOB.state.status = "error"
                    _JOB.state.message = str(exc)

        _JOB.thread = threading.Thread(target=_run, daemon=True)
        _JOB.thread.start()
