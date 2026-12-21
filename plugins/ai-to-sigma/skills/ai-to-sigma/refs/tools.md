# Agent tools: what builds where

A Sigma workbook agent can have four kinds of tools. **The MCP `build_workbook` SDK can
only create `action` tools** (`chat.add_agent_action`); its instruction chips accept
actions and elements, nothing else. The other three kinds exist only in the code
representation, so they need the REST path.

| Tool kind | What it does | MCP build | Code rep |
|---|---|---|---|
| `action` | Runs workbook effects: set a control, navigate, insert/update rows | yes | yes (live-tested) |
| `mcp-connector` | Calls a remote MCP server an admin registered in Sigma | **no** | yes (live-tested) |
| `warehouse-agent` | Calls an agent that lives in the warehouse (e.g. a Snowflake Cortex agent) | **no** | yes (live-tested) |
| `search-service` | Searches a warehouse search service (e.g. Cortex Search over documents) | **no** | yes (live-tested) |

## Which path to use

- **No tools, or only action tools:** MCP path (`build-agent-program.py`) is fine.
- **Any other tool, new workbook:** REST path. `build-agent-spec.py --tools-file …`, then
  `post-workbook.py` (dry run first).
- **Any other tool, workbook already built through MCP:** `add-agent-tools.py`. It reads the
  code representation, adds the tools to the agent, and writes it back. Read-only unless
  `--apply`; it saves the original as `before.json` for rollback and refuses to PUT when the
  GET reported dropped features (`warnings`) or the workbook has element kinds it hasn't been
  checked against, unless `--force`.

- **Code-rep MCP server** (`getWorkbookSpec` / `verifyWorkbookSpec` / `createWorkbookFromSpec` /
  `updateWorkbookSpec`, OAuth, no API token): same scripts with `--format mcp`.
  `build-agent-spec.py --format mcp` writes the create arguments; for an existing workbook,
  save the `getWorkbookSpec` result and run `add-agent-tools.py --format mcp --from-file it.json`,
  then verify, update (full replacement) and read back.

Either way, the agent sees each tool by name and description, and the scripts add a
"Tools available" section to the instructions using the `@tool("toolId")` reference syntax.

## Mapping source tools

| In the source | Sigma tool | Where the IDs come from |
|---|---|---|
| Claude/ChatGPT plugin MCP server (remote URL) | `mcp-connector` | An admin adds the server as an MCP connector in Sigma; use its connector ID (see *Finding a connectorId* below; a made-up ID is rejected) |
| Named app in instructions (Salesforce, Jira, ServiceNow, Gong…) | `mcp-connector`, if the vendor has a remote MCP server and an admin registers it | Same |
| Custom GPT action / Copilot API plugin (OpenAPI) | `mcp-connector` if an MCP server exists for that API; otherwise a gap | Same |
| Knowledge files: PDFs, docs | `search-service` over the documents, once indexed in the warehouse | Connection ID and path of the search service, from MCP `search`/`describe` or the data team |
| "Code interpreter" / heavy analysis | `warehouse-agent`, if the warehouse already has one; otherwise formulas and the agent's own queries | Connection ID and path of the warehouse agent |
| "Log it", "update the status", "fill in the form" | `action` with an `insert-rows`/`update-rows` effect on an input table (`requiresApproval: true`) | Element IDs from the workbook |
| Local stdio MCP servers, web search, image generation | none: report as a gap | — |

Only attach a tool once it exists in Sigma. A tools file with a placeholder ID is
rejected by the scripts on purpose.

## Finding a connectorId (and warehouse agent paths)

