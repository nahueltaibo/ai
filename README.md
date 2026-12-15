# ai

Shared agent plugins, published as the `taibo-ai` marketplace. See each skill in action, with a short narrated video, at **[nahueltaibo.github.io/ai](https://nahueltaibo.github.io/ai/)**.

## ai-workflow

Skills that work together to build software projects.

| Skill | What it does |
| --- | --- |
| `pr-demo` | Records a short narrated demo video while testing a PR and links it in the PR body |
| `markdown-authoring` | Tone, structure and diagram rules for `.md` files |
| `html-authoring` | The same rules for standalone `.html` docs, with zoomable Mermaid diagrams |

## ai-home

| Skill | What it does |
| --- | --- |
| `grocery-prices` | Tracks prices of your usual groceries and picks the cheapest store or split of stores |
| `printable-cad` | Design rules for FDM 3D-printable parts written as build123d code |
| `plan-trip` | Plans and prices trips, cruises and daily price tracking with the [trip-builder](https://github.com/nahueltaibo/trip-builder) tool, then checks the top options site by site |
| `trip-routine` | Nightly unattended trip-builder run: crawls tracked trips, fixes broken sources, publishes a report and lists what needs you |

## Install

- **Claude Code:** `/plugin marketplace add nahueltaibo/ai`, then `/plugin install ai-workflow@taibo-ai` or `ai-home@taibo-ai`
- **Copilot CLI:** `copilot plugin marketplace add nahueltaibo/ai`, then `copilot plugin install ai-workflow@taibo-ai` or `ai-home@taibo-ai`
- **Copilot in VS Code / any agent:** `gh skill install nahueltaibo/ai <skill> --scope user` (installs to `~/.copilot/skills`)

No manual setup: the first time `pr-demo` runs, the agent checks its tools and installs them (a Python venv and a ~350 MB voice model). It only asks you before installing system software such as ffmpeg or Python. `grocery-prices` creates its data folder on first use and remembers it in `git config --global grocery-prices.data`. `plan-trip` and `trip-routine` work from a trip-builder checkout, remembered in `git config --global trip-builder.repo`, and clone it if there is none.

## License

[MIT](LICENSE) © 2026 Nahuel Taibo
