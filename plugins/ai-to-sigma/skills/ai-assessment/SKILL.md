---
name: ai-assessment
description: >-
  Read-only inventory of a company's AI-assistant estate (ChatGPT custom GPTs and
  skills, Claude skills, plugins and artifacts, Copilot agents, Gemini Gems and
  skills), scored for migration to Sigma and ranked into waves. Use before
  ai-to-sigma when there are many assets, or when someone asks how much of their
  AI-assistant work could move to Sigma.
user-invocable: true
---

# AI assistant estate assessment (read-only)

Never executes source code, calls a network, or writes to Sigma. Hands the chosen
assets to `ai-to-sigma`.

## Phase 0 — Intake
Collect exports as described in `../ai-to-sigma/refs/sources/*.md`. Usage data
helps a lot: ChatGPT workspace analytics (GPT usage) or any `name,uses` CSV.

## Phase 1 — Inventory and score
From this skill folder (`[...]` marks optional arguments; drop the brackets when you use them):
```bash
python3 scripts/assess.py ./ai-migration/exports --out ./ai-migration/assessment [--usage usage.csv] [--platform claude]
```
Each asset gets a Sigma target, fidelity, gaps, an effort score and a wave:

- **Wave 1 — direct**: instructions-only skills and agents. Minutes each.
- **Wave 2 — partial**: needs data loading, a connector, or tool remapping.
- **Wave 3 — assisted/manual**: chat-built apps (app packages), Copilot topics, workflows.
- **Retire/archive**: unused (with `--usage`) or not migratable (A2A cards).

## Phase 2 — Readout
Present `assessment.md` using `refs/readout.md`. Lead with the count per wave and the
three or four highest-use Wave 1 assets. Flag sensitive content by asset, never by value.

## Phase 3 — Hand off
Agree the first batch (usually Wave 1 plus one dashboard for the demo) and run
`ai-to-sigma` on those exports.
