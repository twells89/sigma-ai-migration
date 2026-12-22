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
| Model or vendor names | Remove |

`build-agent-spec.py` appends a "Data available in Sigma" section with the
`@dataSource(...)` references, so you don't need to add those yourself.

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
  "and nothing else" alone was ignored in a 2026-12-17 run.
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
