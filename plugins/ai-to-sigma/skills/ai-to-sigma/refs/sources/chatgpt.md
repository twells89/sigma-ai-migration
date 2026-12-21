# Exporting from ChatGPT Enterprise

Status as researched December 2026. Vendor export surfaces changed several times in
2026; confirm against OpenAI's help center before telling a customer.

| Asset | How to export | Reader support |
|---|---|---|
| **Custom GPTs** | Workspace owners: the Compliance API returns workspace GPT configs (instructions, files, starters, owner, sharing). Builders: copy instructions and download knowledge files from the GPT editor. OpenAI's built-in "migrate to plugin" turns a GPT's instructions into a skill inside a plugin. | JSON config, or a folder with the JSON plus its knowledge files |
| **Plugins / skills** | Skills are SKILL.md folders compatible with the Agent Skills standard; download or copy the folder. | Skill folder or zip; `.codex-plugin/` plugin folder |
| **Workspace agents, Agent Builder workflows** | Agent Builder shut down 2026-11-30; only Agents SDK code exported before then exists. Workspace agents are archive-only. | Capture instructions by hand as a JSON config |
| **Canvas** | No documented export. Copy content out manually. | Save as .md/.html and read as an artifact |
| **Chart code from conversations** | Copy the code block into a `.html`/`.js` file. | Artifact |
| **Apps / connectors / actions** | Configuration is not exported. Inventory name, scopes, owner by hand. | Listed as gaps |

## Dates to watch (confirm per workspace)
- Custom GPTs retire **2026-12-11**; some workspaces have a deferral into Feb 2027
  (OpenAI's pages disagree on the exact day).
- GPT custom actions do not transfer even through OpenAI's own migration.
- Compliance log retention is reported as 30 days: collect continuously.

## What to ask the customer for
1. The GPT configs (Compliance API export or a per-GPT JSON) plus knowledge files.
2. Any plugin/skill folders they created after the GPT migration.
3. 3–5 golden prompts and current answers per GPT, **before** the retirement date.

## Minimal hand-built config (when there's no export)
```json
{ "name": "…", "description": "…", "instructions": "…",
  "conversation_starters": ["…"], "files": [{"name": "file.pdf"}],
  "tools": [{"type": "browser"}, {"type": "python"}], "actions": [{"name": "…"}] }
```
