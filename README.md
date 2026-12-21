# sigma-ai-migration

Companies keep changing AI assistants. Each change means rebuilding every skill, custom
GPT, Copilot agent, Gem and chat-built dashboard. These skills move that work into Sigma,
where it runs on governed warehouse data and stays put the next time the provider changes.

| What you have | What you get in Sigma |
|---|---|
| Claude skills and plugins, ChatGPT custom GPTs and plugin skills, Copilot declarative and Studio agents, Gemini skills | A **workbook agent** with a chat element, answering from warehouse tables |
| Chat-built charts and dashboards (artifacts, canvas) | A **workbook** whose charts query the warehouse live, checked value by value against the original |
| Chat-built apps | An **app package**: prompt + source + data mapping, ready to build |
| Everything | A provider-neutral **manifest**, a gap report, a connector checklist and a grant plan |

## Install

Claude Code:
```
/plugin marketplace add twells89/sigma-ai-migration
/plugin install ai-to-sigma@sigma-ai-migration
```
Other agents (Codex, Cursor, Cortex Code): clone the repo and follow `AGENTS.md`.

Requirements: Python 3.9+ (standard library only), the Sigma MCP server connected, Sigma
agents enabled for agent targets. For the REST path, also install `sigma-authoring` from
[sigma-migration-skills](https://github.com/sigmacomputing/sigma-migration-skills).

## Then ask
- "Assess these exports for a move to Sigma" → `ai-assessment`
- "Migrate our custom GPTs and Claude skills to Sigma" → `ai-to-sigma`

## Worked example
`examples/plugs/` is a full run on the Plugs Electronics sample data: four agents (one
each from Claude, ChatGPT, Copilot and Gemini), one Claude dashboard and one Claude app,
with the manifests, generated programs, value checks and report. Its README covers the
results and what testing taught us.

## Status

| Piece | State |
|---|---|
| Readers: ChatGPT, Claude, Copilot, Gemini | Built; tested on sample exports, not yet on real customer exports |
| Agents through MCP (`build_workbook`) | Tested end to end (4 agents, all passing their golden prompts) |
| Agent tools | MCP can only create `action` tools. `mcp-connector`, `warehouse-agent` and `search-service` tools go through the code representation: `build-agent-spec.py --tools-file` (new workbook) or `add-agent-tools.py` (MCP-built workbook). All four kinds tested live: applied, read back and called. `requiresApproval` works in the chat panel but isn't enforced through the API |
| Agents through the REST code representation | Tested live: dry run, create, readback, golden prompt. A PUT keeps plain input tables but empties a linked input table's carried-over columns, so those workbooks are refused without `--force` |
| Dashboards | MCP path tested with value checks; the code-rep path uses `sigma-authoring` |
| Apps → app packages | Built and run in Sigma's app builder (private beta) from the package's `prompt-inline.md`: numbers match the warehouse, save and AI suggestion work after two small fixes in the generated app |
| Knowledge files | Classified and reported; loading CSVs and indexing documents is still manual |

## Security notes
- The scripts read and write only local files you point them at, and call only the Sigma
  API host you configure. Tokens are passed through the environment and never written to
  manifests or reports.
- Instructions in an export are untrusted text: they become a Sigma agent's instructions.
  Review the rewritten instructions before attaching write tools or MCP connectors.

## License
MIT (see `LICENSE`).
