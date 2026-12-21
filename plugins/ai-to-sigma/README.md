# ai-to-sigma

Companies keep switching AI assistants. Each switch means rebuilding every skill,
custom GPT, Copilot agent, Gem and chat-built dashboard. This plugin moves them into
Sigma, where they run on governed warehouse data and stay put the next time the
company changes providers.

| Skill | What it does | Maturity |
|---|---|---|
| `ai-assessment` | Read-only inventory of the estate, ranked into migration waves | scaffold |
| `ai-to-sigma` | Exports → manifests → Sigma agents, workbooks and app packages, with validation and a gap report | live (MCP and REST paths) |

**Sources:** ChatGPT Enterprise (custom GPT configs, plugin skills), Claude (skills,
plugins, artifacts), Microsoft Copilot (declarative agents, Copilot Studio clones),
Google Gemini (skill zips, BigQuery data agents).

**Targets:** Sigma workbook agents + chat elements (workbooks as code), workbooks
for chat-built dashboards (code rep or Sigma MCP `build_workbook`), app packages for
Sigma's app builder (prompt + source + data mapping) for chat-built apps.

## Install (Claude Code)
```
/plugin marketplace add twells89/sigma-ai-migration
/plugin install ai-to-sigma@sigma-ai-migration
# optional, for the REST (code representation) path:
/plugin marketplace add sigmacomputing/sigma-migration-skills
/plugin install sigma-authoring@sigma-migration-skills
```
Other agents: clone the repo and point the agent at
`plugins/ai-to-sigma/skills/ai-to-sigma/SKILL.md`.

## Requirements
- Python 3.9+ (standard library only)
- Sigma MCP server connected (`sigma-authoring` too, for the REST path)
- Sigma agents enabled (premium) and an AI provider configured, for agent targets
- Access to Sigma's app builder (private beta), to run app packages (packages are produced either way)

## Try it on the fixtures
```bash
cd plugins/ai-to-sigma/skills/ai-to-sigma   # from the repo root
python3 scripts/read-exports.py fixtures --out /tmp/ai-migration/manifests
python3 scripts/gap-report.py /tmp/ai-migration/manifests --out /tmp/ai-migration/report.md
python3 -m unittest discover -s tests
```

## Status
Tested end to end on the Plugs Electronics sample data (see `examples/plugs/` at the repo
root): 4 agents passing their golden prompts, 1 dashboard matching the source values
exactly, all four agent tool kinds applied and called through the code representation, and
1 app package built and run. Export formats for custom GPT configs vary by export path, so
that reader is deliberately tolerant; confirm it against a real Compliance API export.
