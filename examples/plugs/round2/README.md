# Round 2: six more agents on the Plugs table (live REST)

Made-up source assets (two custom GPTs, two Claude skills, a Copilot declarative agent, a Gemini
skill), rewritten per `refs/instruction-rewrite.md`, built with `build-agent-spec.py` +
`post-workbook.py`, and asked through the agent API.

- `instructions/`: the rewritten instructions.
- `golden-prompts.json`: prompts with written expectations. No numbers are stored: the data rolls
  forward daily, so compute them at run time (for example, export a SQL element on a separate page
  of the agent's own workbook, outside the agent's data sources).

## Results (one run day)

The four round 1 agents and these six: 28 prompts, each asked once; a failing prompt was asked twice
more. 27 passed first time. The exception passed 2 of 3: "lowest margin store over the last 90 full
days" used an 89-day window once. The same agent also labelled a correct 90-day window with the
wrong start date.

Grading: money in millions within 0.05M, percentages within 0.1 point, counts exact, other prompts
by their written expectation.

## Lessons

- Check date windows by number, not by the dates the answer states: the two can disagree.
- Without "do not add next steps", most answers end with suggestions and an offer.
- A word limit in the instructions is not always kept.
- Tie, unanswerable and removed-tool prompts all passed when the instructions said what to do.
