# Source → Sigma mapping

| Source asset | Sigma target | Fidelity | What doesn't move |
|---|---|---|---|
| SKILL.md skill (Claude, ChatGPT plugin skill, Gemini skill) | Workbook agent + chat element | direct | `scripts/` can't run in an agent; vendor tool references need rewriting |
| Custom GPT (instructions, knowledge, starters) | Workbook agent; starters become the greeting and golden prompts | direct (instructions) / partial (knowledge) | Custom actions; model choice (Sigma uses its configured provider) |
| Gem | Workbook agent | direct | Gem tools (Canvas, Deep Research) |
| M365 declarative agent | Workbook agent | partial | SharePoint/Graph knowledge is pointers only; API plugins |
| Copilot Studio agent | Workbook agent (instructions) | partial | Topics, triggers, Power Automate flows |
| Gemini Enterprise no-code agent | Workbook agent | manual | No documented export: capture instructions by hand |
| BigQuery data agent (JSON) | Workbook agent on the same BigQuery tables | partial–direct | Agent-specific glossary features |
| Knowledge: CSV/XLSX | Warehouse table → agent data source | partial | Must be loaded first; freshness is now the owner's call |
| Knowledge: PDF/DOCX | Search-service tool or doc-store MCP connector; short text inlined | partial | Needs indexing outside Sigma |
| Chart/dashboard artifact | Workbook (charts, KPIs, tables) | partial | Embedded data must be mapped to tables; styling approximated |
| Interactive artifact / chat app | App package → Sigma data app | assisted | UI code; browser-only state becomes input tables |
| MCP server (remote) | Sigma MCP connector + `mcp-connector` agent tool (code rep only; see `refs/tools.md`) | direct (config) | Credentials: users sign in again |
| MCP server (local stdio) | — | gap | Sigma connectors need a remote URL |
| OpenAPI actions, Copilot API plugins | MCP connector, Sigma Call API action, or warehouse procedure | partial / manual | Credentials; OpenAPI → MCP wrapping is separate work |
| Workflows (Agent Builder code, Copilot flows) | Automated actions (schedule + call agent) | manual | Multi-step branching logic |
| Conversation history / memory | Not migrated | n/a | Archive in the source's compliance export |
| Sharing | Grant plan applied by an admin | manual | Code representations don't carry sharing |

## Tool intents found in instructions

| Intent | Sigma answer |
|---|---|
| Web search / browsing | None built in. Gap, or an approved search MCP connector |
| Code interpreter / "run Python" | Sigma formulas, a Python element, or a `warehouse-agent` tool |
| Charts / dashboards / canvas / artifacts | Workbook elements next to the chat |
| File search / knowledge | Agent data sources (tables) or a `search-service` tool |
| Named apps (Salesforce, Jira, Gong…) | `mcp-connector` tool once an admin registers the connector |
| Image generation, memory | Gap |

Sigma agents only use tools the **chatting user** has permission for. Mention it
when the source agent ran with a shared service credential: access gets stricter,
which is usually what security wants.
