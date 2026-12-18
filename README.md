# ai

Shared agent plugins, published as the `taibo-ai` marketplace. See each skill in action, with a short narrated video, at **[taibo.ca/ai](https://taibo.ca/ai)**.

Every skill is its own plugin, so you install only the ones you want.

## Building software

| Skill | What it does | Works with |
| --- | --- | --- |
| [`pr-demo`](https://taibo.ca/ai/pr-demo) | Records a short narrated demo video while testing a PR and links it in the PR body | |
| [`markdown-authoring`](https://taibo.ca/ai/markdown-authoring) | Tone, structure and diagram rules for `.md` files | `html-authoring` for HTML docs |
| [`html-authoring`](https://taibo.ca/ai/html-authoring) | The same rules for standalone `.html` docs, with zoomable Mermaid diagrams | Needs `markdown-authoring` |

## At home

| Skill | What it does | Works with |
| --- | --- | --- |
| [`grocery-savings`](https://taibo.ca/ai/grocery-savings) | Logs receipts, checks flyers and store sites, picks the cheapest store or split of stores, and emails deals on things you usually buy. Built for Canadian chains | |
| [`printable-cad`](https://taibo.ca/ai/printable-cad) | Design rules for FDM 3D-printable parts written as build123d code | Third-party `b123d-modeling` and `dfam-check`, optional |
| [`plan-trip`](https://taibo.ca/ai/plan-trip) | Plans and prices trips, cruises and daily price tracking with the [trip-builder](https://github.com/nahueltaibo/trip-builder) tool, then checks the top options site by site | `trip-routine` for nightly checks |
| [`trip-routine`](https://taibo.ca/ai/trip-routine) | Nightly unattended trip-builder run: crawls tracked trips, fixes broken sources, publishes a report and lists what needs you | Needs `plan-trip` |

When a skill needs or works better with another one that you don't have, it tells you why and how to install it.

## Install

Pick a skill name from the tables above.

- **Claude Code:** `/plugin marketplace add nahueltaibo/ai`, then `/plugin install <skill>@taibo-ai`
- **Copilot CLI:** `copilot plugin marketplace add nahueltaibo/ai`, then `copilot plugin install <skill>@taibo-ai`
- **Copilot in VS Code / any agent:** `gh skill install nahueltaibo/ai <skill> --scope user` (installs to `~/.copilot/skills`)

No manual setup: the first time `pr-demo` runs, the agent checks its tools and installs them (a Python venv and a ~350 MB voice model). It only asks you before installing system software such as ffmpeg or Python. `grocery-savings` creates its database in `~/Grocery` on first use (`GROCERY_HOME` changes that). `plan-trip` and `trip-routine` work from a trip-builder checkout, remembered in `git config --global trip-builder.repo`, and clone it if there is none.

## License

[MIT](LICENSE) © 2026 Nahuel Taibo
