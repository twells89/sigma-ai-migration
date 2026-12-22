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
   Without the MCP server, use REST: `POST /v2/workbooks/{id}/export` with the element's
   `elementId` (format JSON or CSV; add `parameters` to set control values), then poll
   `GET /v2/query/{queryId}/download`. For data keyed by more than one field, repeat
   `--key` (`--key region=STORE_REGION --key brand=BRAND`); text fields can be mapped too.
   Differences can mean the warehouse moved on since the chat: show them, don't hide them.
5. **Look at every page** and compare with the original artifact: MCP `screenshot`, or over REST
   export the page (`{"pageId": …, "format": {"type": "png", "pixelWidth": 1200}}`) and download it.
   Matching values don't make a readable chart: in one run all 15 dashboards matched, and three still
   had a flat margin line, raw floats or a helper column showing.

## Generating the spec

`scripts/build-dashboard-spec.py --manifest <m> --mapping <map> --folder-id <id> --out <spec>` writes
the code-rep body for one dashboard. It makes one hidden source table per dataset (row filters and
controls sit there), then charts, KPIs and tables that read it. What the mapping must say:
- which table and column or formula each field is; no names are guessed;
- under `derived`, which dataset `topFive`, `filtered` or `joined` is computed from;
- under `charts`, any chart the manifest can't describe (Chart.js, D3, Plotly);
- under `kpis`, `tables` and `controls`, things artifacts don't list as charts.

Read the artifact's source before writing the mapping. The manifest's gaps say when series are built in code,
tables are filled by code or the viewer can change something, but not which text or KPI is computed.
A dataset can read a query (`connection` + `sql`) when it needs a join, and one control can filter several
datasets (`also`). Build from the detail table and filters can reach charts the artifact couldn't split.
For a rate or average, map the calculation, not the artifact's rounded column.

**Takeaways and change notes** go under `texts` and a KPI's `note`. Write numbers as `{{dataset.field}}`, which become
live formulas (`{{Sum([T/X]) | $,.0f}}` in the text element's `body`).
- Never freeze a claim. "Escalations are creeping up" is only true of some data, so make it a field:
  `{"agg": "If(<test> > 2, \"creeping up\", \"no clear trend\")", "text": true}`. Carry over the artifact's own test.
- A comparison between groups (one team's share of the total) must read a dataset the filter doesn't touch: map the
  same table twice.
- Split series need `If(<count> > 0, <rate>, Null)`: a team that is filtered out has no rate, but 0/0 comes back as 0.
- Check the page with the filter on as well as off.

Give every measure a `number_format` (`"$,.0f"`, `".1%"`); without one it shows up to 2 decimals and
no currency. In a combo chart, put a percentage or much smaller series under `y2`.

Not generated: Sigma's built-in KPI comparison, date-range controls, radar charts (built as bars) and colors. Anything left out of the mapping is listed as skipped or in the notes.
The 15 mappings in `fixtures/dashboard-mappings/` are worked examples. Generated from them, all 15
dashboards matched custom-SQL values exactly in a live run (2026-12-22), including the control,
top-N, sorting and filters inherited from the source table.

## Pitfalls seen in testing
- **Multi-series bars default to stacked.** A chart drawn side by side needs
  `set_stacking('none')`.
- **Top-N through a grouped table**: a grouping calculation repeats on every detail row,
  so `Sum()` of it in a chart multiplies it by the row count (values in the
  trillions). Use `Max()` (wrapped in `number()`) of the grouping calc, or chart the
  grouping level. `compare-values.py` catches this; the screenshot alone may not.

## Shapes confirmed in the live REST test (code rep, 2026-12-22)
All 15 corpus dashboards (`fixtures/artifacts-corpus/`) built through `POST /v2/workbooks`
and matched their SQL; 13 of 15 on the first build. What the build needed:
- **`contents.layout` is required** (a page-layout XML string). Leaving it out fails with
  `contents.layout: Invalid array: undefined`.
- **Chart kinds:** `bar-chart`, `line-chart`, `area-chart`, `pie-chart`, `donut-chart`,
  `scatter-chart`, `combo-chart` (Recharts `ComposedChart`: a `yAxis.columnIds` entry
  `{"columnId": …, "type": "line"}` draws that series as a line), `kpi-chart` (`value.columnId`),
  `table`. There is no radar chart: use a bar chart, or a table for many categories.
- **Second axis:** `yAxis.columnIds` keeps every series, with its type; `yAxis2.columnIds` lists the
  ids drawn on the right as plain strings (an object there is rejected).
- **Columns** take `"format": {"kind": "number", "formatString": "$,.0f"}` (d3 formats) and
  `"hidden": true`. A format doesn't change exported values.
- **Scatter charts don't aggregate.** On a detail table they plot every row. Group first
  in a table element (one row per point) and point the scatter's `source` at it.
- **Top-N** is a filter: `{"kind": "top-n", "columnId": …, "rankingFunction": "rank",
  "mode": "top-n", "rowCount": 5, "includeNulls": "never"}`. `rank` keeps ties, so a tie
  at the cut returns more rows than SQL `LIMIT`; add a tie-break column if the artifact
  shows exactly N.
- **Controls:** `{"kind": "control", "controlType": "list", "mode": "include",
  "selectionMode": "single", "source": {"kind": "manual", "valueType": "text", "values": […]},
  "filters": [{"source": {"kind": "table", "elementId": …}, "columnId": …}]}`.
- **Date strings on an axis:** format with `DateFormat([DATE], "%Y-%m")` to match an
  artifact's `"2026-03"` labels; a timestamp `BETWEEN` in SQL drops the last day.
- **Expected values at run time:** a custom-SQL element on the same connection, exported
  in the same run as the charts, gives today's numbers without warehouse access.
- **Readback:** Sigma appends a newline to `layout` and adds `order` to table elements;
  `post-workbook.py` ignores both when it compares the readback.
- Not yet covered: KPI deltas/comparisons, date-range controls, and checking derived
  datasets (`topFive = data.slice(0, 5)`), which aren't literal arrays in the source.

## Don't
- Don't paste artifact data into Sigma as constants to make numbers match.
- Don't copy custom CSS; use the workbook theme.
