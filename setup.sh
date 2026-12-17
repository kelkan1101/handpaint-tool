#!/usr/bin/env bash
# One-time setup of the HandPaint Python (Linux, macOS): Blender 4.2 as a Python module (the
# official bpy wheel from the Blender Foundation on PyPI), plus numpy, Pillow, scipy, jsonschema.
# Needs Python 3.11. Installs into .venv next to this file (or HP_VENV if set). About 400 MB.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${HP_VENV:-$HERE/.venv}"
PY311="$(command -v python3.11 || true)"
if [ -z "$PY311" ]; then echo "Python 3.11 is needed (bpy 4.2 only supports 3.11)"; exit 1; fi
"$PY311" -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install "bpy==4.2.0" numpy pillow scipy jsonschema
"$VENV/bin/python" -c "import bpy; print('Blender', bpy.app.version_string, 'ready')"
