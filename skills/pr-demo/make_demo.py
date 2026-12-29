#!/usr/bin/env python3
"""Build a narrated demo video for a PR from QA screenshots and clips.

Usage:
    python make_demo.py storyboard.json [--out DIR]

The storyboard lists scenes in order. Each scene shows an image or a clip
while Kokoro reads its line. See SKILL.md next to this file for the format
and publish.sh for linking the result in the PR.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

W, H = 1920, 1080
STRIP = 72  # logo bar under every scene, so the logo never covers the recording
BRAND_DIR = Path(__file__).resolve().parent / "brand"
# taibo.ca theme, from src/styles/tokens.css in nahueltaibo/taibo.
BG, BORDER, BORDER_STRONG = "#08090a", "#1f2023", "#23252a"
TEXT, TEXT_SOFT, TEXT_MUTED, ACCENT = "#f7f8f8", "#b4b8bf", "#8a8f98", "#f5a020"
SITE = "taibo.ca"
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODEL_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
GAP = 0.6  # seconds of quiet after each line


def model_dir() -> Path:
    d = Path(os.environ.get("KOKORO_DIR", Path.home() / ".cache" / "kokoro"))
    d.mkdir(parents=True, exist_ok=True)
    for name in MODEL_FILES:
        f = d / name
        if not f.exists():
            print(f"Downloading {name} to {d} ...", file=sys.stderr)
            tmp = f.with_suffix(".part")
            urllib.request.urlretrieve(MODEL_URL + name, tmp)
            tmp.rename(f)
    return d


def run(cmd: list[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"Command failed: {' '.join(cmd)}\n{p.stderr[-3000:]}")
    return p.stdout


def duration(path: Path) -> float:
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)])
    return float(out.strip())


def font(name: str, size: int, text: str = ""):
    """A brand font, or a system one when the text has characters the Latin files lack."""
    from PIL import ImageFont
    f = ImageFont.truetype(str(BRAND_DIR / name), size)
    missing = bytes(f.getmask("\U0010ffff"))
    if all(c.isspace() or bytes(f.getmask(c)) != missing for c in text):
        return f
    for n in ("DejaVuSans-Bold.ttf", "segoeuib.ttf", "arialbd.ttf", "Arial Unicode.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return f


def paste_logo(img, name: str, x: int, y: int, height: int) -> None:
    from PIL import Image
    logo = Image.open(BRAND_DIR / name).convert("RGBA")
    logo = logo.resize((round(logo.width * height / logo.height), height), Image.LANCZOS)
    img.paste(logo, (x, y), logo)


def paste_cover(img, cover: Path) -> int:
    """Put the picture on the right of the title card and return its left edge."""
    from PIL import Image, ImageDraw, ImageOps
    pic = ImageOps.contain(Image.open(cover).convert("RGB"), (960, 800), Image.LANCZOS)
    x, y = W - 100 - pic.width, (H - pic.height) // 2
    big = Image.new("L", (pic.width * 4, pic.height * 4), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, big.width - 1, big.height - 1], radius=80, fill=255)
    img.paste(pic, (x, y), big.resize(pic.size, Image.LANCZOS))
    ImageDraw.Draw(img).rounded_rectangle([x - 2, y - 2, x + pic.width + 1, y + pic.height + 1],
                                          radius=22, outline=BORDER_STRONG, width=3)
    return x


def title_card(path: Path, title: str, subtitle: str, brand: bool, cover: Path | None = None) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(24, W, 48):
        for y in range(24, H, 48):
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=BORDER_STRONG)
    if brand:
        paste_logo(img, "logo-lockup.png", 148, 108, 136)
        d.text((160, H - 160), SITE, font=font("JetBrainsMono-500.ttf", 38), fill=TEXT_SOFT)
    width = paste_cover(img, cover) - 240 if cover else W - 320
    # Shrink the title until it fits between the logo and the site address.
    for size in range(104 if len(title) <= 32 else 84, 43, -4):
        f = font("Inter-700.ttf", size, title)
        lines, step = wrap(d, title, f, width), round(size * 1.12)
        if step * len(lines) <= 480 and all(d.textlength(x, font=f) <= width for x in lines):
            break
    sub_font = font("JetBrainsMono-500.ttf", 34, subtitle)
    subs = wrap(d, subtitle, sub_font, width)
    y = (H - step * len(lines) - 50 * len(subs) - 30) // 2 + 20
    for line in lines:
        d.text((160, y), line, font=f, fill=TEXT)
        y += step
    y += 30
    for line in subs:
        d.text((160, y), line, font=sub_font, fill=TEXT_MUTED)
        y += 50
    img.save(path)


def brand_strip(path: Path) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, STRIP), BG)
    d = ImageDraw.Draw(img)
    d.line([0, 0, W, 0], fill=BORDER, width=2)
    paste_logo(img, "logo-mark.png", 28, 10, 54)
    d.text((W - 36, STRIP // 2 + 1), SITE, font=font("JetBrainsMono-500.ttf", 24), fill=TEXT_SOFT, anchor="rm")
    img.save(path)


def cover_frame(sb: dict, base: Path, work: Path) -> Path | None:
    """The title card's picture: the storyboard's "cover", else the first scene. Clips give their middle frame."""
    first = sb["scenes"][0] if sb["scenes"] else {}
    media = sb.get("cover", first.get("image") or first.get("clip"))
    if not media:
        return None
    src = (base / media).resolve()
    if not src.exists():
        sys.exit(f"Cover: {src} not found")
    seek = []
    if src.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov", ".avi"):
        seek = ["-ss", str(sb.get("cover_at", duration(src) / 2))]
    out = work / "cover.png"
    run(["ffmpeg", "-y", "-v", "error", *seek, "-i", str(src), "-frames:v", "1", str(out)])
    if not out.exists():
        sys.exit(f"Cover: no frame in {src} at {seek[1:]}")
    return out


def wrap(d, text: str, f, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if d.textlength(trial, font=f) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + [cur] if cur else lines


def tts(kokoro, text: str, voice: str, speed: float, out: Path) -> None:
    import soundfile as sf
    samples, rate = kokoro.create(text, voice=voice, speed=speed, lang="en-us")
    sf.write(out, samples, rate)


def vtt_time(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("storyboard")
    ap.add_argument("--out", help="output folder (default: <storyboard dir>/out)")
    args = ap.parse_args()

    sb_path = Path(args.storyboard).resolve()
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    base = sb_path.parent
    out = Path(args.out).resolve() if args.out else base / "out"
    out.mkdir(parents=True, exist_ok=True)
    voice = sb.get("voice", "af_heart")
    speed = float(sb.get("speed", 1.0))

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not on PATH")
    from kokoro_onnx import Kokoro
    md = model_dir()
    kokoro = Kokoro(str(md / MODEL_FILES[0]), str(md / MODEL_FILES[1]))

    work = Path(tempfile.mkdtemp(prefix="demo-"))
    brand = sb.get("brand", True)
    strip = work / "strip.png"
    if brand:
        brand_strip(strip)
    scenes = list(sb["scenes"])
    if sb.get("title"):
        card = work / "title.png"
        title_card(card, sb["title"], sb.get("subtitle", ""), brand, cover_frame(sb, base, work))
        scenes.insert(0, {"image": str(card), "full": True, "say": sb.get("intro", sb["title"])})

    parts, cues, t = [], [], 0.0
    for i, sc in enumerate(scenes):
        wav = work / f"{i:02d}.wav"
        tts(kokoro, sc["say"], sc.get("voice", voice), speed, wav)
        speech = duration(wav)
        length = max(speech + GAP, float(sc.get("min_seconds", 0)))
        # A sound to hear after the line, such as playback at another speed.
        sound = sc.get("audio")
        if sound:
            sound = (base / sound).resolve() if not Path(sound).is_absolute() else Path(sound)
            if not sound.exists():
                sys.exit(f"Scene {i}: {sound} not found")
            length = max(length, speech + 0.4 + duration(sound) + GAP)
        media = sc.get("image") or sc.get("clip")
        src = (base / media).resolve() if not Path(media).is_absolute() else Path(media)
        if not src.exists():
            sys.exit(f"Scene {i}: {src} not found")
        if sc.get("clip"):
            length = max(length, min(duration(src), float(sc.get("max_seconds", 60))))
            vin = ["-i", str(src)]
        else:
            vin = ["-loop", "1", "-framerate", "30", "-i", str(src)]
        bar = brand and not sc.get("full")
        room = H - STRIP if bar else H
        vf = (f"scale={W}:{room}:force_original_aspect_ratio=decrease,"
              f"pad={W}:{H}:(ow-iw)/2:({room}-ih)/2:color={BG},setsar=1,fps=30")
        if sc.get("clip"):
            vf += f",tpad=stop_mode=clone:stop_duration={length}"
        part = work / f"{i:02d}.mp4"
        ain, af = ["-i", str(wav)], "[1:a]aresample=48000,apad[a]"
        if sound:
            ain += ["-i", str(sound)]
            af = ("[1:a]aresample=48000,aformat=channel_layouts=mono,apad=pad_dur=0.4[s];"
                  "[2:a]aresample=48000,aformat=channel_layouts=mono[x];[s][x]concat=n=2:v=0:a=1,apad[a]")
        video_graph = f"[0:v]{vf},format=yuv420p[v]"
        if bar:
            ain += ["-i", str(strip)]
            video_graph = f"[0:v]{vf}[m];[m][{3 if sound else 2}:v]overlay=0:{room},format=yuv420p[v]"
        run(["ffmpeg", "-y", "-v", "error", *vin, *ain,
             "-filter_complex", f"{video_graph};{af}",
             "-map", "[v]", "-map", "[a]", "-t", f"{length:.3f}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "26", "-tune", "stillimage" if not sc.get("clip") else "film",
             "-c:a", "aac", "-b:a", "128k", "-ac", "1", str(part)])
        parts.append(part)
        cues.append((t, t + speech, sc["say"]))
        t += length
        print(f"scene {i + 1}/{len(scenes)}: {length:.1f}s  {media}", file=sys.stderr)

    lst = work / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    video = out / "demo.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c", "copy", "-movflags", "+faststart", str(video)])

    (out / "demo.vtt").write_text(
        "WEBVTT\n\n" + "\n".join(f"{vtt_time(a)} --> {vtt_time(b)}\n{txt}\n" for a, b, txt in cues),
        encoding="utf-8")
    write_page(out, sb, cues)
    shutil.rmtree(work, ignore_errors=True)
    size = video.stat().st_size / 1e6
    print(f"Wrote {video} ({t:.0f} s, {size:.1f} MB), demo.vtt and index.html")
    if size > 10:
        print("Note: over 10 MB; publish.sh will re-encode to 720p to fit GitHub's attachment limit.")


def write_page(out: Path, sb: dict, cues: list) -> None:
    esc = html.escape
    title = sb.get("title") or "QA demo"
    pr = sb.get("pr_url", "")
    pr_link = f'<a href="{esc(pr)}">{esc(pr.rsplit("/", 2)[-2] + " " + pr.rsplit("/", 1)[-1]) if pr else ""}</a>' if pr else ""
    rows = "".join(
        f'<li><button data-t="{a:.2f}">{vtt_time(a)[3:8]}</button><span>{esc(txt)}</span></li>'
        for a, _, txt in cues)
    notes = esc(sb.get("notes", ""))
    logo = ""
    if sb.get("brand", True):
        data = base64.b64encode((BRAND_DIR / "logo-mark.png").read_bytes()).decode()
        logo = f'<a class="logo" href="https://{SITE}"><img src="data:image/png;base64,{data}" alt="Taibo Maker Lab"></a>\n'
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<style>
:root{{color-scheme:dark;--bg:{BG};--ink:{TEXT};--mute:{TEXT_MUTED};--acc:{ACCENT};--line:{BORDER_STRONG}}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,"Segoe UI",sans-serif}}
main{{max-width:1240px;margin:auto;padding:clamp(16px,3vw,40px)}}
h1{{font-size:clamp(26px,3.4vw,40px);line-height:1.1;margin:0 0 6px;text-wrap:balance}}
.meta{{color:var(--mute);margin:0 0 20px}}.meta a{{color:inherit}}
video{{width:100%;aspect-ratio:16/9;background:#000;border-radius:10px;display:block}}
ol{{list-style:none;padding:0;margin:24px 0 0;border-top:1px solid var(--line)}}
li{{display:flex;gap:14px;padding:10px 0;border-bottom:1px solid var(--line)}}
button{{font:600 14px/1 ui-monospace,monospace;color:var(--ink);background:none;border:1px solid var(--line);border-radius:6px;padding:8px 10px;min-height:36px;cursor:pointer;flex:none}}
button:hover,button:focus-visible{{border-color:var(--acc);outline:none}}
.notes{{color:var(--mute);margin-top:20px;white-space:pre-wrap}}
.logo{{display:inline-block;margin-bottom:28px}}.logo img{{display:block;height:36px}}
</style></head><body><main>
{logo}<h1>{esc(title)}</h1>
<p class="meta">{esc(sb.get("subtitle", ""))}{" · " if pr_link and sb.get("subtitle") else ""}{pr_link}</p>
<video id="v" controls preload="metadata" src="demo.mp4"><track kind="captions" src="demo.vtt" srclang="en" label="English" default></video>
<ol>{rows}</ol>
<p class="notes">{notes}</p>
</main><script>{{const v=document.getElementById('v');for(const b of document.querySelectorAll('[data-t]'))b.addEventListener('click',()=>{{v.currentTime=+b.dataset.t;v.play().catch(()=>{{}})}})}}</script>
</body></html>
"""
    (out / "index.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
