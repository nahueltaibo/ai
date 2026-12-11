#!/usr/bin/env bash
# Installs the demo-video tools into ~/.cache/pr-demo/venv and fetches the Kokoro model (~350 MB).
set -euo pipefail
VENV="${DEMO_VENV:-$HOME/.cache/pr-demo/venv}"
command -v ffmpeg >/dev/null || { echo "Install ffmpeg first (apt install ffmpeg / winget install Gyan.FFmpeg)"; exit 1; }
if [ ! -x "$VENV/bin/python" ] && [ ! -x "$VENV/Scripts/python.exe" ]; then
  # On Windows, python3 can be the Microsoft Store stub, so use the first candidate that actually runs.
  BASE=""
  for c in python3 python py; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then BASE="$c"; break; fi
  done
  [ -n "$BASE" ] || { echo "Install Python 3.10+ first (python3, python or py must run it)"; exit 1; }
  "$BASE" -m venv "$VENV"
fi
PY="$VENV/bin/python"; [ -x "$PY" ] || PY="$VENV/Scripts/python.exe"
"$PY" -m pip install -q -r "$(dirname "$0")/requirements.txt"
"$PY" -c "import sys; sys.path.insert(0, '$(dirname "$0")'); import make_demo; print('Kokoro model in', make_demo.model_dir())"
echo "Run: $PY $(dirname "$0")/make_demo.py <storyboard.json>"
