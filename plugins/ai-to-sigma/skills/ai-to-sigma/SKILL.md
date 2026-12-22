---
name: ai-to-sigma
description: >-
  Migrate AI-assistant assets into Sigma: Claude skills and plugins, ChatGPT custom
  GPTs and plugin skills, Microsoft Copilot agents and Gemini Gems/skills become
  Sigma workbook agents on warehouse data; chat-built dashboards become Sigma
  workbooks; chat-built apps become app packages (prompt + files). Writes a
  provider-neutral AI Asset Manifest for every asset so the next AI-provider switch
  needs no rebuild. Use when someone wants to move agents, skills, GPTs, Gems,
  Copilot agents, artifacts or chat-built dashboards/apps into Sigma.
user-invocable: true
---

# AI assistants → Sigma

Moves what a company built inside an AI assistant into Sigma, where it runs on
governed warehouse data and stays put when the company changes AI providers.

| Source asset | Sigma target | Tool |
|---|---|---|
| Skill / custom GPT / Gem / Copilot agent | Workbook **agent** + chat element on warehouse tables | `scripts/build-agent-spec.py` |
| Chat-built chart or dashboard (artifact, canvas) | **Workbook** | `sigma-workbooks` skill or Sigma MCP `build_workbook` (see `refs/dashboards.md`) |
| Chat-built app (interactive artifact) | **app package**: prompt + source + data mapping | `scripts/app-package.py` |
| MCP servers, actions, connectors | Agent tools: `mcp-connector`, `warehouse-agent`, `search-service`, `action` (code rep), or a reported gap | `refs/tools.md`, `scripts/add-agent-tools.py` |

Read `refs/mapping.md` for fidelity per asset type. Never promise a lossless
migration: the gap report is part of the deliverable.

**Requires** the `sigma-authoring` plugin (canonical workbook spec, `sigma-api`
auth). Agent shapes come from `sigma-workbooks › reference/specification/agents.md`;
if anything here disagrees with that file or the live OpenAPI, they win.

All scripts are Python 3 standard library. Run them from this skill folder. Keep
working files in one project folder (examples use `./ai-migration/`). In command
examples, `<...>` is a value to fill in and `[...]` marks optional arguments: drop the
brackets when you use them.

## Phase 0 — Setup

1. Confirm the Sigma MCP server is connected and `sigma-authoring` is installed.
2. Confirm the Sigma org has **Sigma agents** enabled (premium) and an AI provider
   set, and the user can **Manage agents**. If unknown, ask. If agents are off,
   build only workbooks/app packages and use the text fallback from
   `agents.md` › *Org-feature gate* — never post a chat element that can't work.
3. Pick the build path:
   - **MCP** (default when the Sigma MCP server is connected; tested end to end):
     `build_workbook` programs. Content lands in the user's **My Documents**.
   - **REST** (code representation): the scripts need `SIGMA_BASE_URL` /
     `SIGMA_API_TOKEN` and a target folder ID (My Documents: `homeFolderId` from
     `GET /v2/members/{memberId}`). Never ask for or store secrets yourself. Either:
     - **Sigma CLI profile** (recommended when `sigma` is installed; the user signs in once
       with `sigma auth login`): first confirm the org with
       `python3 scripts/sigma-env.py --profile "<profile>" --expect-org <org-slug>`, then
       prefix every REST script with
       `python3 scripts/sigma-env.py --profile "<profile>" --expect-org <org-slug> --`.
       It stops if the profile points at another org or isn't signed in, and removes
       client-credential variables from the shell so they can't redirect the call. Ask the
       user which profile and org; don't guess from profile names.
     - `sigma-api` › `scripts/get-token.sh` (OAuth client credentials).

## Phase 1 — Collect exports

Follow the platform page for what to export and how:
`refs/sources/chatgpt.md`, `refs/sources/claude.md`, `refs/sources/copilot.md`,
`refs/sources/gemini.md`. Put everything under `./ai-migration/exports/`.

**Capture golden prompts now**: for each agent worth migrating, 3–5 real questions
and the answers the source gives today. Sources retire on fixed dates (custom GPTs,
personal Gems); after that there is nothing to compare against.

