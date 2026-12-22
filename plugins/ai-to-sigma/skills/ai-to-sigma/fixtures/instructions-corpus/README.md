# Instruction rewrite corpus (workstream D)

Fifteen vendor instruction sets with known traps. Each case folder has:

- `source.md`: the vendor instructions.
- `traps.json`: `name`, `exact_shape` (source promised an exact output shape), `relative_dates`,
  `allowed_intents`, and `traps[]` with `kind`, the exact source `phrase`, `action`
  (`remove`, `remap` with a `remap_to` regex, or `keep-verbatim`) and `detect`
  (`code`: the plugin's detection must flag it; `sensitive`: `scan_sensitive` must flag it;
  `none`: no code detects it, see doc gaps; `bug:<name>`: flagged by the matching `test_bug_<name>`).
- `rewrite.md`: the rewrite produced by following `refs/instruction-rewrite.md` literally.

Tests: `tests/test_instruction_rewrite.py`. Everything is synthetic; no real names, URLs or IDs
(emails use `example.com`).

| Case | Platform style | Trap kinds |
|---|---|---|
| 01-web-news-analyst | custom GPT | self-reference, knowledge files, web search, browse, model name |
| 02-code-interpreter-forecaster | custom GPT | code interpreter, Advanced Data Analysis, chart code, uploaded files, strict 3-line format |
| 03-canvas-board-brief | Gem | Canvas, Deep Research, vendor name, required headings |
| 04-artifact-pipeline-review | Claude skill | artifact, attached file, script run, three-sentence shape |
| 05-relative-dates-weekly-pulse | generic | this week, last week, month-to-date, yesterday, "today's date", five-bullet shape |
| 06-exec-digest-strict-shape | M365 Copilot | SharePoint/Outlook/Teams, strict shape, thresholds |
| 07-support-escalation-refusals | custom GPT | Zendesk, refusals, thresholds, email address in instructions |
| 08-policy-buddy-file-links | custom GPT | filenames, sandbox links, external URL, knowledge files |
| 09-brand-advisor-bing-teams | Copilot | Bing, image generation, Teams post (a write), voice rules |
| 10-renewal-radar-connectors | custom GPT | Salesforce, Gong, Jira (attached), Slack post, rating rule |
| 11-casey-model-name-memory | custom GPT | model/vendor names, cross-conversation memory, refusal string |
| 12-ad-copy-image-generation | Gem | Imagen, self-reference, character limits, shape |
| 13-data-quality-skill-scripts | Claude skill | Bash/Read tools, scripts, file reference, threshold |
| 14-trip-cost-gem-search-drive | Gem | Google Search grounding, Drive/Sheets, approval line, no-booking refusal |
| 15-churn-sentinel-structured | custom GPT | headings, nested list, table rubric, last 30 days, this quarter, canvas, negated code interpreter |

## Bugs found in round 1 (all fixed; the `test_bug_*` tests guard them)

All in `scripts/lib/aam.py`; the build scripts handled every rewrite correctly (blank lines
collapsed, headings, nested lists and tables kept on their own lines, no vendor text added).

- `test_bug_file_phrasing`: `file_search` only matches "uploaded files" / "attached files" adjacent.
  Misses "the uploaded sales files", "the pipeline CSV the user attached".
- `test_bug_deep_research`: no pattern for Deep Research (mapping.md lists it as a Gem tool that doesn't move).
- `test_bug_script_runs`: `code_execution` misses "Run scripts/x.py" and "run `python scripts/x.py`".
- `test_bug_chatgpt_builtin_tool_names`: misses "web browsing", "browser tool", "python tool",
  "code execution tool", "DALL·E".
- `test_bug_vendor_terms_case_sensitive`: `vendor_references` is case sensitive ("chatgpt", "gpt-4", "openai" missed).

## Doc gaps found in refs/instruction-rewrite.md

Closed in round 2: the guide now has a row or lesson for each item below, and detection ignores
`@tool("…")` ids (9) and marks negated mentions (10). Relative dates, links and file names still
have no code detection, so read the source for them. Kept as the record of what the corpus found:

1. **Relative dates.** Only the "data ends yesterday" lesson is covered. Nothing says what to do with
   "this week", "last week", "month-to-date", "this quarter", "last 30 days", "today's date". The corpus
   rewrites anchor all of them to "the latest date in the data" with full days, which is an inference.
   No code detects relative dates either (`detect: none`).
2. **Links and file names.** Only one example (a PDF cited in the example). Silent on filenames,
   `/mnt/data/...`, `sandbox:` links and external URLs. The corpus removes them and states the
   limitation. No code detects them.
3. **Scripts and tool-call wording** ("Use the Bash tool to run ...", "Use the Read tool to open
   references/rules.md"). mapping.md says scripts can't run; the rewrite guide has no row for them.
4. **Writes to connectors** (post to Slack or Teams). The table covers reading ("Check Salesforce...").
   Silent on writes: remove, or an `action` tool with `requiresApproval`.
5. **Model names that the agent is told to disclose** ("say which model you are") and
   **memory** ("remember the user across conversations"). The table says "Model or vendor names: remove"
   but nothing on the instruction that depends on them, or on memory (mapping.md calls it a gap).
6. **Image generation.** In mapping.md but not in the rewrite table.
7. **Sensitive values in instructions** (a support email). SKILL.md Phase 3 flags them for review;
   the rewrite guide doesn't say to remove them. The corpus removes the address.
8. **Exact shape plus charts.** "Point the user to the chart" conflicts with "and nothing else" for
   strict-format agents. Case 02 drops the chart; case 04 keeps a chart pointer plus the three-sentence limit.
9. **`@tool("<toolId>")` ids.** Detection run over a rewrite flags `connector:<name>` when a tool id
   contains a connector name (e.g. `@tool("jira-issues")` hits `connector:jira`), so a lint of the
   rewrite should ignore text inside `@tool(...)`. Case 10 uses a neutral id to avoid this.
10. **Intents inside negations** ("Do not use code interpreter") are flagged like positive ones;
    the guide doesn't say to drop negated vendor-tool mentions. The corpus drops them (case 15).
