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