## Phase 2 — Read (read-only)

```bash
python3 scripts/read-exports.py ./ai-migration/exports --out ./ai-migration/manifests
python3 scripts/validate-manifest.py ./ai-migration/manifests/*.aam.json
```

One `<asset-id>.aam.json` per asset (format: `refs/manifest.md`) plus `index.json`.
Add `--platform claude` (or `chatgpt-enterprise`, `microsoft-copilot`, `google-gemini`) when loose
skill folders or artifacts can't name their source.

## Phase 3 — Review and approve (STOP)

Show the user the index table: asset, source, Sigma target, fidelity, gap count,
sensitive findings. Then:

- **Sensitive findings** (emails, keys, tokens in instructions or artifacts): show
  the asset and kind, never the values. Nothing with findings is built or packaged
  until the user has reviewed it.
- Agree which assets to migrate and confirm each target. Users often skip stale
  GPTs; `ai-assessment` ranks them if the estate is large.
- Set `targets.sigma.status` to `approved` (or `skipped`) in each manifest.

Do not continue without this approval.

## Phase 4 — Find the data

For each approved asset, find the warehouse tables it should answer from:

1. Read the instructions, knowledge files and artifact datasets for subject terms.
2. Sigma MCP `search` for matching tables/data models; `describe` the candidates to
   get **exact** column names. Never invent columns.
3. Confirm the choice with the user, then record it in the manifest's
   `data_dependencies` (`{kind: live, connection, path, columns}`).
4. Knowledge files (see `refs/mapping.md`):
   - `structured` (CSV/XLSX): propose loading to the warehouse first; it then
     becomes a data source. Until loaded, report it as a gap.
   - `unstructured` + `inline` (short .md/.txt): fold into the rewritten instructions.
   - `unstructured` + `search-service` (PDF/DOCX): needs a warehouse search service
     or a doc-store MCP connector; report as a gap if neither exists.
   - `code`: cannot run in a Sigma agent; report it.
5. **Tools.** For each source tool and tool intent, decide with the user what it becomes
   (`refs/tools.md`): an `mcp-connector` (needs an admin-registered connector), a
   `search-service`, a `warehouse-agent`, an `action`, or a gap. Write the ones that exist
   in Sigma to `./ai-migration/tools/<asset-id>.json`. No placeholder IDs: a tool that doesn't
   exist yet stays a gap until it does. To find real IDs, run
   `python3 scripts/find-agent-tools.py` (read-only): it lists the MCP connectors, warehouse
   agents and search services already attached to agents in the org (there is no API that
   lists connectors; see `refs/tools.md` › *Finding a connectorId*).

## Phase 5 — Rewrite instructions (agents)

Follow `refs/instruction-rewrite.md`. Save the result as
`./ai-migration/instructions/<asset-id>.md`. Keep the role, rules, tone and output
format. Remove or remap vendor tools (web search, code interpreter, canvas,
"artifacts", GPT/Claude/Copilot self-references). Show the user a diff of what
changed and why.

## Phase 6 — Generate

**Pick the path by tools.** The MCP `build_workbook` SDK can only create `action`
tools. If the tools file has any `mcp-connector`, `warehouse-agent` or `search-service`
tool, use the code representation: either the REST path below with `--tools-file`, or
build with MCP and then attach the tools with `scripts/add-agent-tools.py` (Phase 7).

**Agents — MCP path** (no tools, or action tools added afterwards)
```bash
python3 scripts/build-agent-program.py --manifest ./ai-migration/manifests/<id>.aam.json \
  --source "table:<inodeId>:Order lines" [--source "datamodel:<dataModelId>:<elementId>:Customers"] \
  --instructions-file ./ai-migration/instructions/<id>.md \
  --name "<agent name>" --workbook-name "<workbook name>" --out ./ai-migration/programs/<id>.py
```
Submit the program with Sigma MCP `build_workbook` (target from `<id>.py.target.json`),
then `scripts/record-build.py` with the returned workbookId and URL (exactly as
returned) and the agent ID from MCP `describe` (type `workbook`). `add_chat` creates
the agent with its chat element; the table is the agent's data source.

