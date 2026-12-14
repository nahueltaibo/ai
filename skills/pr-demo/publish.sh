#!/usr/bin/env bash
# Publish a pr-demo video and link it at the top of the PR body.
#   bash publish.sh --show                  print the destination in effect and where it was set
#   bash publish.sh --set DEST [--global]   remember DEST for this repo, or for every repo with --global
#   bash publish.sh --pr N [--out DIR]      publish DIR/demo.mp4 (default ./out) and update PR N
#
# DEST is one of:
#   pr-attachment      upload with `gh pr edit --attach`; the video plays inline in the PR (gh 2.99+)
#   release            upload to the repo's `qa-demos` prerelease and link it
#   local:<folder>     copy demo.mp4, demo.vtt and index.html to <folder>/pr-<N>/; the PR is not touched
#   command:<cmd>      run <cmd> <video>; its last output line is the URL to link (S3, R2, Drive, ...)
#
# Lookup order: $PR_DEMO_DEST, then git config pr-demo.destination (this repo, then global).
# With nothing set, --show and --pr print NEEDS_DESTINATION and exit 3.
# pr-attachment keeps videos under pr-demo.maxmb MB (git config, or $PR_DEMO_MAX_MB; default 10, the
# GitHub Free limit; 100 on paid plans), re-encoding to 720p if needed, else it falls back to release.
# Output lines the agent reads: PUBLISHED: <dest> <url or path>, NOTE: <text>, NEEDS_DESTINATION, ERROR: <text>.
set -uo pipefail

die() { echo "ERROR: $*"; exit 1; }
valid_dest() { case "$1" in pr-attachment|release|local:?*|command:?*) return 0;; *) return 1;; esac; }

resolve() {
  if [ -n "${PR_DEMO_DEST:-}" ]; then DEST="$PR_DEMO_DEST"; FROM="PR_DEMO_DEST"; return; fi
  DEST="$(git config --local --get pr-demo.destination 2>/dev/null)"; FROM="this repo (git config)"
  [ -n "$DEST" ] && return
  DEST="$(git config --global --get pr-demo.destination 2>/dev/null)"; FROM="global (git config --global)"
}

needs_destination() {
  cat <<'EOF'
NEEDS_DESTINATION
Ask the user where demo videos should go, then save it with: bash publish.sh --set DEST [--global]
  pr-attachment    (recommended) plays inline in the PR; only people who can see the repo can watch it
  release          download link on the repo's qa-demos prerelease; no size limit worth worrying about
  local:<folder>   keep videos on this machine; reviewers can't see them
  command:<cmd>    your own uploader (S3, R2, Drive...); it gets the video path and prints a URL
Also ask: just this repo, or every repo (--global)?
EOF
  exit 3
}

mode=""; PR=""; OUT="out"; GLOBAL=0; SETVAL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --show) mode="show" ;;
    --set) mode="set"; SETVAL="${2:-}"; shift ;;
    --global) GLOBAL=1 ;;
    --pr) mode="pr"; PR="${2:-}"; shift ;;
    --out) OUT="${2:-}"; shift ;;
    *) die "unknown argument: $1 (see the top of publish.sh)" ;;
  esac
  shift
done

case "$mode" in
  show)
    resolve; [ -n "$DEST" ] || needs_destination
    echo "DESTINATION: $DEST (from $FROM)"; exit 0 ;;
  set)
    valid_dest "$SETVAL" || die "DEST must be pr-attachment, release, local:<folder> or command:<cmd>"
    if [ $GLOBAL = 1 ]; then git config --global pr-demo.destination "$SETVAL" || die "git config failed"
    else git rev-parse --git-dir >/dev/null 2>&1 || die "not in a git repo; use --global"
         git config --local pr-demo.destination "$SETVAL" || die "git config failed"; fi
    echo "SAVED: $SETVAL ($([ $GLOBAL = 1 ] && echo 'every repo' || echo 'this repo'))"; exit 0 ;;
  pr) ;;
  *) die "use --show, --set DEST [--global] or --pr N [--out DIR]" ;;
esac

[[ "$PR" =~ ^[0-9]+$ ]] || die "--pr needs a PR number"
VIDEO="$OUT/demo.mp4"; [ -f "$VIDEO" ] || die "$VIDEO not found; run make_demo.py first"
resolve; [ -n "$DEST" ] || needs_destination
valid_dest "$DEST" || die "pr-demo.destination '$DEST' is not valid; fix it with --set"
OUT="$(cd "$OUT" && pwd)"; VIDEO="$OUT/demo.mp4"

# Everything after this talks to GitHub except local:, which needs nothing from it.
if [ "${DEST%%:*}" = local ]; then
  dir="${DEST#local:}"; dir="${dir/#\~/$HOME}/pr-$PR"
  mkdir -p "$dir" || die "can't create $dir"
  cp "$VIDEO" "$dir/"; for f in demo.vtt index.html; do [ -f "$OUT/$f" ] && cp "$OUT/$f" "$dir/"; done
  echo "PUBLISHED: local $dir/demo.mp4"; exit 0
