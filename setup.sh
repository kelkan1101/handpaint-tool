#!/usr/bin/env bash
# HandPaint setup (Linux, macOS). Needs Python 3.11 (bpy 4.2 only supports 3.11).
# Blender 4.2 as a Python module and numpy, Pillow, scipy, jsonschema go into ONE shared environment
# outside this folder: ${XDG_DATA_HOME:-~/.local/share}/handpaint/venv-py311-bpy42 (or HP_VENV).
# A new HandPaint version reuses it: this script only checks it and installs what is missing.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="$HERE" PYTHONUTF8=1
VENV="${HP_VENV:-${XDG_DATA_HOME:-$HOME/.local/share}/handpaint/venv-py311-bpy42}"
VPY="$VENV/bin/python"
echo "HandPaint environment: $VENV"
if [ ! -x "$VPY" ]; then
  PY311="$(command -v python3.11 || true)"
  if [ -z "$PY311" ]; then echo "Python 3.11 is needed (bpy 4.2 only supports 3.11)"; exit 1; fi
  OLD="$("$PY311" -m handpaint.envcheck --find-old 2>/dev/null || true)"
  if [ -n "$OLD" ]; then
    read -r -t 20 -p "Reuse $OLD (moved to $VENV)? [Y/n] " ans || ans=Y
    if [ "${ans:-Y}" != "n" ] && [ "${ans:-Y}" != "N" ]; then
      mkdir -p "$(dirname "$VENV")" && mv "$OLD" "$VENV" || true
    fi
  fi
  [ -x "$VPY" ] || { mkdir -p "$(dirname "$VENV")"; "$PY311" -m venv "$VENV"; }
fi
MISSING="$("$VPY" -m handpaint.envcheck --missing)"
if [ -n "$MISSING" ]; then
  echo "Installing:" $MISSING
  "$VPY" -m pip install --upgrade pip
  # shellcheck disable=SC2086
  "$VPY" -m pip install $MISSING
else
  echo "All packages present, nothing to download."
fi
"$VPY" -m handpaint.envcheck --deep
