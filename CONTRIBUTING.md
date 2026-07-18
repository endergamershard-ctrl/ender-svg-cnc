# Contributing

Thanks for helping improve Creality SVG CNC.

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python scripts/fetch_svg2gcode.py
pytest
python start-web.py --no-browser
```

## Guidelines

- Keep the default server bound to `127.0.0.1`.
- Do not commit `settings/user-pen.json`, generated `.gcode` (except `examples/`), or `.venv/`.
- Prefer stdlib + declared dependencies; avoid new heavy frameworks unless discussed.
- Add or update tests for conversion, settings, API, and serial behavior.
- Never add automated tests that send motion commands to a physical printer.

## Pull requests

1. Fork and create a feature branch.
2. Run `pytest` locally.
3. Update docs when behavior or install steps change.
4. Open a PR against `main`.

## Releases

1. Bump `version` in `pyproject.toml` and `lib/paths.py` (`VERSION`).
2. Tag `vX.Y.Z` and push the tag.
3. GitHub Actions builds Linux/Windows standalone ZIPs and publishes a release.
