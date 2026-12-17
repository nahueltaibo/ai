#!/usr/bin/env bash
# Install (or remove with --remove) a daily deal check in your user crontab.
# Usage: scripts/install_daily.sh [HH:MM]   default 08:30
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
GH="${GROCERY_HOME:-$HOME/Grocery}"
TAG="# grocery-savings daily deals"
if [[ "${1:-}" == "--remove" ]]; then
  crontab -l 2>/dev/null | grep -v "$TAG" | crontab -
  echo "Removed daily deal check."; exit 0
fi
TIME="${1:-08:30}"; H="${TIME%%:*}"; M="${TIME##*:}"
LINE="$((10#$M)) $((10#$H)) * * * GROCERY_HOME=\"$GH\" /usr/bin/env python3 \"$DIR/gs.py\" deals check --email >> \"$GH/deals.log\" 2>&1 $TAG"
( crontab -l 2>/dev/null | grep -v "$TAG"; echo "$LINE" ) | crontab -
echo "Daily deal check at $TIME. Log: $GH/deals.log"
