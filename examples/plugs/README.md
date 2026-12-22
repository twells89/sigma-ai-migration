# Worked example: Plugs Electronics assets from four AI assistants → Sigma

Six assets built the way teams build things in AI assistants, all on the Plugs
Electronics sample data (`RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA`
in the Sigma Sample Database), migrated to Sigma with this plugin in December 2026.
The exports are made-up test assets; no customer data is included.

IDs from the orgs used in testing are replaced with placeholders (`<PLUGS_TABLE_INODE_ID>`,
`<SAMPLE_DATABASE_CONNECTION_ID>`, `<WORKBOOK_ID>`, `<WORKBOOK_URL>`). Swap in your own
from Sigma MCP `search` before running a program.

## Source assets (`exports/`)

| Asset | Source | What it does |
|---|---|---|
| `claude/skills/plugs-sales-analyst/` | Claude skill | Revenue, profit, margin by region/brand/family; has a CSV of regional targets and asks for Python and artifacts |
| `chatgpt/plugs-store-ops-coach/gpt.json` | ChatGPT custom GPT | Store rankings; uses web search, a PDF playbook and a ServiceNow custom action |
| `copilot/plugs-brand-advisor/declarativeAgent.json` | Copilot declarative agent | Brand mix; relies on a SharePoint deck |
| `gemini/plugs-weekly-brief.zip` | Gemini skill download | Five-bullet weekly brief with week-over-week change |
| `claude/artifacts/plugs-region-dashboard.jsx` | Claude artifact | Recharts dashboard with revenue/profit by region and top 5 brands hardcoded |
| `claude/artifacts/plugs-promo-planner.jsx` | Claude artifact | App: discount per product family, projected margin, save, and an AI "suggest a promo" button |

Golden prompts and expected answers (computed from the table) are in `golden-prompts.json`.

## Results

| Asset | Sigma result | Check | Outcome |
|---|---|---|---|
| Plugs Sales Analyst (Claude) | Workbook agent + chat | 3 golden prompts | 3/3 pass |
| Plugs Store Ops Coach (ChatGPT) | Workbook agent + chat, then all four agent tool kinds | 3 golden prompts + an "open a ticket" request | 3/3 pass; said it has no ticketing tool, as instructed |
| Plugs Brand Advisor (Copilot) | Workbook agent + chat | 2 golden prompts | 2/2 pass |
| Plugs Weekly Brief (Gemini) | Workbook agent + chat | 1 structural prompt | Passed after two instructions fixes (lessons 2 and 3) |
| Plugs region dashboard (Claude) | Workbook, 2 charts, live data | `compare-values.py` against the artifact's arrays | Brand chart failed on the first build, exact after the fix (lesson 5); a later rebuild was exact first time |
| Plugs promo planner (Claude) | App package (`results/app-package/`), then built in Sigma's app builder (private beta) | Numbers against the warehouse; the saved table | All 13 product families match; save works after two fixes in the generated app (lesson 13) |

Report: `results/report.md`. Manifests: `results/manifests/`. Rewritten instructions,
generated `build_workbook` programs and value-check inputs are next to them;
`results/demo/` holds a later rebuild of the agents and the dashboard.

The manifests record that live run, so they aren't regenerated when the readers improve. A
fresh `read-exports.py` run gives the same fidelity and gaps (web search is now listed once, not
twice), new ids, and a few extra details.

## What the runs taught us (now built into the plugin)

Agents and dashboards (MCP path):
1. **Blank lines in agent instructions are dropped** through the MCP path, so paragraphs
   run together. `build-agent-program.py` collapses them to single line breaks.
2. **Date windows need anchoring.** The table's description says data ends yesterday,
   but the latest rows are today's, so "last 7 full days" included a partial day and
   overstated a week-over-week drop (−17% vs a real −4.1%). Instructions now anchor to
   the latest date in the data and exclude it (`refs/instruction-rewrite.md`).
3. **Sigma agents add next steps.** A source that promised "five bullets" needs "and
   nothing else", and in a later run also "Do not add next steps, suggestions, follow-up
   questions or offers to dig deeper".
