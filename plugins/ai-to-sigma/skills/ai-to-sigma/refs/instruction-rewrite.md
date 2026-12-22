# Rewriting instructions for a Sigma agent

Goal: the same agent behavior, grounded on Sigma data, with no references to tools it
no longer has. Change as little as possible.

## Keep
- Role, audience, tone, length and output format.
- Business rules and thresholds ("flag accounts under 60 health renewing in 90 days").
- Refusals and guardrails ("never promise a fix date").
- Short reference material from `inline` knowledge files (playbooks, definitions),
  pasted into a "Reference" section.

## Change
| Source wording | Rewrite |
|---|---|
| "You are a custom GPT / Claude skill / Copilot agent…" | "You are <name>, an agent in this Sigma workbook…" |
| "Use the uploaded knowledge files" | Name the data sources: `@dataSource("src-1")` |
| "Run Python / use code interpreter to compute…" | "Compute it from the data source" (the agent queries the table) |
| "Make a chart / artifact / canvas" | "Point the user to the chart on this page" or describe the result in text |
| "Check Salesforce / Jira / Gong…" | If the connector is attached: `@tool("<toolId>")`; otherwise remove it and list the gap |
| "Search the web" | Remove; list the gap. Don't promise external facts |
| Model or vendor names | Remove, with any instruction that depends on them ("say which model you are") |
| "Remember the user across conversations" | Remove; list the gap. Say what the agent can't recall, if users will ask |
| "Generate an image / logo" | Remove; list the gap. Keep any text the image went with (a brief, a caption) |
| "Run scripts/x.py", "use the Bash / Read tool" | Say what the script computes and have the agent compute it from the data source. Paste short reference files into "Reference"; otherwise list the gap |
| "Post to Slack", "create a ticket" (a write) | If an action or connector tool is attached: `@tool("<toolId>")` and "ask before sending". Otherwise remove it, list the gap, and tell the agent to say it can't and offer the text to copy |
| "This week", "month-to-date", "last 30 days", "today" | Explicit bounds from the latest date in the data (below). Never the calendar date: the data may lag it |
| File names, `/mnt/data/…`, `sandbox:` links | Name the data source or "Reference" section the content moved to; otherwise remove and list the gap |
| External URLs | Keep only as plain text the agent may quote. It can't open them, so remove "check" or "read" |
| Email addresses, phone numbers, keys | Replace a contact with a role ("the support lead"); remove secrets. Tell the user what you removed |
| "Do not use code interpreter / the web" | Remove: the agent doesn't have the tool. The manifest marks these `negated` and lists no gap |

`build-agent-spec.py` appends a "Data available in Sigma" section with the
`@dataSource(...)` references, so you don't need to add those yourself.

### Relative dates
Let `D` be the latest date in the data. Write the bounds out:

| Source wording | Bounds (both ends included) |
|---|---|
| yesterday / today's numbers | the last full day, `D − 1 day` |
| last N days | `D − N days` to `D − 1 day` |
| this week, month or quarter to date | first day of the period containing `D − 1 day`, to `D − 1 day` |
| last week, month or quarter | the full period before that one |

If `D` is itself a complete day, end on `D` and shift the start by one day. Keep the source's week start
(ask if it isn't stated), and have the agent state the dates it used.

## Lessons from the live test
- **Paragraphs**: through the MCP path, blank lines in instructions were dropped and
  paragraphs ran together. `build-agent-program.py` collapses them to single line
  breaks; write headings and lists on their own lines.
- **Date windows**: don't trust a table description's "data ends yesterday". Tell the
  agent to anchor windows to the latest date in the data and to use full days only
  ("the 7 full days before the latest date").
  Give the bounds explicitly ("start = latest date − 90 days, end = latest date − 1 day;
  count both ends"): in a 2026-12-22 run an agent asked for "the last 90 full days" used
  89 days once in three runs. When testing, check the numbers, not the dates the answer
  states.
- **Strict formats**: Sigma agents add helpful next-step suggestions. If the source
  promised an exact shape ("five bullets"), say "and nothing else", and also say
  "Do not add next steps, suggestions, follow-up questions or offers to dig deeper":
  "and nothing else" alone was ignored in a 2026-12-17 run. In the 2026-12-22 run most agents
  without that line closed with an offer, so add it for any agent whose users don't want one.
- **A strict format beats a chart pointer**: with an exact shape, drop "point the user to the
  chart" unless the shape has room for it.
- **Length limits drift**: "under 80 words" gave a 96-word answer. Prefer a structure the agent
  can count ("three bullets, one sentence each") and keep the word limit as a second line.
- **Side comparisons can be wrong**: an answer with the right numbers added "nearly double"
  where the ratio was 1.67x. For agents whose answers get reused, add "Don't add comparisons that
  weren't asked for; if you compare two numbers, compute the ratio from the data source."
- **Refusals carry over well**: an instruction like "you don't have a ticketing tool;
  say so and suggest what to check in the data" was followed exactly.

## Updating an agent after the build
Change instructions in place with a `build_workbook` program on the existing workbook:
`page.get_element(<chatId>)`, narrow it (`isinstance(chat, Chat)`) and narrow each
source passed as a chip (`isinstance(src, LevelTable)`) before `set_instructions(text,
chips)`; without the narrowing the typecheck rejects the chips. Re-run the golden prompts.

## Check before saving
- Nothing tells the agent to use a tool it doesn't have.
- Every rule from the original survived, or its removal is in the gap list.
- `aam.extract_tool_intents(rewrite)` returns nothing you didn't mean to keep (ids inside
  `@tool("…")` are ignored).
- Under ~8,000 characters; move long reference text into a table the agent can query.
- Show the user the before/after and the reason for each change.

## Example

Before (custom GPT):
> You are Account Health Analyst, a custom GPT for the CS team. Use the uploaded
> knowledge files to answer questions about account health. When the user asks about
> industry news for an account, search the web. Use code interpreter to compute trends
> and draw charts. Always cite the metric definition from churn_drivers.pdf.

After:
> You are Account Health Analyst, an agent in this Sigma workbook for the CS team.
> Answer questions about account health from the account health and weekly usage
> tables. Compute trends from the data and give the numbers you used; point the user
> to the charts on this page when a visual helps. Always cite the metric definition
> (see Reference). You don't have web access: if asked for industry news, say so.
>
> Reference — metric definitions: <pasted from churn_drivers.pdf, or a gap if too long>

Gaps recorded: web search; churn_drivers.pdf not retrievable unless a search service
is added.
