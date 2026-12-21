# ai-to-sigma testing, round 1: results

Plan: [`docs/testing-plan.md`](../testing-plan.md). Branch `testing/round-1`.

**Summary.** The offline tier ran in full. Seven workstreams (A, B, C1, D, E, G1, H), then F, added
**307 tests** to the 39 that already existed, for **346 tests**, all passing (about 100 s, Python 3.13).
The suite and every script also pass on Python 3.9.25.

The subagents filed **70 bugs as failing tests**. Workstream H found one more and three wrong doc
commands. Each bug was then fixed in shared code by the orchestrator, one at a time, against its
failing test. A final review on the strongest available model found 1 regression and 3 small defects in
those fixes, plus about 20 fixes with no test of their own; all are now fixed and covered (see
"Final review" below). **No bug that has a reproduction test is open.** The open items below are design
questions, doc gaps and known limitations, each with a reproduction.

The live tier was **skipped**: `SIGMA_BASE_URL`, `SIGMA_CLIENT_ID` and `SIGMA_CLIENT_SECRET` were
not set in the cloud session. So C2 and I did not run, nothing was created in Sigma, and the
cleanup list has **0 items**. J and G2 are for the owner to run locally (listed below).

Run the tests with:

```bash
cd plugins/ai-to-sigma/skills/ai-to-sigma && python3 -m unittest discover -s tests
```

## Scorecard

Counts are as of the final run. "Bugs fixed" means `test_bug_*` tests that failed when written and
pass now.

| Workstream | Cases | Tests | Passed | Failed | Bugs fixed | Bugs open |
|---|---|---|---|---|---|---|
| A. Real-format exports | 56 fixtures (127 files): ChatGPT 10, Claude 18, Copilot 18, Gemini 10 | 86 | 86 | 0 | 26 | 0 |
| B. Robustness and security | Hostile text, malformed files, 50 MB inputs, zips, symlinks, `$[file()]` escapes | 63 | 63 | 0 | 22 | 0 |
| C1. Dashboard artifacts (offline) | 15 artifacts with SQL; `compare-values.py` on exact, rounded, missing, extra, duplicate, `%`, `$`, null | 47 | 47 | 0 | 9 | 0 |
| C2. Dashboard artifacts (live) | Skipped: no live secrets | — | — | — | — | — |
| D. Instruction rewrite | 15 sources with traps, each with a rewrite | 27 | 27 | 0 | 5 | 0 (10 doc gaps, below) |
| E. Assessment at scale | 250 assets, usage CSV, 24 planted near-duplicate pairs, 20 sensitive assets | 19 | 19 | 0 | 3 | 0 |
| F. Determinism | 159 manifests and every build output, twice and in two folders | 16 | 16 | 0 | 2 | 0 (1 design question) |
| G1. App packages (offline) | 3 apps × 4 variants (plain, `--strip-data`, write-back mapping, both) | 25 | 25 | 0 | 3 | 0 |
| G2. App builder (manual) | For the owner (below) | — | — | — | — | — |
| H. Docs as tests | 6 docs, every command and path; `claude plugin validate --strict`; Python 3.9 | 5 | 5 | 0 | 1 code + 3 doc | 0 |
| I. Agents (live) | Skipped: no live secrets | — | — | — | — | — |
| J. Local-only checks | For the owner (below) | — | — | — | — | — |
| Final review | Regression and coverage tests (`test_cli_fixes.py`) | 19 | 19 | 0 | 1 regression + 3 defects | 0 |
| Existing tests | `test_aam.py`, `test_tools.py` | 39 | 39 | 0 | — | — |

H's 5 tests are the 4 in `test_docs.py` plus the regression test for its code fix, in
`test_cli_fixes.py`. That file's other 19 tests come from the final review.

### What the fixes changed (by area)

- **Readers (A).**
  - Declarative agents with only the required fields (`version: v1.x`) were read as ChatGPT GPTs. They are now detected, so `$[file()]` instructions resolve.
  - Copilot Studio `.mcs.yml` clones, settings-only clones and Power Platform solution exports are now read.
  - Capability scope, embedded knowledge files, agent-level settings, GPT action auth types and string sharing scopes used to be dropped. Plugin commands, agents and hooks, skill `allowed-tools`, Looker sources and Python analysis were dropped too. Each now appears as a tool, gap or note.
  - camelCase data agents, Mermaid and static HTML tables, and react-chartjs-2 components are now recognized.
- **Security and robustness (B).**
  - Symlinked config files (`*.json`, `.mcp.json`, `plugin.json`, `agent.mcs.*`) are no longer followed out of the export.
  - The zip size and member limits now apply across nested archives. One about 1 MB upload used to unpack 405 MB.
  - Two quadratic regexes are now linear: the email scan, and Recharts tag pairing.
  - 13 classes of crash now give a note or a clear message: corrupt or encrypted zips, non-string fields, malformed JSON, non-UTF-8 files and others.
  - Emoji survive in generated programs, a source label can't forge a `{{chip}}`, and large configs and sources are no longer cut at 2 MB.
  - No injection hole was found: hostile text only ever lands inside string literals.
