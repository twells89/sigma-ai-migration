# Chat-built dashboards → Sigma workbooks

Chat artifacts (Claude artifacts, ChatGPT canvas or code-interpreter charts, Gemini
canvas) almost always carry their data **inside** the code. The build is easy; the
data mapping is the work.

## Inputs from the manifest
- `artifact.charts[]`: library, type (`bar`, `line`, `pie`…), `data` (dataset name),
  `x`, `y[]`. Recharts JSX is parsed in detail; other libraries give type only, so read
  the source for fields.
- `artifact.hardcoded_datasets[]`: name, row count, columns, numeric columns.
- `aam.extract_datasets()` returns the actual rows for value checks.

## Steps
1. **Map each dataset to a table.** MCP `search` for the subject, `describe` the
   candidates, match columns. Write the mapping into the manifest's
   `data_dependencies` (`source_field → WAREHOUSE_COLUMN`). If nothing matches, ask:
   load the snapshot to the warehouse, or build it labeled "Snapshot from <date>, not live".
2. **Pick the grain.** Artifact data is usually pre-aggregated (revenue by region).
   Build from the detail table and aggregate in Sigma (`Sum([REVENUE])` grouped by
   region) so filters work, unless the user wants the summary table.
3. **Build** one of two ways. For Claude dashboard artifacts, the Sigma MCP server ships
   its own `claude-dashboard-to-sigma` guide (`read_resource`
   `sdk://skills/claude-dashboard-to-sigma/SKILL.md`): read it before writing the
   program. It covers chart styling, KPIs, controls and layout in detail.
   - **Code rep** with the `sigma-workbooks` skill: one element per chart, same type,
     x/y from the mapping, layout following the artifact's order. Dry-run with
     `scripts/post-workbook.py --dry-run`, then create after approval.
   - **Sigma MCP `build_workbook`**: quicker for a simple page; it creates in My
     Documents and can't create AI columns or data models.
   If the same topic has a migrated agent, put its chat element on this page.
4. **Check values.** MCP `query` each rebuilt element, save as CSV, then
   `scripts/compare-values.py` against the artifact's dataset. Exact match by default.
   Differences can mean the warehouse moved on since the chat: show them, don't hide them.
5. **Screenshot** with MCP `screenshot` and compare with the original artifact.

## Pitfalls seen in testing
- **Multi-series bars default to stacked.** A chart drawn side by side needs
  `set_stacking('none')`.
- **Top-N through a grouped table**: a grouping calculation repeats on every detail row,
  so `Sum()` of it in a chart multiplies it by the row count (values in the
  trillions). Use `Max()` (wrapped in `number()`) of the grouping calc, or chart the
  grouping level. `compare-values.py` catches this; the screenshot alone may not.

## Don't
- Don't paste artifact data into Sigma as constants to make numbers match.
- Don't copy custom CSS; use the workbook theme.
