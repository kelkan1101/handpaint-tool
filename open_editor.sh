#!/usr/bin/env bash
# Open the HandPaint editor in your browser (http://127.0.0.1:8765). Ctrl+C to stop.
exec bash "$(cd "$(dirname "$0")" && pwd)/hp" serve --open
