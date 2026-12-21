# Exporting from Microsoft Copilot

Status as researched December 2026; confirm against Microsoft Learn.

| Asset | How to export | Reader support |
|---|---|---|
| **M365 declarative agents** | The app package holds `declarativeAgent.json` (instructions, conversation starters, capabilities, actions; schema 1.9 adds `agent_skills`). | `declarativeAgent.json`, or a folder with it plus instruction/plugin files |
| **Copilot Studio agents** | VS Code extension or `pac copilot` clone gives YAML: `agent.mcs.yaml`, `topics/`, `actions/`, `knowledge/`. Or export a solution .zip (instructions included; add topics/flows to the solution first). | Folder with `agent.mcs.yaml` |
| **Knowledge files** | Microsoft's docs and community reports disagree on whether uploaded files export with the solution. Download them separately to be safe. | Put them in `knowledge/` |
| **SharePoint / Graph knowledge** | The manifest holds pointers (site IDs, URLs), not content. | Becomes a "route through an M365 MCP connector" gap |
| **API plugins / connectors / flows** | Export as separate solution objects; auth must be rebuilt. | Listed as gaps |

## Tips
- Topics and Power Automate flows are dialog and workflow logic with no Sigma
  equivalent; only simple scheduled patterns map to automated actions.
- Declarative agent instructions can point at a file (`$[file('instructions.txt')]`):
  include that file in the export folder.
