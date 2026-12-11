---
name: pr-demo
description: Use when opening or updating a pull request that changes anything a user can see or hear, in any repo, to record a short narrated demo video and link it in the PR.
---

# PR demo video

Every PR that changes something visible gets a short narrated video (30 to 90 s) linked near the top of its body. Make it while you test. Skip it only for changes with nothing to show (pure refactors, CI, docs) and say so in the PR.

## Tool

`make_demo.py` and `setup.sh` sit next to this SKILL.md. Set `DEMO` to the folder this SKILL.md was loaded from:

- Claude Code plugin: `DEMO="${CLAUDE_PLUGIN_ROOT}/skills/pr-demo"`
- Copilot (CLI plugin, `gh skill install`, or `~/.copilot/skills`): the skill's own folder, e.g. `DEMO=~/.copilot/skills/pr-demo`
- If you can't find the folder (or the scripts aren't in it): `git clone --depth 1 https://github.com/nahueltaibo/ai ~/.cache/taibo-ai 2>/dev/null || git -C ~/.cache/taibo-ai pull -q; DEMO=~/.cache/taibo-ai/skills/pr-demo`

Before anything else, check that the tools are ready (fast, installs nothing). On Windows, run it with Git Bash's `bash`, also from PowerShell:

```bash
bash "$DEMO/setup.sh" --check
```

- `READY: <path>`: set `PY` to that path (the venv python; on Windows it ends in `Scripts/python.exe`) and go on.
- `MISSING:` with only the venv, packages or model: tell the user pr-demo needs a one-time setup (a Python venv plus a ~350 MB voice model, about a minute), then run `bash "$DEMO/setup.sh"` yourself. Use the `READY:` path it prints as `PY`.
- `MISSING:` with ffmpeg or Python 3.10+: tell the user exactly which ones are missing, using the install command the script prints. Offer to run it; installing system software needs their OK. Then run setup again.

Never ask the user to run setup themselves. The model goes to `~/.cache/kokoro`; set `KOKORO_DIR` to reuse one you already have.

## 1. Record while testing

Record on the device itself; computer-use screenshots never reach disk. Keep captures out of git (`.qa-capture/` in `.git/info/exclude`).

- Windows: `ffmpeg -f gdigrab -framerate 15 -offset_x X -offset_y Y -video_size WxH -i desktop -c:v libx264 -preset ultrafast -crf 20 -pix_fmt yuv420p -t SECS rec.mkv`. GPU-drawn windows record white with `-i title=...`, so grab the screen rectangle and don't move the window. Use `.mkv` so a killed recording still plays. From a cloud thread, start it in a Remote Control session, drive the app with computer use, stop the session, then copy the file with the folder tools. Computer use hides other apps, so start recording right before you drive, not minutes ahead.
- Linux or Xvfb: `ffmpeg -f x11grab -framerate 12 -i $DISPLAY rec.mkv`, or `import -window root shot.png` for stills.
- Android: `adb shell screenrecord --time-limit 170 /sdcard/rec.mp4`, then `adb pull` (3 min cap per recording), or `adb exec-out screencap -p > shot.png` for stills.
- Web apps: Playwright `recordVideo: { dir }` on the browser context, or `page.screenshot()` for stills.

Cut a clip: `ffmpeg -ss 00:01:12 -to 00:01:20 -i rec.mkv -an -c:v libx264 -crf 22 clip.mp4`. Grab a still: `ffmpeg -ss 00:01:12 -i rec.mkv -frames:v 1 shot.png`.

## 2. Storyboard

`storyboard.json` next to the media ([a real one](examples/pr80-storyboard.json)):

```json
{
  "title": "What the PR does, in user words",
  "subtitle": "PR 80 · Windows, 1920×1080",
  "pr_url": "https://github.com/OWNER/REPO/pull/80",
  "intro": "PR 80 does X. Here's what changed.",
  "voice": "af_heart",
  "scenes": [
    {"image": "home.png", "say": "One or two short sentences."},
    {"clip": "resize.mp4", "say": "What the reviewer should notice here."}
  ],
  "notes": "Tested on main at abc123. Not covered: ..."
}
```

One scene per thing to see. A still stays up as long as its line; a clip plays to its end (`max_seconds`, default 60) and freezes if the line is longer. Leave out `title` to skip the title card. `"audio": "x.wav"` plays after the line, for changes you hear. Voices: `af_heart` (default), `af_bella`, `am_michael`, `bf_emma`, `bm_george`; `speed` defaults to 1.0. Say what changed in a user's words, and mention anything QA found broken.

## 3. Build and check

```bash
"$PY" "$DEMO/make_demo.py" storyboard.json
ffmpeg -ss 5 -i out/demo.mp4 -frames:v 1 check.png   # look at a frame before publishing
```

It writes `out/demo.mp4` (1080p, H.264 + AAC), `out/demo.vtt` (captions) and `out/index.html` (player, transcript with jump buttons, PR link, notes).

## 4. Publish and link

Preferred: artifacts `publish_files` with `index.html`, `demo.mp4`, `demo.vtt` (served under those names), title `PR <n> demo: <title>`, icon `video`. Private, up to 32 MiB per file, deletable after review.

Fallback when there are no artifact tools: upload to the repo's `qa-demos` prerelease, never the git tree.

```bash
gh release view qa-demos >/dev/null 2>&1 || gh release create qa-demos --prerelease --title "QA demo videos" --notes "PR demo videos. Safe to delete."
cp out/demo.mp4 pr-<n>-demo.mp4 && gh release upload qa-demos pr-<n>-demo.mp4 --clobber
```

Then add near the top of the PR body: `**Demo:** [PR <n> demo video](<link>) (1 min, narrated)`.
