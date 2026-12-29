# Brand files

The taibo.ca look that `make_demo.py` puts on every video. The source is [nahueltaibo/taibo](https://github.com/nahueltaibo/taibo).

- `logo-mark.png`, `logo-lockup.png`: `src/components/Logo.astro`, captured from the live site at 6x with a transparent background
- `Inter-700.ttf`, `JetBrainsMono-500.ttf`: Latin subsets from the Fontsource npm packages, under the SIL Open Font License 1.1

The colors sit at the top of `make_demo.py` and match `src/styles/tokens.css`. When the site's logo or colors change, update both places.