**Agents — REST path** (code representation; any tool kind)
```bash
python3 scripts/build-agent-spec.py --manifest ./ai-migration/manifests/<id>.aam.json \
  --name "<agent name>" --workbook-name "<workbook name>" \
  --table <connectionId>:DB.SCHEMA.TABLE --columns "EXACT,COLUMN,NAMES" \
  --instructions-file ./ai-migration/instructions/<id>.md \
  [--tools-file ./ai-migration/tools/<id>.json] \
  --folder-id <folderId> --out ./ai-migration/specs/<id>.workbook.json
```
Repeat `--table/--columns` for each source. The agent is a read-only analyst (no
`tools`). Add tools only when the user asks and they exist in Sigma: `mcp-connector`
for registered connectors, `action` tools with `requiresApproval: true` for any write
(`agents.md` › *Tool kinds*).

**Dashboards** — follow `refs/dashboards.md`: the manifest's `artifact.charts` and
`hardcoded_datasets` give chart type, fields and the data to map. Write the mapping
(artifact dataset and field to warehouse table and column or formula; schema in the script's
`--help`, examples in `fixtures/dashboard-mappings/`), then generate the spec:
```bash
python3 scripts/build-dashboard-spec.py --manifest ./ai-migration/manifests/<id>.aam.json \
  --mapping ./ai-migration/mappings/<id>.mapping.json --folder-id <folderId> \
  --workbook-name "<workbook name>" --out ./ai-migration/specs/<id>.workbook.json
```
Show the user the Skipped and Notes lists it prints, then dry-run with `scripts/post-workbook.py`.
For what the mapping can't express, use the `sigma-workbooks` skill or Sigma MCP `build_workbook`.

**Apps** — follow `refs/apps.md`:
```bash
python3 scripts/app-package.py --manifest <app>.aam.json --mapping data-mapping.json \
  --strip-data [--screenshot app.png] --purpose "..." --inputs "a;b;c" --out ./ai-migration/app-package/<id>
```

## Phase 7 — Build (STOP before creating)

1. Show the user what will be created (workbook names, data sources, where it
   lands). Create only after they say yes.
2. MCP: submit each program to `build_workbook` (`target.type: new` once, then
   `existing` with the returned workbookId for any fix). A typecheck error ran
   nothing; fix and resubmit. Record with `scripts/record-build.py`.
   To change an agent's instructions after the build, edit it in place in a
   `build_workbook` program (`sigma.workbook.get_agent(<agent id>).set_instructions(...)`).
   Rerunning the generated program on an existing workbook adds a second agent with the
   same name; the old one stays and the SDK can't delete it (only a code-rep PUT can).
3. REST: dry-run first (`scripts/post-workbook.py --spec <spec> --dry-run`), fix shape
   errors against the live OpenAPI, then create with `--manifest <manifest>`.
4. Tools on an MCP-built workbook:
   `python3 scripts/add-agent-tools.py --workbook-id <id> --agent "<agent id or name>" --tools-file ./ai-migration/tools/<id>.json --manifest <manifest>`
   (Or, with the code-rep MCP server connected instead of REST credentials, add
   `--format mcp --from-file <getWorkbookSpec result>` and apply `after.json` with
   `verifyWorkbookSpec` then `updateWorkbookSpec`.)
   It reads the code representation and writes `before.json` / `after.json` without
   changing anything. Show the user the summary, then rerun with `--apply`. PUT replaces
   the whole document; every run also keeps `before.v<version>.json`, never overwritten,
   as the rollback copy, and `--apply` reads the workbook back and fails if the agent or
   elements differ from what was sent. If the summary lists
   "GET dropped features", the PUT would delete them: stop and show the user; `--force`
   only after they decide (rebuild the feature after, or work on a copy). A linked input
   table's carried-over columns come back empty after a PUT (tested); don't `--force` those.
