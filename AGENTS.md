# AGENTS.md — sigma-ai-migration

Skills for moving AI-assistant assets (ChatGPT, Claude, Microsoft Copilot, Google Gemini)
into Sigma. Packaged as a Claude Code plugin marketplace; the skills are agent-neutral:
each is a `SKILL.md` plus Python scripts (standard library only) and `refs/`.

## How to use a skill
1. Pick the skill from the index. Read its `SKILL.md` in full first: it is the source of truth.
2. Run scripts from the skill directory (`cd` into it); paths in `SKILL.md` are relative.
3. Building in Sigma needs the Sigma MCP server (`begin_session`, `search`, `describe`,
   `query`, `build_workbook`, `call_agent`, `screenshot`). The REST path also needs the
   `sigma-authoring` skills from sigma-migration-skills.

## Skill index
| Intent | Skill | Maturity | Path |
|---|---|---|---|
| Inventory and rank an AI-assistant estate for migration | `ai-assessment` | scaffold | `plugins/ai-to-sigma/skills/ai-assessment/` |
| Migrate skills/GPTs/agents/artifacts to Sigma | `ai-to-sigma` | live (MCP and REST paths) | `plugins/ai-to-sigma/skills/ai-to-sigma/` |

## Rules every agent follows
- Read-only until the user approves the build plan; nothing is created without a yes.
- Never export, copy or print credentials; connectors are re-authorized in Sigma.
- Never invent tables or columns; use `describe` output or the user's answer.
- Every gap goes in the report. Never call a migration lossless.

## Tests
`cd plugins/ai-to-sigma/skills/ai-to-sigma && python3 -m unittest discover -s tests`
