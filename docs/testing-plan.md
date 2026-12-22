# ai-to-sigma testing plan, round 1

So far the plugin has been tested on six sample assets we wrote ourselves, in one Sigma org, on
one table. This round checks it against inputs we didn't write, at larger scale, repeatedly, and
by following its own docs from a clean machine. It is built to run unattended in a cloud session
with subagents, one per workstream.

## Ground rules

- **This repo is public.** Never commit org IDs, workbook URLs, connection or connector IDs,
  tokens, customer data or real people's names. Run the scrub scan (below) before every push.
  Anything a live run produces with real IDs goes in the gitignored `ai-migration/` folder, never
  in a commit or a PR description.
- Work on branch `testing/round-1`; open one draft pull request; don't merge it.
- Python 3.9+, standard library only. No new dependencies.
- Live Sigma writes only in a test org, only workbooks named `ai-to-sigma test - …`, only in
  My Documents. Keep a cleanup list of everything created and report it at the end (not in the PR).
- A bug found gets a failing test first, then the smallest fix. Fixes to shared code
  (`scripts/lib/*.py`) are applied by the orchestrator, one at a time, so subagents never edit the
  same file. Subagents write only in their own folders.
- Vendor export formats come from public vendor documentation. Cite the doc URL next to each
  fixture in a `SOURCES.md`; don't invent fields. Where docs are silent, say so in the fixture's notes.

Scrub scan (must print nothing):
```bash
git grep -n -i -E "sigmacomputing\.io|app\.sigmacomputing\.com/[a-z0-9-]+/workbook|eyJ[A-Za-z0-9_-]{20}|sk-[A-Za-z0-9]{20}|ghp_|xox[bp]-" ; \
git grep -n -E "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}" -- ':!**/fixtures/workbook-get-response.json'
```

## Tiers

