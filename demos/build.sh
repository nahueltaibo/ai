#!/usr/bin/env bash
# Builds every skill video for the site into demos/out/: <skill>.mp4, .vtt and .jpg (poster).
#   bash demos/build.sh [skill ...]
# Needs node with Playwright, and the pr-demo skill's tools (this runs its setup.sh).
# Pages load Mermaid from jsDelivr; set MERMAID_JS to a local mermaid.min.js to build offline.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEMO="$HERE/../skills/pr-demo"
PY="$(bash "$DEMO/setup.sh" | sed -n 's/^READY: //p')"
[ -n "$PY" ] || { echo "pr-demo setup failed" >&2; exit 1; }
mkdir -p "$HERE/out"
skills=("$@")
if [ ${#skills[@]} -eq 0 ]; then
  for sb in "$HERE"/*/storyboard.json; do skills+=("$(basename "$(dirname "$sb")")"); done
fi
# pr-demo shows the grocery-savings player page and poster, so it goes last.
ordered=()
for s in "${skills[@]}"; do [ "$s" = pr-demo ] || ordered+=("$s"); done
for s in "${skills[@]}"; do [ "$s" = pr-demo ] && ordered+=("$s"); done
for skill in "${ordered[@]}"; do
  node "$HERE/build.cjs" "$skill"
  "$PY" "$DEMO/make_demo.py" "$HERE/$skill/storyboard.json" --out "$HERE/out/$skill"
  cp "$HERE/out/$skill/demo.mp4" "$HERE/out/$skill.mp4"
  cp "$HERE/out/$skill/demo.vtt" "$HERE/out/$skill.vtt"
  # The title card is the poster.
  ffmpeg -y -v error -ss 1 -i "$HERE/out/$skill/demo.mp4" -frames:v 1 -vf scale=1280:-1 -q:v 4 "$HERE/out/$skill.jpg"
  # Stills the site shows in its before/after, if the demo made any.
  for f in before after; do
    if [ -f "$HERE/$skill/slides/$f.png" ]; then cp "$HERE/$skill/slides/$f.png" "$HERE/out/$skill-$f.png"; fi
  done
done
