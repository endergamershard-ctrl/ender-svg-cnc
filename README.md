# Creality SVG CNC

Convert SVG drawings (or traced images) into single-layer pen-plotter G-code for Creality printers, preview the toolpath on a virtual bed, and stream jobs over USB.

Built for pen mounts on printers such as the Ender 3 V3 SE. Creality Print cannot slice SVG files directly — this tool writes `.gcode` you can copy to an SD card or send over USB.

**License:** MIT · **Version:** 0.1.0 · **Platforms:** Linux x86_64 and Windows x86_64

## Features

- Web UI for upload, settings, bed layout, and G-code download
- SVG conversion plus raster image tracing (PNG/JPEG/GIF/WebP…)
- Creality printer profiles (Ender / CR / K / Sermoon bed sizes)
- Pen offset compensation, Z-hop, hatch fills, auto-fit to bed
- Scale / rotate / mirror / translate layout controls
- 3D bed preview with travel moves and time estimate
- USB send with OctoPrint-style baud autodetect (Marlin)
- CLI tools for conversion, calibration, and streaming
- Source installers and standalone release builds for Linux and Windows

## Quick start

### Option A — source installer (recommended for development)

#### Linux

```bash
git clone https://github.com/endergamershard-ctrl/ender-svg-cnc.git
cd ender-svg-cnc
chmod +x install.sh
./install.sh
ender-svg-cnc
```

Open **http://127.0.0.1:8765**.

#### Windows (PowerShell)

```powershell
git clone https://github.com/endergamershard-ctrl/ender-svg-cnc.git
cd ender-svg-cnc
Set-ExecutionPolicy -Scope Process Bypass
.\install.ps1
~\bin\ender-svg-cnc.cmd
```

Requirements: **Python 3.10+** and a network connection for the first install (pip + pinned `svg2gcode` download).

### Option B — standalone release ZIP