- **Charts and value checks (C1).**
  - `find_charts` now reads `data=` from `<Pie>` and `<Scatter>`, the Y axis of vertical bars and scatter charts, and the radar angle axis.
  - Datasets held in `useState([...])` are named.
  - `compare-values.py` used to pass when Sigma had extra rows or a repeated key. It now fails them, parses `%` strings, and matches a source null against an empty Sigma cell.
- **Detection (D).**
  - Vendor names now match in any case. `gem`, `bard` and `GPTs` still match only when capitalized, because they are ordinary words.
  - Tool intents now catch Deep Research, web browsing and the browser tool, the python, bash and code-execution tools, "run scripts/x.py", DALL·E, and file wording such as "the uploaded sales files".
- **Waves (E).**
  - A skill that needs an MCP connector, or a tool remapped, is now `partial` (Wave 2), as the assessment SKILL.md says.
  - Copilot Studio agents with topics go to Wave 3 in the assessment, while the manifest stays `partial` as `refs/mapping.md` says.
- **Determinism (F).**
  - Ids of zipped assets no longer depend on `--workdir`.
  - App-package zips are now byte-reproducible.
- **App packages (G1).**
  - A `--out` name with a dot keeps its full zip name.
  - The inline prompt's code fences can't be closed early by backticks in the source.
  - Dataset row counts ignore nested braces.
- **Docs (H).**
  - The plugin README `cd` path was wrong. The SKILL.md Phase 2 command had a literal `[--platform claude]`, now spelled out. Bracket conventions are now explained.
  - `validate-manifest.py --help` used to read `--help` as a file name.

## Final review

The review read the whole diff, ran the scrub scan, and reverted each of the 121 shared-code hunks one
at a time to find fixes no test exercises. Opus was used: the Fable model was not available here.
- **Scrub leaks:** none. The only hit is the plan's own copy of the scan command (open item 7).
  Fixtures adapted from vendor samples use contoso, example.com and placeholder tenants only.
- **Weakened tests:** none. No existing test changed, and nothing is skipped or marked
  expected-failure. Two test nits were fixed: a tautological assert and a stale comment.
- **Regression (fixed):** the nested-archive budget from B's fix was shared across a whole export,
  so two ordinary skill zips of 2,601 files each stopped the read. Each top-level archive now has
  its own budget, shared only with archives nested inside it.
- **Defects (fixed):**
  - number or bare-string `EmbeddedKnowledge` entries crashed the reader;
  - blank lines were dropped from Copilot Studio instructions;
  - a non-string description reached the program and spec.
- **Fixes without a test (now covered):** about 20, all in `test_cli_fixes.py`. They include the
  symlinked `plugin.json`/`.mcp.json` guards, HTML table rows in `extract_datasets`, partial-unzip
  notes, missing `$[file()]` targets, capability reasons, `.mcs.yml` paths, the config size limit,
  OAuth scopes, repeated keys in `compare-values.py`, and builder input errors.
- **Python 3.9 and docs:** clean. SKILL.md, the README and `refs/mapping.md` agree with the new
  behaviour.

## Near-duplicates (E): the number

The near-duplicate check was measured, not built. Method: same data dependencies (knowledge file
names plus tool names), and instruction similarity above a threshold. Of the 24 planted pairs:

| Similarity | Threshold | Caught | False positives |
|---|---|---|---|
| `difflib.SequenceMatcher` | 0.8 | **16 / 24** | **0** |
| `difflib.SequenceMatcher` | 0.9 | 11 / 24 | 0 |
| `difflib.SequenceMatcher` | 0.6 | 17 / 24 | 83 |
| Token Jaccard | 0.8 | 11 / 24 | 1 |
| Token Jaccard | 0.6 | 17 / 24 | 50 |

The check caught every light edit (8/8) and every cross-platform copy (3/3), and 5 of 6 medium
edits. It caught **none** of the heavy paraphrases (0/4) or pairs with a renamed knowledge file
(0/3): those need a different signal.

**Recommendation:** worth building as a simple check (SequenceMatcher ≥ 0.8 with the same
dependencies). The synthetic instructions are templated, so tune the threshold on a real estate.
`assess.py` runs in about 0.25 s on 250 assets, so there is no performance concern.

## Open items (no failing test; each has a reproduction)

1. **Asset ids depend on where the export sits** (design question, F). The id digest is the SHA-1
   of the absolute path, so the same export read from another folder gets new ids for all 159
   assets. Nothing in the docs promises stable ids.
   `test_determinism.test_ids_depend_on_folder_location_current_behaviour` asserts the current
   behaviour. To change it, hash the path relative to the export root.
2. **Gaps in `refs/instruction-rewrite.md`** (D). Full list in
   `fixtures/instructions-corpus/README.md`. The guide doesn't cover:
   - relative dates other than "data ends yesterday" ("this week", "month-to-date", "last 30 days");
   - links and file paths (`/mnt/data`, `sandbox:`, external URLs);
   - script and tool-call wording ("use the Bash tool to run…");
   - connector writes (post to Slack or Teams);
   - model-name and memory instructions;
   - image generation;
   - removing sensitive values;
   - the chart pointer versus "and nothing else" for exact-shape agents;
   - negated tool mentions.

   The D rewrites follow sensible readings of these, and the guide needs the rows.
