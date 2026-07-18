#!/usr/bin/env python3
"""Download and verify the pinned svg2gcode binaries for the current platform."""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "bin"

SVG2GCODE_VERSION = "cli-v0.0.14"
BASE_URL = f"https://github.com/sameer/svg2gcode/releases/download/{SVG2GCODE_VERSION}"

ARCHIVES = {
    "linux": {
        "archive": "svg2gcode_cli-v0.0.14_x86_64-unknown-linux-musl.zip",
        "sha256": "438b87dc2dc5b2785a70b2ef974448ce08cfe3d27a8a1a3d0f540e98031d9daa",
        "member": "svg2gcode",
        "output": "svg2gcode",
        "binary_sha256": "483ab6ebfb9e75ff406dbd7fa31d2aa4f74d3586ebb724ce6d924ab49a7aa3c1",
    },
    "windows": {
        "archive": "svg2gcode_cli-v0.0.14_x86_64-pc-windows-gnu.zip",
        "sha256": "8436524dd9c971d48d3a12ff17e80ed68981dd15948ce30ac1d3710ca592294a",
        "member": "svg2gcode.exe",
        "output": "svg2gcode.exe",
        "binary_sha256": "a48a24208764e5d334f9d4ce93791022d583cb1023be5dc5fd57fe7cd2510e37",
    },
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310
        return response.read()


def fetch_one(platform: str, *, force: bool = False) -> Path:
    meta = ARCHIVES[platform]
    output = BIN_DIR / meta["output"]
    if output.is_file() and not force:
        digest = sha256_bytes(output.read_bytes())
        if digest == meta["binary_sha256"]:
            print(f"Already present: {output}")
            return output

    url = f"{BASE_URL}/{meta['archive']}"
    print(f"Downloading {url}")
    archive_data = download(url)
    digest = sha256_bytes(archive_data)
    if digest != meta["sha256"]:
        raise RuntimeError(
            f"Archive checksum mismatch for {meta['archive']}: got {digest}"
        )

    with zipfile.ZipFile(io.BytesIO(archive_data)) as archive:
        binary = archive.read(meta["member"])

    binary_digest = sha256_bytes(binary)
    if binary_digest != meta["binary_sha256"]:
        raise RuntimeError(
            f"Binary checksum mismatch for {meta['output']}: got {binary_digest}"
        )

    BIN_DIR.mkdir(parents=True, exist_ok=True)
    output.write_bytes(binary)
    output.chmod(0o755)
    print(f"Wrote {output}")
    return output


def detect_platform() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    raise RuntimeError(f"Unsupported platform for bundled svg2gcode: {sys.platform}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--platform",
        choices=("linux", "windows", "all", "auto"),
        default="auto",
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    platforms = (
        list(ARCHIVES)
        if args.platform == "all"
        else [detect_platform() if args.platform == "auto" else args.platform]
    )
    for platform in platforms:
        fetch_one(platform, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
