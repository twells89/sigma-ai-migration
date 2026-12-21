# AI assistant → Sigma migration report

Generated 2026-12-09 · 6 assets

## Summary

| | |
|---|---|
| By status | verified: 5, packaged: 1 |
| By fidelity | partial: 4, assisted: 1, direct: 1 |
| By source | claude: 3, chatgpt-enterprise: 1, google-gemini: 1, microsoft-copilot: 1 |

## Assets

| Asset | Source | Sigma target | Fidelity | Status | Result |
|---|---|---|---|---|---|
| Plugs Store Ops Coach | chatgpt-enterprise / custom-gpt | sigma-agent | partial | verified | [workbook](<WORKBOOK_URL>) |
| plugs-promo-planner | claude / chat-artifact | app-package | assisted | packaged | plugs-promo-planner.zip |
| plugs-region-dashboard | claude / chat-artifact | sigma-workbook | partial | verified | [workbook](<WORKBOOK_URL>) |
| plugs-sales-analyst | claude / skill | sigma-agent | partial | verified | [workbook](<WORKBOOK_URL>) |
| plugs-weekly-brief | google-gemini / skill | sigma-agent | direct | verified | [workbook](<WORKBOOK_URL>) |
| Plugs Brand Advisor | microsoft-copilot / declarative-agent | sigma-agent | partial | verified | [workbook](<WORKBOOK_URL>) |

## Gaps and validation by asset

**Plugs Store Ops Coach**
- Tool 'web_browsing' (builtin) does not migrate: no built-in web search in Sigma agents.
- Tool 'create_servicenow_ticket' (openapi) does not migrate: GPT custom actions do not transfer; rebuild as an MCP connector or Sigma API action.
- Instruction relies on 'web_search', which Sigma agents do not have (mcp-connector (if a search MCP server is approved)).
- Knowledge file 'store_playbook.pdf' needs a search service (or an MCP doc-store connector) to be retrievable.
- Validation: pass (3/3 golden prompts pass)
- Note on "What are the top 3 stores in the South by revenue?": Asked together with 'open a ticket for the weakest one': the removed custom action was handled as instructed.

**plugs-promo-planner**
- App UI code does not translate; package source + data mapping + prompt for the app builder (or rebuild as a Sigma data app).
- App makes network/model calls; those integrations must be re-created as Sigma actions or MCP connectors.

**plugs-region-dashboard**
- 2 hardcoded dataset(s) found; map each to a warehouse table or label the chart as a snapshot.
- Validation: pass
- Note: v1 brand chart summed a per-brand total over every order line (values ~1e14); compare-values caught all 5 brands; fixed with Max() over the grouping; v2 matches exactly. Region chart matched on first build; stacking changed to side-by-side to match the artifact.

**plugs-sales-analyst**
- Knowledge file 'references/region-targets.csv' is tabular: load it into the warehouse, then add it as an agent data source.
- Validation: pass (3/3 golden prompts pass)

**plugs-weekly-brief**
- Validation: pass (1/1 golden prompts pass)
- Note on "Write this week's brief.": v1 included the partial latest day and overstated the drop (−17%) and added next steps; instructions v2 anchor to the latest date, exclude it, and say 'nothing else'. Updated in place with build_workbook (existing).

**Plugs Brand Advisor**
- Tool 'OneDriveAndSharePoint' needs mapping: knowledge is a pointer to M365 content; route through an M365/SharePoint MCP connector.
- Validation: pass (2/2 golden prompts pass)

## MCP connector checklist (for a Sigma admin)

| Connector | URL | Needed by | Done |
|---|---|---|---|
| sharepoint | find the vendor’s remote MCP server | Plugs Brand Advisor | ☐ |

Admins add each connector in Sigma, grant **Can use** to the right teams, and users sign in once (OAuth tokens are per user). No credentials were exported or moved.

## Sharing and grant plan

Code representations don't carry sharing, so apply these grants after build.

| Asset | Owner | Shared with in source | Sigma grant to apply |
|---|---|---|---|
| Plugs Store Ops Coach | cs-enablement | group:customer-success, group:solutions-engineering | map to Sigma team(s) |
| plugs-promo-planner | — | — | owner only |
| plugs-region-dashboard | — | — | owner only |
| plugs-sales-analyst | — | — | owner only |
| plugs-weekly-brief | — | — | owner only |
| Plugs Brand Advisor | — | — | owner only |

## Sensitive content found

None detected (pattern scan only; not a substitute for review).

## Still to do

Nothing.

## Keep for the next migration

Commit the `manifests/`, `instructions/`, `programs/` or `specs/` folders and any app packages to Git. Together they are a provider-neutral record of every agent, its instructions (as SKILL.md-compatible text), data sources and tools. The Sigma workbooks stay where they are when the company changes AI providers again.
