# ai

Shared agent plugins, published as the `taibo-ai` marketplace.

## ai-workflow

Skills that work together to build software projects.

| Skill | What it does |
| --- | --- |
| `pr-demo` | Records a short narrated demo video while testing a PR and links it in the PR body |

## Install

- **Claude Code:** `/plugin marketplace add nahueltaibo/ai`, then `/plugin install ai-workflow@taibo-ai`
- **Copilot CLI:** `copilot plugin marketplace add nahueltaibo/ai`, then `copilot plugin install ai-workflow@taibo-ai`
- **Copilot in VS Code / any agent:** `gh skill install nahueltaibo/ai pr-demo --scope user` (installs to `~/.copilot/skills`)

No manual setup: the first time `pr-demo` runs, the agent checks its tools and installs them (a Python venv and a ~350 MB voice model). It only asks you before installing system software such as ffmpeg or Python.

## License

[MIT](LICENSE) © 2026 Nahuel Taibo
