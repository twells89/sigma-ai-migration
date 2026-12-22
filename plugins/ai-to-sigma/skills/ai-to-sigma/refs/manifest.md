# AI Asset Manifest (AAM) v0.1

One JSON file per asset, written by `scripts/read-exports.py` and updated by the
later phases. It is the provider-neutral record of the asset: what it was, what it
became in Sigma, and what didn't move. Validate with `scripts/validate-manifest.py`.

```json
{
  "aam_version": "0.1",
  "asset": {
    "id": "chatgpt-enterprise-account-health-analyst-8ad468",
    "name": "Account Health Analyst",
    "type": "agent",
    "source": { "platform": "chatgpt-enterprise", "kind": "custom-gpt", "id": "g-7xQ2demo1",
                "path": "/…/gpt.json", "exported_at": "2026-12-09", "owner": "cs-ops-owner" }
  },
  "description": "…",
  "instructions": {
    "text": "original instructions, verbatim",
    "skill_md": "path to SKILL.md when the source was a skill",
    "chars": 412,
    "tool_intents": [{ "intent": "web_search", "sigma_target": "…", "status": "gap" }],
    "vendor_references": ["GPT"]
  },
  "conversation_starters": ["…"],
  "knowledge": [{ "file": "usage_by_account.csv", "class": "structured", "target": "warehouse", "bytes": 64 }],
  "tools": [{ "name": "create_zendesk_ticket", "protocol": "openapi", "status": "gap", "reason": "…" }],
  "artifact": null,
  "data_dependencies": [{ "kind": "live", "connection": "<id>", "path": ["DB","SCHEMA","TABLE"], "columns": ["…"] }],
  "governance": { "owner": "…", "shared_with": ["group:customer-success"], "sensitive_findings": [] },
  "targets": {
    "sigma": { "kind": "sigma-agent", "fidelity": "partial", "gaps": ["…"],
               "workbook_id": null, "workbook_url": null, "app_package": null, "status": "planned" }
  },
  "validation": { "golden_prompts": [{ "prompt": "…", "expected": null, "result": null }],
                  "last_run": null, "result": null, "value_checks": [] },
  "notes": []
}
```

## Enumerations

`asset.id` ends in a hash of the asset's path from the export folder's own name down. Moving the
export keeps its ids; renaming the folder, or reading a subfolder on its own, changes them.
`instructions.tool_intents[].negated` marks a tool the instructions only ever rule out: reword it, but
it isn't a gap.

| Field | Values |
|---|---|
| `asset.type` | `agent`, `skill`, `knowledge`, `artifact-dashboard`, `artifact-app`, `tool`, `workflow`, `interop` |
| `source.platform` | `chatgpt-enterprise`, `claude`, `microsoft-copilot`, `google-gemini`, `agent-skills` (unknown vendor), `unknown` |
| `knowledge[].class` | `structured`, `unstructured`, `code`, `unknown` |
| `knowledge[].target` | `warehouse`, `search-service`, `inline`, `review` |
| `targets.sigma.kind` | `sigma-agent`, `sigma-workbook`, `app-package`, `sigma-mcp-connector`, `sigma-automated-action`, `warehouse-or-search-service`, `none`, `review` |
| `targets.sigma.fidelity` | `direct`, `partial`, `assisted`, `manual`, `n/a` |
| `targets.sigma.status` | `planned` → `approved` → `built` → `verified`; or `packaged` (the app builder), `skipped`, `failed` |

## Rules

- `instructions.text` is always the **original** text. The rewritten version lives in
  `./ai-migration/instructions/<id>.md`, so the source stays auditable.
- `sensitive_findings` holds counts by kind only, never the values.
- Credentials never appear anywhere in a manifest.
- Add fields freely under `notes` or new keys; readers ignore what they don't know.

## Why it matters

The instructions are SKILL.md-compatible text, and the Agent Skills format is read by
ChatGPT, Claude, Copilot and Gemini alike. With the manifests, the rewritten
instructions and the workbook specs in Git, a future AI-provider change means pointing
the new assistant at the same Sigma workbooks (via the Sigma MCP server), not
rebuilding them.
