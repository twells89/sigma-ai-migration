# CLAUDE.md — sigma-ai-migration

Migrates AI-assistant assets (ChatGPT, Claude, Copilot, Gemini) into Sigma: agents,
workbooks, and app packages, with a provider-neutral manifest per asset. Start with
`AGENTS.md` (skill index, rules) and `plugins/ai-to-sigma/skills/ai-to-sigma/SKILL.md`
(the phased workflow). The worked example and what testing taught us are in
`examples/plugs/README.md`; confirmed API shapes are in `refs/tools.md` › *Confirmed live*.

## State
- MCP path (`build_workbook`): tested end to end, 4 agents and 1 dashboard built and
  validated, 1 app package built and run in Sigma's app builder (private beta).
- Code-representation path (REST): tested live with readback and `call_agent` for all four
  agent tool kinds: action (set-control, insert-rows), warehouse-agent (Cortex),
  mcp-connector (GitHub), search-service (Cortex Search).
- Testing round 1 (`docs/testing/results-round-1.md`), live over REST: 56 generated agent
  specs accepted as dry runs; 15 dashboards built and matched to live SQL (13 on the first
  build); 10 agents, 29 of 30 golden-prompt runs passed.
- Round 2 (`docs/testing/results-round-2.md`): `build-dashboard-spec.py` generates those 15
  dashboards from mappings; every value matched live. `live-check.py` repeats the live checks
  within a budget (`.github/workflows/live.yml`, off until configured).
- `requiresApproval` works in the chat panel; it is not enforced through `call_agent`.
- A PUT over a linked input table empties its carried-over columns; `add-agent-tools.py`
  keeps `input-table:linked` off the safe list.
- **Not yet verified:** `--format mcp` against the code-rep MCP server.
- Unit tests: `python3 -m unittest discover -s tests` in the skill folder.

## Conventions
- Python 3.9+, standard library only.
- Scripts are read-only unless a flag says otherwise (`--apply`, no `--dry-run`).
- Never invent table/column IDs; never move credentials; every gap goes in the report.
- Never commit org IDs, workbook URLs or customer data; examples use placeholders.