| Tier | Needs | Workstreams |
|---|---|---|
| Offline | Nothing but this repo | A, B, C1, D, E, F, G1, H |
| Live (REST) | `SIGMA_BASE_URL`, `SIGMA_CLIENT_ID`, `SIGMA_CLIENT_SECRET` for a test org with Sigma agents and the Sigma Sample Database | C2, G2, I |
| Live (MCP, local only) | Sigma MCP server connected; Snowflake for tool tests | J (run on TJ's machine, not in the cloud) |

If the live secrets aren't set, skip the live tier and say so in the results; don't stop.

## Workstreams

Each workstream lists its cases, what passes, and where its files go. Folder names are under
`plugins/ai-to-sigma/skills/ai-to-sigma/` unless they start with `docs/`.

### A. Real-format exports (readers)
Build fixtures that follow each vendor's documented format, then assert on the manifests.
- **ChatGPT:** custom GPT configs as the Compliance API and GPT export return them; GPTs with
  Actions (OpenAPI specs, auth types), knowledge files of mixed types, capability flags (browsing,
  image generation, code interpreter), conversation starters, workspace sharing.
- **Claude:** skills with scripts, references and nested folders; plugins with several skills and an
  `.mcp.json`; artifacts in React (Recharts, Chart.js, D3), plain HTML tables, SVG and Mermaid.
- **Microsoft Copilot:** declarative agent manifests across schema versions (v1.0 to v1.9), API
  plugin actions, capabilities (WebSearch, OneDriveAndSharePoint, GraphConnectors, CodeInterpreter),
  `$[file()]` instructions; a Copilot Studio solution export with topics.
- **Google Gemini:** skill zips, Gemini Enterprise agent captures, BigQuery data agents.

Pass: at least 30 new fixtures; each has a test asserting asset type, platform, instructions
text, tools and their gap status, knowledge classification and sharing. No reader crashes; every
unsupported field shows up as a gap or a note, never silently dropped.
Files: `fixtures/real-format/<platform>/…`, `fixtures/real-format/SOURCES.md`,
`tests/test_real_format.py`.

### B. Robustness and security
Malformed and hostile inputs: invalid JSON, empty files, 50 MB knowledge files, binary files with
text extensions, non-UTF-8 text, emoji and right-to-left text, names with quotes, backslashes and
newlines, `{{` in instructions, deep and self-similar zips, zip-slip members, symlinks, `$[file()]`
escapes, very long instructions.
Pass: no tracebacks (clear error or note instead); every generated `build_workbook` program parses
with `ast.parse`, contains no f-strings, `def` or `class`, and every export string sits inside a
literal; every generated REST spec is valid JSON with only the expected top-level keys; no file is
written outside the output folder.
Files: `tests/test_robustness.py` (generate hostile inputs in a temp folder; don't commit 50 MB files).

### C. Dashboard artifacts
**C1 (offline).** A corpus of 12 to 15 chart artifacts that differ in what matters: line over time,
stacked and grouped bars, pie/donut, KPI tiles, a table, scatter, a filter control, two datasets
joined, computed fields, top-N, dates as strings, percentages and currency strings, a dataset with
nulls. Each holds data drawn from the Plugs sample table (compute it with the same SQL the expected
values use, and record the SQL next to the artifact). Check chart detection, dataset extraction,
and `compare-values.py` on exact, rounded, missing-row and extra-row cases.
Pass: every chart and dataset found; `compare-values.py` passes exact matches, fails each seeded
mismatch, and reports missing and extra rows.
Files: `fixtures/artifacts-corpus/`, `tests/test_artifacts_corpus.py`.

**C2 (live REST).** Build each C1 dashboard as a workbook through the code representation
(`sigma-authoring` path or `post-workbook.py` with a generated spec), query each chart's element
through the API, and run `compare-values.py`. Re-query the expected values at run time: the sample
data rolls forward daily.
Pass: every chart's values match its expected SQL; record first-build pass rate and what was fixed.

### D. Instruction rewrite
15 source instructions with known traps: vendor tool names (web search, code interpreter,
canvas, artifacts), self-references ("as a custom GPT"), relative dates ("this week"), strict
output formats, refusals, links to files that won't exist in Sigma.
Pass: each rewrite removes or remaps every vendor-specific item, keeps the role, rules and format,
and adds the "no next steps" line where the source promised an exact shape.
Files: `fixtures/instructions-corpus/`, `tests/test_instruction_rewrite.py`.

### E. Assessment at scale
Generate a synthetic estate of 200 to 300 assets across the four platforms with a usage CSV
(include unused assets, near-duplicates with renamed titles, and assets with sensitive-looking
content). Run `ai-assessment`.
Pass: runs in under a minute; waves and retire flags match the generator's ground truth; the
readout leads with counts per wave; sensitive content is reported by asset, never by value.
Report (don't build) how many near-duplicates a simple check would catch: same data dependencies
plus instruction similarity above a threshold. That number decides whether duplicate detection is
worth building next.
Files: `tests/estate_generator.py`, `tests/test_assessment_scale.py`.

### F. Determinism
Run `read-exports.py`, `build-agent-program.py`, `build-agent-spec.py` and `app-package.py` twice
on every fixture.
Pass: byte-identical output apart from timestamps and temp paths (list any field that differs).

### G. App packages
**G1 (offline).** Three more app artifacts (a form with validation, a planner with save, an app with
an AI call). Build packages with and without `--strip-data` and a write-back mapping.
Pass: every package has the source, mapping, `prompt.md` and `prompt-inline.md`; stripped data
leaves at most 3 sample rows; the prompt names the write-back connection.
**G2 (manual, local).** Building in Sigma's app builder is a private-beta UI step; list the three
packages for TJ to run by hand. Don't try to automate it.

### H. Docs as tests
In a clean checkout, follow `README.md`, the plugin `README.md`, `AGENTS.md` and `SKILL.md`
literally: every command, path and install line.
Pass: every command runs as written, or the doc is fixed. Also run `claude plugin validate` on the
plugin if the CLI is available.

### I. Agents, live REST
Build 10 agents with `build-agent-spec.py` + `post-workbook.py`: the four Plugs agents plus six new
ones with harder questions (multi-step date windows, ratios, rankings with ties, a question the data
can't answer, a request for a removed tool). Ask each golden prompt three times through the agent
API.
Pass: report pass rate per agent and per prompt across the three runs; a prompt that passes only
some of the time is a finding, with the failing answer quoted (numbers only, no IDs).

### J. Local-only checks (for TJ, not the cloud)
MCP `build_workbook` path end to end on the new artifacts; `--format mcp` with the code-rep MCP
server (never run yet); all four agent tool kinds on a second org; the app builder runs from G2.

## How to run it with subagents

1. The orchestrator creates the branch, adds this file, and runs the existing tests (they must pass).
2. Launch A, B, C1, D, E, G1 and H in parallel, one subagent each, each told its folder, its pass
   criteria, and "report bugs as failing tests plus a one-line diagnosis; don't edit shared code".
   Use a Sonnet-class model for these; Haiku is fine for pure fixture transcription.
3. The orchestrator triages bugs, fixes them one at a time with a test each, and reruns the suite.
4. Run F (determinism) on everything A to G1 produced.
5. If live secrets exist: run C2 and I, one subagent each, then clean up and record the cleanup list.
6. A final review subagent on the strongest model reads the whole diff for scrub leaks, weakened
   tests and fixes without tests.
7. Write `docs/testing/results-round-1.md`: a scorecard per workstream (cases, passed, failed,
   bugs fixed, bugs open), the near-duplicate number from E, and what's left for J. Push, open the
   draft PR.

## Done means

- All new and existing tests pass; the scrub scan prints nothing.
- The results doc has a scorecard for every workstream that ran and says which were skipped and why.
- Every bug found is fixed with a test or listed as open with a reproduction.
- The draft PR is open and lists the cleanup items count (the IDs go only in the session's final message).
