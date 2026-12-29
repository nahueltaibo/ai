---
name: pr-demo
description: Use when opening or updating a pull request that changes anything a user can see or hear, in any repo, to record a short narrated demo video and link it in the PR.
---

# PR demo video

See it in action: https://taibo.ca/ai/pr-demo

Every PR that changes something visible gets a short narrated video (30 to 90 s) linked near the top of its body. Make it while you test. Skip it only for changes with nothing to show (pure refactors, CI, docs) and say so in the PR.

## Tool

`make_demo.py`, `setup.sh` and `publish.sh` sit next to this SKILL.md. Set `DEMO` to the folder this SKILL.md was loaded from:

- Claude Code plugin: `DEMO="${CLAUDE_PLUGIN_ROOT}"`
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
  "cover": "resize.mp4",
  "voice": "af_heart",
  "scenes": [
    {"image": "home.png", "say": "One or two short sentences."},
    {"clip": "resize.mp4", "say": "What the reviewer should notice here."}
  ],
  "notes": "Tested on main at abc123. Not covered: ..."
}
```

One scene per thing to see. A still stays up as long as its line; a clip plays to its end (`max_seconds`, default 60) and freezes if the line is longer. Leave out `title` to skip the title card. `"audio": "x.wav"` plays after the line, for changes you hear. Voices: `af_heart` (default), `af_bella`, `am_michael`, `bf_emma`, `bm_george`; `speed` defaults to 1.0. Say what changed in a user's words, and mention anything QA found broken.

### Branding

`make_demo.py` adds the taibo.ca look by itself: a dark title card with the Taibo Maker Lab logo and a picture of the change, and a 72 px bar with the logo and `taibo.ca` under every scene.

- Don't draw a logo or your own title card into the media. Always set `title`, so the video opens on the logo.
- Set `cover` to the image or clip that best shows what the video is about: the new screen or the end result, not a menu or an empty state. A clip gives its middle frame; `cover_at` picks another second. Without `cover`, the first scene is used. `"cover": false` leaves the picture out.
- The bar takes its own space, so a 16:9 recording shrinks slightly and nothing gets covered.
- `"brand": false` removes the logo and the bar. Use it only when the user asks for an unbranded video.

## 3. Build and check

```bash
"$PY" "$DEMO/make_demo.py" storyboard.json
ffmpeg -ss 5 -i out/demo.mp4 -frames:v 1 check.png   # check the logo bar and the recording before publishing
ffmpeg -ss 1 -i out/demo.mp4 -frames:v 1 title.png   # check that the cover shows the change
```

It writes `out/demo.mp4` (1080p, H.264 + AAC), `out/demo.vtt` (captions) and `out/index.html` (player, transcript with jump buttons, PR link, notes).

## 4. Publish and link

Open the PR first, and never put videos in the git tree. `publish.sh` uploads the video and puts a marked demo block (video plus a collapsed transcript) at the top of the PR body, replacing any earlier one. Run it from inside the PR's repo:

```bash
bash "$DEMO/publish.sh" --pr <n> --out out
```

- `PUBLISHED: <destination> <url or path>`: done. Pass any `NOTE:` lines on to the user (for example a fallback to the release because gh was too old or the video too big).
- `NEEDS_DESTINATION` (exit 3): no destination is saved yet. Ask the user once, using the choices it prints, with `pr-attachment` as the recommendation, and whether the choice is for this repo only or every repo. Save it, then run the publish command again:

```bash
bash "$DEMO/publish.sh" --set pr-attachment            # this repo (stored in .git/config, never committed)
bash "$DEMO/publish.sh" --set pr-attachment --global   # every repo
```

Destinations: `pr-attachment` (plays inline in the PR, needs gh 2.99+, re-encodes to 720p to fit the attachment limit, else falls back to `release`), `release` (link to the repo's `qa-demos` prerelease), `local:<folder>` (copies to `<folder>/pr-<n>/`, PR untouched), `command:<cmd>` (runs `<cmd> <video>` and links the URL it prints last; for S3, R2, Drive and so on). The choice lives in git config `pr-demo.destination`; `PR_DEMO_DEST` overrides it for one run. The attachment limit is 10 MB (GitHub Free); on a paid plan run `git config --global pr-demo.maxmb 100`. `bash "$DEMO/publish.sh" --show` prints what is in effect.
