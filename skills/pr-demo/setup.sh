#!/usr/bin/env bash
# One-time setup for pr-demo: a venv in ~/.cache/pr-demo/venv and the Kokoro model (~350 MB).
#   bash setup.sh --check   reports what is missing, installs nothing (fast)
#   bash setup.sh           installs whatever is missing
# Both end with "READY: <venv python>" when everything is in place, or "MISSING: ..." lines and exit 1.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${DEMO_VENV:-$HOME/.cache/pr-demo/venv}"
MODEL="${KOKORO_DIR:-$HOME/.cache/kokoro}"
CHECK=0; [ "${1:-}" = "--check" ] && CHECK=1

venv_py() { for p in "$VENV/bin/python" "$VENV/Scripts/python.exe"; do [ -x "$p" ] && { echo "$p"; return; }; done; }
# On Windows, python3 can be the Microsoft Store stub, so use the first candidate that actually runs 3.10+.
base_py() {
  for c in python3 python py; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then echo "$c"; return; fi
  done
}
deps_ok() { "$1" -c 'import kokoro_onnx, soundfile, PIL' >/dev/null 2>&1; }
model_ok() { [ -f "$MODEL/kokoro-v1.0.onnx" ] && [ -f "$MODEL/voices-v1.0.bin" ]; }

missing=()
command -v ffmpeg >/dev/null || missing+=("ffmpeg (Windows: winget install Gyan.FFmpeg, macOS: brew install ffmpeg, Linux: apt install ffmpeg)")
PY="$(venv_py)"
if [ -z "$PY" ] && [ -z "$(base_py)" ]; then
  missing+=("Python 3.10+ (Windows: winget install Python.Python.3.12, macOS: brew install python, Linux: apt install python3 python3-venv)")
fi
if [ ${#missing[@]} -gt 0 ]; then
  printf 'MISSING: %s\n' "${missing[@]}"; echo "Install the above, then run setup again."; exit 1
fi

if [ $CHECK = 1 ]; then
  [ -n "$PY" ] || missing+=("venv at $VENV")
  [ -n "$PY" ] && ! deps_ok "$PY" && missing+=("Python packages in $VENV")
  model_ok || missing+=("Kokoro model in $MODEL (~350 MB download)")
  if [ ${#missing[@]} -gt 0 ]; then printf 'MISSING: %s\n' "${missing[@]}"; echo "Run: bash \"$HERE/setup.sh\""; exit 1; fi
  echo "READY: $PY"; exit 0
fi

set -e
if [ -z "$PY" ]; then "$(base_py)" -m venv "$VENV"; PY="$(venv_py)"; fi
deps_ok "$PY" || "$PY" -m pip install -q --disable-pip-version-check -r "$HERE/requirements.txt"
model_ok || "$PY" -c "import sys; sys.path.insert(0, sys.argv[1]); import make_demo; make_demo.model_dir()" "$HERE"
echo "READY: $PY"
