# pr-demo

Records a short narrated video while the agent tests a pull request, and puts it at the top of the PR. Reviewers see the change without checking out the branch.

https://github.com/user-attachments/assets/3688fcb1-d0a9-4327-bde5-14849a8576ea

See how it works, with the prompt that starts it and a before and after, at **[taibo.ca/ai/pr-demo](https://taibo.ca/ai/pr-demo)**.

## Install

- **Claude Code:** `/plugin marketplace add nahueltaibo/ai`, then `/plugin install pr-demo@taibo-ai`
- **Copilot CLI:** `copilot plugin marketplace add nahueltaibo/ai`, then `copilot plugin install pr-demo@taibo-ai`
- **Any agent:** `gh skill install nahueltaibo/ai pr-demo --scope user`

The agent reads [SKILL.md](SKILL.md). This README is for people.
