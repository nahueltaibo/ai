# Skill videos

The narrated videos on each skill's page at [taibo.ca/ai](https://taibo.ca/ai). Each folder holds one skill's `slides.html` (one `<section class="slide">` per scene, 1920×1008), its `storyboard.json` with the title card and the lines Kokoro reads, and sometimes a `clips.cjs` that records a browser clip or stills with Playwright.

```bash
bash demos/build.sh                  # every skill
bash demos/build.sh grocery-savings   # just one
```

It renders the slides, runs the clips, then hands the storyboard to the `pr-demo` skill's `make_demo.py`. Output goes to `demos/out/` (not committed): `<skill>.mp4`, `.vtt`, a `.jpg` poster of the title card, and any before/after stills.

## Publishing

Videos stay out of git. The Pages workflow runs `build.sh` on every deploy and publishes `demos/out/` at `https://nahueltaibo.github.io/ai/media/`, so a change here goes live when it lands on `main`. taibo.ca plays the videos from there.

A new skill also needs a page: add `content/skills/<skill>.md` in [nahueltaibo/taibo](https://github.com/nahueltaibo/taibo). The GitHub README needs its video uploaded once to get a `user-attachments` URL that plays inline (for example `gh pr edit <n> --attach <skill>.mp4`).

## Notes

- `make_demo.py` draws the title card and the 72 px logo bar, so slides carry no logo or title card of their own.
- `base.css` holds the colours and fonts, copied from taibo.ca's `src/styles/tokens.css`. The Mermaid themes in each `slides.html` repeat a few of them.
- Needs node with Playwright and the `pr-demo` tools (the script runs its `setup.sh`, which installs them on first use).
- Pages load Mermaid from jsDelivr. Set `MERMAID_JS` to a local `mermaid.min.js` to build offline.
- `grocery-savings/sample.py` builds the sample database (made-up stores) and prints the real `gs.py` output its slides show. `pr-demo` shows the grocery-savings player page, so the script builds it last.
