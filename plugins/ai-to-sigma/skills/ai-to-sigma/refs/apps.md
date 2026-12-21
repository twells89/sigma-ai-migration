# Chat-built apps → app packages

UI code from a chat app (React, HTML) doesn't translate element by element. The app builder
builds Sigma apps from a prompt plus uploaded files, so the job is to hand it a clean,
complete brief.

## Package contents (`scripts/app-package.py`)
| File | Purpose |
|---|---|
| `prompt.md` | What the app is for, data mapping, inputs to keep, changes, exclusions, acceptance checks |
| `<source file>` | The original artifact, so the app builder sees layout and behavior. `--strip-data` cuts embedded arrays to 3 sample rows |
| `data-mapping.json` | Each embedded dataset → warehouse table and columns |
| `screenshot.*` | Optional; layout reads better from a picture than from code |
| `README.md` | Hand-off steps and the gap list |

## Steps
1. **Sensitive check.** The script refuses when the manifest has sensitive findings.
   Chat apps often contain real customer data pasted into the chat. Review and redact,
   then pass `--allow-sensitive`.
2. **Map data.** Same as dashboards: MCP `search` / `describe`, then write
   `data-mapping.json` (`{"datasets": {"name": {"table": "<connId>:DB.SCHEMA.TABLE", "columns": {"src": "COL"}}}}`).
   Without `--mapping` the script writes a stub with placeholders and warns. If the app saves
   anything, add `"writeback": {"connectionId": "<id>", "schema": "DB.SCHEMA"}`: a connection
   with write access (`GET /v2/connections/{id}` shows `writeAccess` and `writebacks`). Sample
   and read-only connections can't hold input tables.
3. **Fill the brief.** `--purpose` (one sentence), `--inputs` (`;`-separated: each
   control the user needs), `--leave-out`, `--acceptance`. Ask the app's owner; read the
   source for what each input does.
4. **Strip data** with `--strip-data` so the app builder builds on the mapped tables, not the
   snapshot.
5. **Hand off.** If your org has Sigma's app builder (private beta): start an app, paste
   `prompt.md` and upload the files, or paste `prompt-inline.md` (the same brief with the
   stripped source and the mapping in it) when files can't be uploaded. Attach each mapped
   table as a data source after filling the prompt box; replacing the box's text removes
   attached data sources. Pick the write-back connection named in the mapping's
   `writeback` when the builder asks for one. Otherwise keep the package (status
   `packaged`): it is ready when the app builder is available, or it is the brief for a
   manual Sigma data app build.
6. **After the build**, check every number against the mapped tables with MCP `query`,
   query each table the app writes to after a save (every column, timestamps included),
   and record the result in the manifest.

## Tested run (December 2026, Plugs promo planner)
The app builder built a planner over all 13 product families from `prompt-inline.md`, with
an input table for saved plans and a backend AI call for "Suggest a promo". Revenue and
margin matched a warehouse query exactly. It also pointed out that the original's
projected-margin rule (margin minus discount points) understates a real price cut, and kept
it because the brief said to keep the business rules. So list the source's business rules
in `--inputs`/`--acceptance` explicitly, and say which ones the owner wants fixed.

Two bugs only the saved table and the screen showed: `SAVED_AT` was `1970-01-21…` (an
epoch-seconds value read as milliseconds), and the AI idea showed raw markdown. So after the
build, always query each table the app writes to and check every column, timestamps
included. Both were fixed with one message to the builder ("fix two bugs, change nothing
else"): say what is wrong and what the right result is, then re-check the saved table.

If saves time out right after the app was edited, close the app's tab and reopen it before
changing any code: in testing, a stale preview session was the cause, and the same save run
from the builder worked. To diagnose a save that "doesn't work", check the warehouse's query
history for the write before blaming the code. Test the app preview in a normal browser
session; embedded or locked-down browsers may show an empty preview.

## Before building the package, confirm
- Which file types and sizes the app builder accepts, and whether several files can be
  uploaded at once. If `.jsx` isn't accepted, rename to `.txt` or attach the built HTML.
- That uploads stay inside the customer's governance boundary.
