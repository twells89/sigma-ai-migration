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

## A dashboard we didn't design

The 15 corpus artifacts were written for this plugin. As a reality check, an agent told nothing about Sigma or
this plugin was given four CSV exports of call-center data and a support manager's request, and built
`fixtures/blind-artifacts/SupportOpsDashboard.jsx` (639 lines).

**First read: poor, and silent about it.** The reader found none of the 4 datasets (they are CSV text, not arrays of
objects) and one false one. It found 5 of 6 charts, 4 of them with no series, and said nothing about the KPIs, the
scorecard table, the team filter or the toggles. `--strip-data` would also have cut an array that isn't data.

**After the fixes:** all 4 datasets are read, and what the reader can't map is listed as a gap. With a hand-written mapping,
`build-dashboard-spec.py` built 12 elements, accepted on the first dry run. Compared with the artifact's embedded data:

| Check | Values | Result |
|---|---|---|
| KPIs, volume per day, escalation rate, wait, hours, reasons, scorecard calls | 136 | Match (wait and handle time within the artifact's own rounding) |
| Team filter: KPI and hours for one team | 2 | Match |
| Top 12 merchants | 12 | Match, plus 2 more: six merchants tie at the cut, and the artifact dropped two of them |

**Talking points and changes over time** were added in a second pass. The five points, the four KPI notes and the
scorecard's change columns are live formulas, including the wording: for all teams the page says "Escalations are creeping up",
and for one team "no clear trend yet", using the artifact's own significance test. Volume and escalation changes and the
noise flag match for all three teams.

**What didn't carry over:** the "All teams" row, the two toggles and colors. Point 1 gives the first and last
quarter's wait instead of the monthly range. The first and last quarters are fixed dates in the mapping, so a longer date range
needs them edited.

**What got better:** hours, reasons and merchants now respond to the team filter. That showed something the artifact
missed: Fraud Detection's calls arrive mostly between midnight and 8am, while the artifact, whose hourly export had no team
column, reported no peak.

**Found by looking at the filtered page:** the hidden teams' escalation lines sat at 0%, which is false. They are now blank.

The mapping still took reading the source. The fixes were made after seeing this artifact, so the next unseen one
will show how far they generalize.

## Corrections to round 1

- The report that `TeamsMessages` is described wrongly was mistaken: Microsoft defines it as searching
  Teams messages.
- Round 1's refusal prompts were graded with patterns that follow that run's wording. One, reused here,
  rejected two correct refusals out of three. Treat those 7 passes as weaker evidence than the numeric ones.
- Python 3.9 was only tested locally at first. It now runs in CI.

## What this doesn't show

- One blind artifact is one sample, and it was made by an AI, not taken from a customer.
- Six of the 15 pages were looked at, not all.
- Not generated: Sigma's built-in KPI comparison, date-range controls, radar charts (built as bars), colors.
- The MCP path, the app builder (G2) and the other checks in round 1's list J are still for the owner.

## Cost of a run

| Run | Exports | Agent calls | Time |
|---|---|---|---|
| 56 dry runs + 4 agent prompts | 3 | 6 | 36 s |
| 15 dry runs + in-place update + 19 comparisons | 36 | 0 | under 2 min |

One workbook was created in round 2 (`ai-to-sigma test - Support ops review`); none was deleted. The standing
workbook (`ai-to-sigma test - C2 smoke`) was updated in place.
