# Skill videos

The narrated videos on the [site](https://nahueltaibo.github.io/ai/). Each folder holds one skill's `slides.html` (one `<section class="slide">` per scene, 1920×1080), its `storyboard.json` with the lines Kokoro reads, and sometimes a `clips.cjs` that records a browser clip or stills with Playwright.

```bash
bash demos/build.sh                  # every skill
bash demos/build.sh grocery-prices   # just one
```

It renders the slides, runs the clips, then hands the storyboard to the `pr-demo` skill's `make_demo.py`. Output goes to `demos/out/` (not committed): `<skill>.mp4`, `.vtt`, a `.jpg` poster, and any before/after stills.

## Publishing

Videos stay out of git. They live on the `site-media` release, and the Pages workflow downloads them into `site/media/` on every deploy:

```bash
gh release upload site-media demos/out/*.mp4 demos/out/*.vtt demos/out/*.jpg demos/out/*.png --clobber
```

Then redeploy with `gh workflow run pages.yml`, since uploading assets doesn't trigger it. To preview locally, copy `demos/out/*` into `site/media/` and serve `site/` with `python -m http.server`.

## Notes

- Needs node with Playwright and the `pr-demo` tools (the script runs its `setup.sh`, which installs them on first use).
- Pages load Mermaid from jsDelivr. Set `MERMAID_JS` to a local `mermaid.min.js` to build offline.
- `grocery-prices/data/` is sample data with made-up stores. `pr-demo` shows the grocery-prices player page, so the script builds it last.