4. **Removed tools are handled well when the instructions say so.** The custom GPT's
   ServiceNow action and web search were removed and named in the instructions; the
   agent declined and suggested what to check in the data.
5. **Value checks catch what screenshots don't.** The top-5 brand chart summed a
   per-brand total over every order line (values around 10^14). The screenshot only
   looked odd; `compare-values.py` flagged all five brands. Fixed with `Max()` of the
   grouping calculation (`refs/dashboards.md`).
6. **Multi-series bar charts default to stacked**; side by side needs `set_stacking('none')`.
7. **Edit an agent in place.** Rerunning a generated program on an existing workbook adds
   a second agent with the same name, and the SDK can't delete agents. Change
   instructions with `sigma.workbook.get_agent(id).set_instructions(...)` instead.

Agent tools and the code representation (REST path):

| Step | What ran | Result |
|---|---|---|
| Action tool | `add-agent-tools.py` read-only, then `--apply`: one `set-control-value` tool | Only the agent's `tools` and `instructions` changed; readback identical; `call_agent` set the region control and answered West $731.5M (golden: $731.5M) |
| Warehouse agent + MCP connector | `add-agent-tools.py --apply` with a Snowflake Cortex agent and the GitHub MCP connector (`connectorId` from `find-agent-tools.py`) | Readback identical; `call_agent` used both tools |
| REST create | `build-agent-spec.py --tools-file` → `post-workbook.py --dry-run` → create | Dry run passed (and rejected a deliberately bad column); golden "Midwest orders" 157,462 (golden 157,462) |
| Search service | A Cortex Search service over four short playbook passages, added with `add-agent-tools.py --apply --manifest` | `call_agent` used the search tool and answered from the right passage |
| Write tool | An input table plus an `insert-rows` action with `requiresApproval: true` and `--data-source` | Failed until the table's data-entry permission allowed published use, then the row landed |
| Approval in the chat panel | Same agent, one request skipped, one approved | Skip / Approve card; the table changed only on Approve |

8. **GET reports what it drops.** A top-level `warnings` list ("Dropping series style on
   element ...") means a PUT would delete that feature. `add-agent-tools.py` prints them
   and refuses `--apply` without `--force`.
9. **No API lists MCP connectors.** `find-agent-tools.py` reads the connector IDs and
   warehouse-agent paths that agents in the org already use.
10. **Approval is enforced in the chat panel, not through the API.** `call_agent` ran an
    approval-gated write without asking; connector calls are never approval-gated.
11. **Agent writes need the input table's data-entry permission** set for published use,
    or they fail with "Manual commit is not enabled for this input table". A PUT keeps
    plain input tables, but empties a linked input table's carried-over columns (the GET
    shows nothing wrong), so linked input tables stay off the safe list.
12. **Every apply keeps a rollback copy** (`before.v<version>.json`) and reads the workbook
    back; `--manifest` records every tool on the agent, not only the new ones.

App packages:
13. **Query each table the app writes to.** The generated promo planner saved `SAVED_AT`
    as 1970 (epoch seconds read as milliseconds) and showed raw markdown; neither showed
    up until someone looked at the saved table and the screen. Both were fixed with one
    message to the builder. See `refs/apps.md`.

## Gaps the report hands to people
- Regional revenue targets (CSV knowledge file) need loading to the warehouse.
- Store playbook PDF needs a search service or doc-store connector.
- ServiceNow ticket action and web search: no Sigma equivalent configured.
- SharePoint brand deck: needs an M365/SharePoint MCP connector.
- Store Ops Coach was shared with two groups: map them to Sigma teams.

`results/tools/*.template.json` show the tools two agents would get once they exist in
Sigma. They hold placeholder IDs, so the scripts refuse them until real IDs are filled in.

## Re-run it
```bash
cd plugins/ai-to-sigma/skills/ai-to-sigma
python3 scripts/read-exports.py ../../../../examples/plugs/exports --out ./ai-migration/manifests
```
Then follow `SKILL.md` from Phase 3. You need a Sigma org with the Plugs sample table and
Sigma agents enabled.
