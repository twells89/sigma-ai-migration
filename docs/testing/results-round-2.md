# ai-to-sigma testing, round 2: results

Round 2 closes the gaps round 1's live runs showed. It builds on
[round 1](results-round-1.md). It ran against the same test org, through the REST API.

## What was added

| Item | Result |
|---|---|
| `build-dashboard-spec.py`: dashboard manifest + mapping → workbook spec | All 15 corpus dashboards generated; 15/15 dry runs accepted; all 29 exported charts, tables and KPIs match live SQL |
| `live-check.py`: repeatable live checks with hard budgets | Ran all three tiers live; 24 offline tests against a fake Sigma |
| `.github/workflows/live.yml`: nightly run | Off until the repository has the variable and secrets listed in the file; **not yet run in Actions** |
| CI: scrub scan, Python 3.9, 3.11, 3.13 | Green (added on the round 1 branch) |
| `compare-values.py`: per-field tolerance; `--where`, `--sort`, `--limit` for data derived in code | Closes round 1's two open design items |
| Asset ids that survive moving an export | Closes open item 1. **Ids differ from earlier runs**, so re-reading an old export writes new manifest files next to the old ones |
| `refs/instruction-rewrite.md` | The ten gaps from round 1 are filled |

## Bugs found and fixed

Each has a test.
- **Ordinary words read as connectors.** "Sales teams", "linear trend", "text box", "revenue outlook" and
  "the notion of" each counted as a product. Since round 1's fix made an unprovided connector a gap, they
  also demoted the agent to `partial`. These names now need a product context.
- **Ruled-out tools read as needed.** "Never search the web" counted as a gap. It is now marked `negated`.
- **Repeated web-search gap** for a tool and the instruction that uses it.
- **`word:` inside a string read as a column.** `"2026-03-01T00:00:00Z"` added a numeric `T00` column.
- **Generated pages that matched but weren't readable.** Exporting them as images showed a margin line flat
  on zero, raw floats, and a helper column. The builder now has a second axis, number formats and a hidden
  rank key.

## Corrections to round 1

- The report that `TeamsMessages` is described wrongly was mistaken: Microsoft defines it as searching
  Teams messages.
- Round 1's refusal prompts were graded with patterns that follow that run's wording. One, reused here,
  rejected two correct refusals out of three. Treat those 7 passes as weaker evidence than the numeric ones.
- Python 3.9 was only tested locally at first. It now runs in CI.

## What this doesn't show

- The 15 mappings were written by the same effort that wrote the builder, against one table. A dashboard
  someone else made, on other data, is the next real test.
- Six of the 15 pages were looked at, not all.
- Not generated: KPI deltas, date-range controls, radar charts (built as bars), colors.
- The MCP path, the app builder (G2) and the other checks in round 1's list J are still for the owner.

## Cost of a run

| Run | Exports | Agent calls | Time |
|---|---|---|---|
| 56 dry runs + 4 agent prompts | 3 | 6 | 36 s |
| 15 dry runs + in-place update + 19 comparisons | 36 | 0 | under 2 min |

No workbook was created or deleted in round 2. The standing workbook
(`ai-to-sigma test - C2 smoke`) was updated in place.