5. **Write tools** (`insert-rows` / `update-rows` actions): the target input table must
   exist (code rep can't create one in an MCP-built workbook; add it with `build_workbook`)
   and its data-entry permission must allow published use, or the agent's write fails with
   "Manual commit is not enabled for this input table". Set it with the MCP SDK
   (`set_edit_mode("published-all-users")` or `"published-explore"`) or in the UI
   (element menu › Set data entry permission). Pass `--data-source <inputTableId>` so the
   agent can query the table and confirm the row landed.
6. Hand the admin the connector checklist and grant plan from Phase 9: MCP
   connectors are added by an admin, granted **Can use**, and each user signs in.

## Phase 8 — Validate

- **Look**: Sigma MCP `screenshot` of each workbook, or export its pages as PNG over REST
  (`refs/dashboards.md` step 5). Do this even when every value matches.
- **Agents**: Sigma MCP `list_workbook_agents`, then `call_agent` with every golden
  prompt (over REST: `POST /v2/workbooks/{id}/agents/{agentId}` with
  `{"messages": [{"role": "user", "content": "…"}]}`). Answers can vary between runs: ask a
  failing prompt twice more before calling it broken. Compare with the captured answers for substance (right numbers, right
  entities, same rules applied), not wording. Record each result in the manifest's
  `validation.golden_prompts[].result` with `scripts/record-validation.py`.
- **Dashboards**: query the rebuilt element (MCP `query`, or over REST
  `POST /v2/workbooks/{id}/export` then `GET /v2/query/{queryId}/download`; see
  `refs/dashboards.md`), save as CSV, then
  `python3 scripts/compare-values.py --manifest <m> --dataset <name> --actual result.csv --key x=X --map y=Y`.
  Repeat `--key` for data keyed by more than one field; text fields can be mapped too.
  Default is exact match. A difference can be real data change since the chat ran;
  show it to the user rather than tweaking the build to match a stale snapshot.
- Set status to `verified` only when every check passes or the user accepts the
  remaining differences.
- Also ask one question each agent should refuse or redirect (a removed tool, like
  "open a ticket"), and check it says so instead of pretending.
- For each attached tool, ask one question that should make the agent use it and check
  that it did (the `call_agent` output lists its tool calls: `CUSTOM_…` for actions,
  `analyze_with_cortex_…` for warehouse agents, `<name>_mcp` for connectors).
- `mcp-connector` calls never ask for approval (`requiresApproval` is action-only). If a
  connector can write, check that the instructions make the agent ask first, and list it in
  the report.
- **`requiresApproval` is not enforced through the API.** `call_agent` ran an
  approval-gated `insert-rows` tool straight away (the row landed). Check the approval
  prompt in the workbook's chat panel instead: it shows a card with **Skip** and
  **Approve**. Skip once (the table gains no row), approve once (exactly one row), and
  query the table after each. Tell the user that
  anything calling the agent through the API or MCP can write without asking.

**To repeat these checks** (after a plugin change, or nightly), put the elements and prompts in a
config and run `python3 scripts/live-check.py --config ./ai-migration/live-check.json`. It compares
charts with expected-values elements, asks each prompt once and re-asks only failures, and stops at
`--max-exports` and `--max-agent-calls`. It never creates or deletes a workbook. Agent calls use
AI credits: tell the user how many before you run them. Add `--tiers dry-run` to only validate specs.

## Phase 9 — Report and keep

```bash
python3 scripts/gap-report.py ./ai-migration/manifests --out ./ai-migration/report.md
```
The report lists results, gaps per asset, the MCP connector checklist, the grant
plan, sensitive findings and remaining work. Suggest committing `manifests/`,
`instructions/`, `specs/` and `app-package/` to Git: that set is the provider-neutral
record that makes the next migration a no-op.

## Rules

- Read-only until Phase 7, and nothing is created without the user's yes.
- Never export, copy or print credentials. Connectors are re-authorized in Sigma.
- Never invent warehouse tables or columns; every one comes from MCP `describe`
  or the user.
- Never present partial fidelity as complete. Every gap goes in the report.
- Keep the original export untouched; write all outputs under `./ai-migration/`.
