# Exporting from Claude (Team / Enterprise)

Status as researched December 2026; confirm against Anthropic's help center.

| Asset | How to export | Reader support |
|---|---|---|
| **Skills** | Download each custom skill (SKILL.md folder or zip). There is no bulk export of org skills. | Skill folder or zip |
| **Plugins** | Copy the plugin folder: `.claude-plugin/plugin.json`, `skills/`, `.mcp.json`. | Plugin folder; MCP servers become connector checklist items |
| **Projects** | Primary Owners: org data export; Enterprise Compliance API covers projects and attachments. Or copy project instructions and download files by hand. | Save instructions as a SKILL.md (frontmatter `name`, `description`) with the files next to it |
| **Artifacts** | Org exports list artifacts as links only. Docs/Slides export to Word, PDF, Markdown, PowerPoint. Code/web/React artifacts: copy the code into `.jsx`/`.html` files. | Artifact |
| **MCP connectors** | URLs are known; credentials never export. | Listed in the connector checklist |

## Tips
- Project instructions are skills in all but name: wrap them in a SKILL.md so they
  read like any other skill.
- Artifacts copied out of chats usually include sample data the user pasted in. Expect
  sensitive findings.
- Skills built for Claude Code often lean on `scripts/`. Those can't run in a Sigma
  agent; the gap report says so.
