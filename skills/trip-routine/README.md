# trip-routine

Runs the trip builder every night with nobody watching: crawls each tracked trip, fixes sources that broke, and leaves a report of what needs you.

https://github.com/user-attachments/assets/0e401ac2-21e7-443f-a3fa-055bf3b04cff

See how it works, with the prompt that starts it and a before and after, at **[taibo.ca/ai/trip-routine](https://taibo.ca/ai/trip-routine)**.

## Install

- **Claude Code:** `/plugin marketplace add nahueltaibo/ai`, then `/plugin install trip-routine@taibo-ai`
- **Copilot CLI:** `copilot plugin marketplace add nahueltaibo/ai`, then `copilot plugin install trip-routine@taibo-ai`
- **Any agent:** `gh skill install nahueltaibo/ai trip-routine --scope user`

The agent reads [SKILL.md](SKILL.md). This README is for people.
