# ai

Shared agent plugins, published as the `taibo-ai` marketplace.

## ai-workflow

Skills that work together to build software projects.

| Skill | What it does | What it does |
| --- | --- |
| `pr-demo-video` | Records a short narrated demo video while testing a PR and links it in the PR body |

## Install

- **Claude Code:** `/plugin marketplace add nahueltaibo/ai`, then `/plugin install ai-workflow@taibo-ai`
- **Copilot CLI:** `copilot plugin marketplace add nahueltaibo/ai`, then `copilot plugin install ai-workflow@taibo-ai`
- **Copilot in VS Code / any agent:** `gh skill install nahueltaibo/ai pr-demo-video --scope user` (installs to `~/.copilot/skills`)

## License

[MIT](LICENSE) © 2026 Nahuel Taibo
