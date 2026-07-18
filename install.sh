#!/usr/bin/env bash
# Linux installer for Creality SVG CNC (source install into .venv)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="${VENV_DIR:-$ROOT/.venv}"
BIN_LINK_DIR="${BIN_LINK_DIR:-$HOME/.local/bin}"

echo "Creality SVG CNC — Linux installer"
echo "Project: $ROOT"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Error: Python 3.10+ is required ($PYTHON_BIN not found)." >&2
  exit 1
fi

PY_VERSION="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
"$PYTHON_BIN" - <<'PY'
import sys
if sys.version_info < (3, 10):
    raise SystemExit(f"Python 3.10+ required, found {sys.version.split()[0]}")
PY

echo "Using Python $PY_VERSION"

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating virtual environment at $VENV_DIR"
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"

echo "Ensuring svg2gcode binary…"
python scripts/fetch_svg2gcode.py --platform linux
chmod +x bin/svg2gcode

mkdir -p "$BIN_LINK_DIR"
cat > "$BIN_LINK_DIR/ender-svg-cnc" <<EOF
#!/usr/bin/env bash
exec "$VENV_DIR/bin/python" "$ROOT/start-web.py" "\$@"
EOF
cat > "$BIN_LINK_DIR/svg2cnc" <<EOF
#!/usr/bin/env bash
exec "$VENV_DIR/bin/python" "$ROOT/svg2cnc.py" "\$@"
EOF
cat > "$BIN_LINK_DIR/send-gcode" <<EOF
#!/usr/bin/env bash
exec "$VENV_DIR/bin/python" "$ROOT/send-gcode.py" "\$@"
EOF
chmod +x "$BIN_LINK_DIR/ender-svg-cnc" "$BIN_LINK_DIR/svg2cnc" "$BIN_LINK_DIR/send-gcode"

echo
echo "Install complete."
echo "Launch the web UI with:"
echo "  ender-svg-cnc"
echo "or:"
echo "  $VENV_DIR/bin/python $ROOT/start-web.py"
echo
echo "If 'ender-svg-cnc' is not found, add $BIN_LINK_DIR to your PATH."
echo
echo "USB tip: add your user to dialout/uucp, then log out/in:"
echo "  sudo usermod -aG dialout,uucp \"\$USER\""