3. **Detection false positives** (D, A). Reproduce with
   `aam.extract_tool_intents(text)`:
   - "Built with Teams Toolkit." gives `connector:teams`.
   - "Do not use code interpreter." gives `code_execution`, because negation is not understood.
   - A rewritten `@tool("jira-issues")` gives `connector:jira`, so a lint of rewrites must ignore tool IDs.
4. **Chart inventory is partial for D3, Chart.js and Plotly** (C1). Reproduce with `aam.analyze_artifact(path)`:
   - For `fixtures/artifacts-corpus/10-top-brands-d3.html`, `chart_libs` is `['d3']` but `charts` is `[]`.
   - Plain Chart.js and Plotly charts come back with `data: None`.

   `find_charts` documents this as best-effort; datasets are still found.
5. **`%` values compare as written** (C1 policy). `compare-values.py` reads `"20.8%"` as 20.8, not
   0.208. Map a Sigma ratio column with that in mind, or add a flag if it comes up.
6. **The worked example's committed manifests predate these fixes.** These are
   `examples/plugs/results/manifests/*.aam.json`. They record a live run, with built and verified
   status and placeholders, so they were not regenerated. A rerun today would differ in places, for
   example skills with an MCP tool are now `partial`. CI only validates their schema.
7. **The scrub scan matches its own definition.** `docs/testing-plan.md` contains the scan command,
   whose regex includes a token prefix, so the scan prints that one line. Every other file is
   clean. Suggest adding `':!docs/testing-plan.md'` to the first `git grep`.
8. **`build-agent-spec.py` doesn't escape `{{` in instructions** (B, noted). The MCP program path
   does. It's unclear whether chips are parsed on the REST path. The live tier (I) should check it.

## Skipped and why

- **C2 and I (live REST):** `SIGMA_BASE_URL`, `SIGMA_CLIENT_ID` and `SIGMA_CLIENT_SECRET` were not
  set in this environment. Nothing was written to Sigma.
- **G2 and J:** owner-run by design (private-beta UI and local MCP).

## For the owner (G2 and J)

**G2: build the three G1 app packages, then run each in the app builder by hand.** Run these from
the repo root. First copy each `*.mapping.json` to `./ai-migration/mappings/` and replace the
placeholders (`<CONNECTION_ID>`, `DB.SCHEMA.*`, `<WRITEBACK_CONNECTION_ID>`) with test-org values.

```bash
S=plugins/ai-to-sigma/skills/ai-to-sigma; A=$S/fixtures/app-corpus
python3 $S/scripts/read-exports.py $A/store-visit-form.jsx $A/staffing-planner.jsx $A/ticket-summarizer.jsx \
  --platform claude --out ./ai-migration/manifests --workdir ./ai-migration/.work
```

```bash
S=plugins/ai-to-sigma/skills/ai-to-sigma
for app in store-visit-form staffing-planner ticket-summarizer; do
  python3 $S/scripts/app-package.py --manifest ./ai-migration/manifests/*$app*.aam.json \
    --mapping ./ai-migration/mappings/$app.mapping.json --strip-data \
    --out ./ai-migration/app-package/$app
done
```

What each app should get you:
- **Store-visit form:** validation rules hold (required fields, no future date, headcount 0–200, score 1–5).
- **Staffing planner:** Save writes rows to the write-back table.
- **Ticket summarizer:** the LLM call becomes a Sigma action or agent tool.

**J: local-only checks.**
- The MCP `build_workbook` path end to end on the new artifacts (the C1 corpus and the three G1 apps).
- `--format mcp` against the code-rep MCP server (never run yet).
- All four agent tool kinds on a second org.
- The G2 app-builder runs above.
- When live secrets are available, C2 and I from the plan. C2 should re-query the C1 SQL at run time.
  The corpus values are offline placeholders, and some column names in the SQL are guesses
  (see `fixtures/artifacts-corpus/README.md`).

## Where things are

| Workstream | Fixtures | Tests |
|---|---|---|
| A | `fixtures/real-format/` (with `SOURCES.md`) | `tests/test_real_format.py` |
| B | generated at run time | `tests/test_robustness.py` |
| C1 | `fixtures/artifacts-corpus/` | `tests/test_artifacts_corpus.py` |
| D | `fixtures/instructions-corpus/` | `tests/test_instruction_rewrite.py` |
| E | `tests/estate_generator.py` | `tests/test_assessment_scale.py` |
| F | — | `tests/test_determinism.py` |
| G1 | `fixtures/app-corpus/` | `tests/test_app_packages.py` |
| H | — | `tests/test_docs.py` |
| H code fix, final review | — | `tests/test_cli_fixes.py` |

Paths are under `plugins/ai-to-sigma/skills/ai-to-sigma/`.