fi

command -v gh >/dev/null || die "gh (GitHub CLI) is not installed"
REPO="$(gh repo view --json nameWithOwner -q .nameWithOwner 2>/dev/null)" || die "run this inside the PR's repo (gh repo view failed)"

mb() { echo $(( ($(wc -c < "$1") + 999999) / 1000000 )); }
secs() { ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$1" 2>/dev/null | cut -d. -f1; }
gh_ok() { local v; v="$(gh --version | head -1 | awk '{print $3}')"; [ "$(printf '%s\n2.99.0\n' "$v" | sort -V | head -1)" = 2.99.0 ]; }

release_upload() {
  local name="pr-$PR-demo.mp4"
  gh release view qa-demos -R "$REPO" >/dev/null 2>&1 ||
    gh release create qa-demos -R "$REPO" --prerelease --title "QA demo videos" --notes "PR demo videos. Safe to delete." >/dev/null ||
    die "could not create the qa-demos release"
  cp "$1" "$WORK/$name"
  gh release upload qa-demos "$WORK/$name" -R "$REPO" --clobber >/dev/null || die "release upload failed"
  URL="https://github.com/$REPO/releases/download/qa-demos/$name"
}

# Writes the new PR body: a marked demo block on top, then the old body without any earlier block.
write_body() {  # $1 = markdown line for the video
  local s length=""; s="$(secs "$VIDEO")"
  [ -n "$s" ] && length=" ($( [ "$s" -ge 60 ] && echo "$((s / 60)) min $((s % 60)) s" || echo "$s s"), narrated)"
  gh pr view "$PR" -R "$REPO" --json body -q .body > "$WORK/old.md" || die "can't read PR $PR"
  {
    echo "<!-- pr-demo -->"
    echo "**Demo**$length"
    echo; echo "$1"; echo
    if [ -f "$OUT/demo.vtt" ]; then
      echo "<details><summary>Transcript</summary>"; echo
      grep -v -e '^WEBVTT' -e '-->' -e '^[[:space:]]*$' "$OUT/demo.vtt" | sed 's/$/  /'
      echo; echo "</details>"
    fi
    echo "<!-- /pr-demo -->"; echo
    awk '/^<!-- pr-demo -->/{skip=1} !skip{print} /^<!-- \/pr-demo -->/{skip=0; next}' "$WORK/old.md" |
      sed '/./,$!d'
  } > "$WORK/body.md"
}

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT

case "$DEST" in
  pr-attachment)
    if ! gh_ok; then
      echo "NOTE: gh $(gh --version | head -1 | awk '{print $3}') can't attach files (needs 2.99+; winget upgrade GitHub.cli, brew upgrade gh). Used the release instead."
      DEST=release
    else
      max="${PR_DEMO_MAX_MB:-$(git config --get pr-demo.maxmb 2>/dev/null)}"; max="${max:-10}"
      name="pr-$PR-demo.mp4"; cp "$VIDEO" "$WORK/$name"
      for crf in 28 33; do
        [ "$(mb "$WORK/$name")" -le "$max" ] && break
        ffmpeg -y -v error -i "$VIDEO" -vf scale=-2:720 -c:v libx264 -preset slow -crf $crf -pix_fmt yuv420p \
          -c:a aac -b:a 64k -movflags +faststart "$WORK/$name" || die "re-encode failed"
      done
      if [ "$(mb "$WORK/$name")" -gt "$max" ]; then
        echo "NOTE: video is $(mb "$WORK/$name") MB even at 720p, over the $max MB attachment limit. Used the release instead."
        DEST=release
      else
        write_body "![]($name)"
        # gh swaps the bare file name in the body for the uploaded URL, so run it where the file is.
        ( cd "$WORK" && gh pr edit "$PR" -R "$REPO" --body-file body.md --attach "$name" >/dev/null ) || die "gh pr edit --attach failed"
        echo "PUBLISHED: pr-attachment https://github.com/$REPO/pull/$PR"; exit 0
      fi
    fi ;;
esac

case "$DEST" in
  release) release_upload "$VIDEO" ;;
  command:*)
    URL="$(PR_DEMO_PR="$PR" PR_DEMO_REPO="$REPO" bash -c "${DEST#command:} \"\$1\"" _ "$VIDEO" | grep -v '^[[:space:]]*$' | tail -1)"
    [[ "$URL" =~ ^https?:// ]] || die "the command didn't print a URL as its last line" ;;
esac
write_body "[Watch the demo video]($URL)"
gh pr edit "$PR" -R "$REPO" --body-file "$WORK/body.md" >/dev/null || die "gh pr edit failed"
echo "PUBLISHED: ${DEST%%:*} $URL"