There is no public API that lists MCP connectors. A connector is an inode of type
`mcpConnector`: `GET /v2/files/{id}` refuses it ("inodeId is not for a table, folder,
symlink, or document. It is of type: mcpConnector"), `/v2/files?typeFilters=` has no type
for it, and `/v2/api-connectors` is a different feature (HTTP API connectors). So:

1. Run `python3 scripts/find-agent-tools.py` (read-only). It reads every workbook with an
   agent and lists each `mcp-connector`, `warehouse-agent` and `search-service` tool already
   in use, with its `connectorId` or connection + path.
2. If the connector you need isn't listed, an admin adds it in Sigma and attaches it to one
   agent in the UI (a throwaway workbook is fine); rerun the script to read its ID.
3. Warehouse agents and search services can also come from the data team: the connection ID
   (MCP `search`/`describe` show it on any table) plus the object's `DB.SCHEMA.NAME`.

## Confirmed live (December 2026)

Tested with `add-agent-tools.py` (PUT) and `build-agent-spec.py` + `post-workbook.py`
(POST), then read back and called with MCP `call_agent`.

**Endpoints.** `GET /v2/workbooks/{id}?includeContents=true` returns `contents` and
`documentVersion` at the top level. `PUT /v2/workbooks/{id}/contents` takes
`{contents, documentVersion?}` and replaces everything; with `documentVersion` it fails if
the workbook changed since. `POST /v2/workbooks` with `dryRun: true` validates without
saving (`workbookId: null`) and does check column references (`Dependency not found`).
The `/v2/workbooks/spec` routes are deprecated.

**GET `warnings`.** The GET response has a top-level `warnings` list when it dropped
something it can't express, e.g. `Dropping series style on element ...: not yet supported
by the API.` (absent when nothing was dropped). A PUT of that body deletes what was dropped.
29 of 55 agent workbooks in the test org had warnings. `add-agent-tools.py` prints them and
refuses `--apply` unless `--force`.

**Shapes as Sigma stores them** (readback, exact):
```json
{"toolId": "github", "kind": "mcp-connector", "connectorId": "<inode id>", "name": "GitHub"}
{"toolId": "cortex", "kind": "warehouse-agent", "connectionId": "<connection id>",
 "path": ["DB", "SCHEMA", "AGENT_NAME"], "description": "optional; kept on readback"}
{"toolId": "playbook", "kind": "search-service", "connectionId": "<connection id>",
 "path": ["DB", "SCHEMA", "SEARCH_SERVICE_NAME"], "description": "optional; kept on readback"}
{"toolId": "set-region", "kind": "action", "name": "...", "description": "...",
 "steps": [{"kind": "effect", "effect": "set-control-value", "control": "<controlId>",
            "value": {"type": "agent-input", "inputName": "region"}}]}
```
Tools made in the UI have no `description` on `mcp-connector` or `warehouse-agent`, and the
UI gives them random `toolId`s; readable ones like `github` round-trip fine.

**What the agent model sees.**
- `action` → a function named `CUSTOM_<name with dashes>`. Agent inputs arrive as
  `scoped-var-<inputName>`; for a list control the value is an array (`["West"]`).
  `set-control-value` takes the control's `controlId` (the code-rep `controlId`, e.g.
  `store-region`), not its element ID.
- `warehouse-agent` → `analyze_with_cortex_<PATH LEAF>(question)`. The tool is labeled with
  the last part of its path, whatever `name` you set.
- `mcp-connector` → one function `<name>_mcp(queryText)`: Sigma sends a natural-language
  request to the connector and returns a summary. The model doesn't see the server's
  individual tools.
- `search-service` → `SEARCH_<PATH LEAF>(query)`, labeled with the full `DB.SCHEMA.NAME`.
  It returns the service's search column (e.g. `CONTENT`) with scores, not the attribute
  columns. Sigma's connection role needs `USAGE` on the service
  (`GRANT USAGE ON CORTEX SEARCH SERVICE ... TO ROLE <role>`; find the role from the
  connection's user: `GET /v2/connections/{id}` gives `user`, Snowflake `SHOW USERS` gives
  its `default_role`).
- A write action returns the new row's ID (`insertRows[0].<id>: <row id>`).

**Approval.** `requiresApproval` exists only on `action` tools, and it is **not enforced
through the API**: `call_agent` (MCP / REST) ran an `insert-rows` tool with
`requiresApproval: true` without asking, and the row landed. It is a chat-panel feature:
there the tool shows a card ("Insert row(s) into ‘Store follow-ups’") with **Skip** and
**Approve**. Verified 2026-12-09: Skip left the table unchanged (2 rows), Approve added
exactly one row (2 → 3), and the agent reported each outcome correctly. An `mcp-connector` call runs without asking, whatever the
connector can do. If the source tool could write (create a
ticket, post a message), say in the instructions that it must ask the user first, and prefer a
connector configured for read-only use. Report this in the gap report.

**Column formulas.** POST accepts `[TABLE/RAW_COLUMN]`; Sigma stores the display name
(`[TABLE/Order Number]`). Column IDs are kept as sent.

**Write tools and input tables.**
- Code rep for an empty input table: `{"kind": "input-table", "source": {"kind": "empty",
  "connectionId": ...}, "inputMode": ..., "name": ..., "columns": [{"id", "type", "name"}]}`.
  `insert-rows` `values` are keyed by those column IDs.
- An input table built by MCP starts with data-entry permission `draft`. An agent write then
  fails with `Manual commit is not enabled for this input table` (agents run against the
  published version). Setting `set_edit_mode("published-all-users")` through the MCP SDK fixed
  it; the GET then showed `inputMode: view` instead of `edit`.
- A PUT of the whole document kept the input table's rows and its data-entry permission, and
  agent writes still worked after it. So `input-table` is on `add-agent-tools.py`'s safe list
  (linked input tables untested).
- An MCP `build_workbook` edit on a workbook with code-rep tools kept those tools.
- **Linked input tables.** Code rep: `{"kind": "input-table", "source": {"kind": "linked",
  "from": "<parent table element>"}, "columns": [{"id", "key": "inode-.../COL", "name"},
  {"id", "formula": "[Parent/Col]", "name"}, {"id", "type", "name"}]}`; the readback has no
  `connectionId` on a linked source. MCP `add_linked_input_table` writes through the parent's
  connection (it must allow write-back) and failed with "this table's source has no
  connection that supports input tables" when the parent table was created in the same
  program; creating the parent first, then the linked table in a second `build_workbook`
  call, worked. `add-agent-tools.py` reports these as `input-table:linked`, outside the safe
  list.
- **A PUT breaks a linked input table's carried-over columns.** Tested 2026-12-09 with a PUT
  of the unchanged document: the key column, the editable column's value and the
  data-entry permission survived, but the column brought across from the parent
  (`[Stores/Store Name]`) came back empty on all 15 rows. The readback also moved
  that column after the editable one, which `add-agent-tools.py`'s readback check reported.
  For workbooks with linked input tables, add agent tools another way (MCP for action tools,
  or a copy of the workbook), or re-add the carried-over columns with MCP
  `add_source_column` after the PUT (delete the broken column first; that restored all 15
  names). The GET shows a working and a broken carried-over column identically
  (`{"formula": "[Parent/Col]"}`) and reports no `warnings`, so neither the warnings guard
  nor the readback check can see the damage: query the column after any PUT.
- `add-agent-tools.py --data-source <elementId>` adds the input table to the agent's
  `dataSources` so it can read back what it wrote.

## Tools file format

A JSON list, one object per tool, in code-rep shape
(`sigma-authoring › sigma-workbooks › reference/specification/agents.md` is the authority):

```json
[
  {"toolId": "servicenow", "kind": "mcp-connector", "name": "ServiceNow",
   "connectorId": "<connector inode id>"},
  {"toolId": "store-playbook", "kind": "search-service",
   "connectionId": "<connection id>", "path": ["DB", "SCHEMA", "STORE_PLAYBOOK_SEARCH"],
   "description": "Search the store operations playbook"},
  {"toolId": "log-followup", "kind": "action", "name": "Log a follow-up",
   "description": "Record a store follow-up. Pass the store name as `store` and the note as `note`.",
   "requiresApproval": true,
   "steps": [{"kind": "effect", "effect": "insert-rows", "tableElementId": "followups",
              "values": {"store": {"type": "agent-input", "inputName": "store"},
                         "note": {"type": "agent-input", "inputName": "note"}}}]}
]
```

Rules the scripts enforce: unique `toolId`s; required fields per kind; no placeholder IDs;
any write (`insert-rows`, `update-rows`, `delete-rows`) asks for approval first.
`set-control-value` needs the target control's `controlId` (read it from the GET).

## After attaching
Re-run the golden prompts, plus one prompt per tool that should make the agent use it,
and one it should refuse. Record each with `record-validation.py`. Remember the agent
can only use a connector the chatting user has **Can use** access to.