1. Download the latest Linux or Windows ZIP from [Releases](https://github.com/endergamershard-ctrl/ender-svg-cnc/releases).
2. Extract it.
3. Run `ender-svg-cnc` (Linux) or `ender-svg-cnc.exe` (Windows).
4. The browser opens the local UI automatically.

No Python install is required for standalone builds.

### Manual / developer setup

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python scripts/fetch_svg2gcode.py  # downloads the matching OS binary
python start-web.py
pytest
```

## Web UI workflow

1. Pick your Creality printer profile.
2. Drop an SVG **or** image (images are traced to paths).
3. Adjust pen offset, Z heights, speeds, hatch fill, and layout.
4. Preview on the bed (Top / Front / Iso).
5. **Generate G-code** → download, or **Send to printer** over USB.

**Save as default** stores settings in your user config directory (not inside the install folder):

| OS | Config location |
|----|-----------------|
| Linux | `~/.config/ender-svg-cnc/user-pen.json` |
| Windows | `%APPDATA%\ender-svg-cnc\user-pen.json` |
| Override | set `ENDER_SVG_CNC_CONFIG` |

## USB send (no SD card)

### Linux

1. Use a **data** USB cable (not charge-only).
2. Plug in the printer — typically `/dev/ttyUSB0` or `/dev/serial/by-id/...`.
3. Grant serial access, then log out and back in:

```bash
sudo usermod -aG dialout,uucp $USER
./send-gcode.py --list-ports
```

### Windows

1. Use a data USB cable.
2. Install the **CH340** or **CP210x** driver if Device Manager shows an unknown device.
3. Confirm a `COM` port appears, then:

```powershell
python send-gcode.py --list-ports
python send-gcode.py examples\test.gcode --port COM3
```

Baud **0 / Auto** tries common rates (115200, 150000, …). Stock Creality firmware is usually **115200**; many OctoPrint community builds use **150000**.

Keep the PC awake until the job finishes. Cancel from the web UI if needed.

```bash
# Test connection
./send-gcode.py --test-connection --port /dev/ttyUSB0   # Linux
python send-gcode.py --test-connection --port COM3      # Windows
```

## Command line

```bash
# Convert
./svg2cnc.py examples/test.svg -o examples/test.gcode

# Overrides
./svg2cnc.py drawing.svg -o out.gcode --z-hop 3 --work-z 0.15 --pen-offset 18,-12

# Calibration G-code + offset math
./calibrate-offset.py -o calibration-offset.gcode
./calibrate-offset.py --measure 110 110 128 98 --write-settings
```

Offset definition: **pen position = nozzle position + offset**.

## Settings reference

Default profile: [`settings/ender3-v3-se-pen.default.json`](settings/ender3-v3-se-pen.default.json)

| Setting | Description |
|---------|-------------|
| `pen.offset_x_mm`, `pen.offset_y_mm` | Pen tip offset from nozzle |
| `pen.work_z_mm` | Z height while drawing |
| `pen.travel_z_mm` | Safe Z height |
| `pen.z_hop_mm` | Lift above `work_z` between paths |
| `motion.draw_feedrate_mm_min` | Drawing speed |
| `motion.travel_feedrate_mm_min` | Travel speed for estimates / parks |
| `motion.z_feedrate_mm_min` | Z move speed |
| `svg.tolerance_mm` | Curve flattening tolerance |
| `svg.fill_hatch` | Replace fills with hatch lines |
| `machine.margin_mm` | Bed safety inset |
| `gcode.present_at_end` | Park at front when finished |
| `gcode.calibration_at_start` | Tap bed center before drawing |

Z-hop behavior:

- **Tool down:** `work_z_mm`
- **Tool up:** `max(work_z + z_hop, travel_z)`

## SVG preparation (Inkscape)

1. Set document size in mm (fit within bed minus margin).
2. **Path → Object to Path** for shapes/text.
3. **Path → Stroke to Path** when needed.
4. Stroked paths plot most reliably; enable hatch fill for solid areas.

## Safety

- Start G-code disables heaters/fan (`M104 S0`, `M140 S0`, `M107`).
- Circular arcs (G2/G3) are disabled for stock Marlin compatibility.
- Calibrate `work_z_mm` with a paper test before full drawings.
- Dry-run first with a high `work_z_mm` so the pen does not dig in.
- Binding the server to `0.0.0.0` (`CNC_HOST`) exposes unauthenticated convert/send APIs on your LAN — keep the default `127.0.0.1` unless you trust the network.

## Project layout

```
start-web.py              Launch local web UI (+ browser)
svg2cnc.py                Converter CLI
send-gcode.py             USB G-code streamer
calibrate-offset.py       Pen offset helper
install.sh / install.ps1  Source installers
lib/                      Conversion, serial, settings, preview
web/                      HTTP server + static UI (offline Three.js)
bin/                      Bundled svg2gcode Linux/Windows binaries
settings/                 Default + Creality profiles
examples/                 Sample SVG / G-code
tests/                    Automated test suite
scripts/fetch_svg2gcode.py  Download/verify pinned converter
```

## Standalone builds (maintainers)

```bash
pip install -e ".[dev]"
python scripts/fetch_svg2gcode.py --platform all
pyinstaller ender-svg-cnc.spec --noconfirm --clean
# Output: dist/ender-svg-cnc/
```

GitHub Actions builds Linux and Windows ZIPs on version tags (`v*`).

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `svg2gcode binary not found` | Run `python scripts/fetch_svg2gcode.py` or `./install.sh` / `.\install.ps1` |
| Permission denied on `/dev/ttyUSB*` | Add user to `dialout,uucp`, re-login |
| No COM port on Windows | Install CH340/CP210x driver; close Creality Print |
| Port busy | Close other serial apps; unplug/replug USB |
| Out of bed bounds | Enable auto-fit, reduce scale, or allow out-of-bounds for dry runs |
| Preview blank | Upload SVG/image first; confirm WebGL is enabled |
| Port already in use | App tries the next free port, or set `CNC_PORT` |

## Uninstall / update

**Source install:** delete the cloned folder and optional `~/.local/bin/ender-svg-cnc` (Linux) or `%USERPROFILE%\bin\ender-svg-cnc.cmd` (Windows). User settings remain in the config directory above.

**Standalone:** delete the extracted folder. Settings persist in the user config directory.

**Update:** `git pull` then re-run the installer, or download a newer release ZIP.

## Manual printer checklist

Automated tests mock serial I/O and **never** move a real machine. Before a first plot:

1. Home the printer from its menu once.
2. Use **Test connection** in the UI (handshake only).
3. Run calibration G-code with a safe high `work_z`.
4. Send `examples/test.gcode` with the pen raised, then lower `work_z`.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Third-party licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Acknowledgments

- [svg2gcode](https://github.com/sameer/svg2gcode) for vector-to-G-code conversion
- [pyserial](https://github.com/pyserial/pyserial) for USB serial
- [ImageTracer.js](https://github.com/jankovicsandras/imagetracerjs) for image tracing
- [three.js](https://github.com/mrdoob/three.js) for the 3D preview
