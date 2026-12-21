# Exporting from Google Gemini

Status as researched December 2026; confirm against Google's help pages.

| Asset | How to export | Reader support |
|---|---|---|
| **Gems → skills** | Google is converting Gems to SKILL.md skills. Download each skill from the Skills page as a .zip; download Gem knowledge files one at a time. | Skill zip |
| **Gemini Enterprise no-code agents** (Workflow Builder, formerly Agent Designer) | No confirmed export. Copy instructions and settings by hand. | Hand-built JSON config (see `chatgpt.md` › minimal config) |
| **BigQuery data agents** | Google's data-agent-deployer sample exports a published agent as JSON. | JSON (`published_context`) |
| **A2A agents** | The agent card describes endpoints and skills, not logic. | Recorded as `interop`; call Sigma agents from Gemini instead of migrating |

## Dates to watch
- Personal Gems became read-only 2026-11-17 and are removed **2026-12-17**.
- Workspace business/enterprise Gems last until at least 2027-03-01.

## Tips
- BigQuery data agents map closely to Sigma agents: same tables, instructions in
  `system_instruction`. Use the referenced tables as the agent's data sources.
