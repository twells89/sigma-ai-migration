#!/usr/bin/env python3
"""Phase 6: turn an agent/skill manifest into a Sigma workbook spec (agent + chat + data tables).

Usage:
  python3 scripts/build-agent-spec.py --manifest m.aam.json \
      --table <connectionId>:DB.SCHEMA.TABLE --columns "COL_A,COL_B,COL_C" \
      [--table ... --columns ...] \
      --folder-id <folderId> [--instructions-file rewritten.md] [--name "agent name"] \
      [--workbook-name "workbook name"] \
      --out ./ai-migration/specs/<id>.workbook.json

--columns must be the exact warehouse column names (from Sigma MCP `describe`,
or the connection lookup API). Never invent them. Repeat --table/--columns pairs
for more than one data source; they are matched in order.

--instructions-file is the rewritten instructions (vendor tool references
removed, Sigma tools named). If omitted, the original instructions are used and
a warning is printed: rewrite before shipping.

--tools-file is a JSON list of agent tools in code-rep shape (refs/tools.md):
action, mcp-connector, warehouse-agent, search-service. This is the path to use for
any tool other than `action`, which the MCP build_workbook SDK cannot create.

Output is the POST /v2/workbooks body: {name, folderId, description, contents}.
Shapes follow sigma-authoring › sigma-workbooks › reference/specification/agents.md.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import aam  # noqa: E402
import tools as toolslib  # noqa: E402


def slug(s: str, n: int = 24) -> str:
    return (re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower() or "x")[:n]


def parse_table(spec: str) -> tuple[str, list[str]]:
    if ":" not in spec:
        raise SystemExit(f"--table must look like <connectionId>:DB.SCHEMA.TABLE (got {spec!r})")
    conn, path = spec.split(":", 1)
    parts = [p for p in path.split(".") if p]
    if not 2 <= len(parts) <= 3:
        raise SystemExit(f"table path must have 2 or 3 parts (got {path!r})")
    return conn, parts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--table", action="append", required=True)
    ap.add_argument("--columns", action="append", required=True)
    ap.add_argument("--folder-id", help="target folder (required for --format rest; omit for My Documents with mcp)")
    ap.add_argument("--instructions-file")
    ap.add_argument("--name", help="agent name (default: the source asset's name)")
    ap.add_argument("--workbook-name", help="workbook name (default: the agent name)")
    ap.add_argument("--greeting", choices=["static", "generated", "none"], default="static")
    ap.add_argument("--tools-file", help="JSON list of agent tools (refs/tools.md)")
    ap.add_argument("--format", choices=["rest", "mcp"], default="rest",
                    help="rest: POST /v2/workbooks body {name, folderId, contents}; mcp: arguments for the code-rep "
                         "MCP tools verifyWorkbookSpec / createWorkbookFromSpec {name, folderId?, description, document}")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if args.format == "rest" and not args.folder_id:
        raise SystemExit("--folder-id is required for --format rest")
    if len(args.table) != len(args.columns):
        raise SystemExit("Pass one --columns for each --table.")

    m = aam.load_manifest(args.manifest)
    if m["targets"]["sigma"]["kind"] != "sigma-agent":
        raise SystemExit(f"Manifest target is {m['targets']['sigma']['kind']}, not sigma-agent.")

    name = args.name or m["asset"]["name"]
    agent_id = "ag-" + slug(name, 20)

    if args.instructions_file:
        instructions = aam.read_text_file(args.instructions_file).strip()
    else:
        instructions = aam.as_text((m.get("instructions") or {}).get("text")).strip()
        print("WARNING: using original instructions. Rewrite vendor/tool references before shipping "
              "(see refs/instruction-rewrite.md).", file=sys.stderr)

    elements, data_sources, layout_rows, source_lines = [], [], [], []
    row = 1
    for i, (tspec, cols) in enumerate(zip(args.table, args.columns), start=1):
        conn, path = parse_table(tspec)
        tname = path[-1]
        eid = f"src-{i}"
        col_names = [c.strip() for c in cols.split(",") if c.strip()]
        if not col_names:
            raise SystemExit(f"--columns for {tspec} is empty")
        columns = [{"id": f"c{i}-{slug(c, 28)}", "formula": f"[{tname}/{c}]"} for c in col_names]
        elements.append({
            "id": eid, "kind": "table",
            "source": {"kind": "warehouse-table", "connectionId": conn, "path": path},
            "columns": columns,
            "order": [c["id"] for c in columns],
        })
        data_sources.append({"kind": "table", "elementId": eid})
        layout_rows.append(f'  <Element elementId="{eid}" gridColumn="1 / 17" gridRow="{row} / {row + 14}"/>')
        source_lines.append(f'- @dataSource("{eid}") — {".".join(path)}')
        row += 14

    sigma_block = (
        "\n\n## Data available in Sigma\n"
        "Answer from these governed warehouse tables. Query them rather than guessing, and say which table "
        "a number came from.\n" + "\n".join(source_lines)
    )
    tool_list = []
    if args.tools_file:
        tool_list, errs, warns = toolslib.validate_tools(aam.load_json_file(args.tools_file, "tools file"))
        for w in warns:
            print(f"NOTE: {w}", file=sys.stderr)
        if errs:
            raise SystemExit("Tool errors:\n- " + "\n- ".join(errs))

    # Same as the MCP path: keep paragraphs on single line breaks (blank lines were dropped in testing).
    instructions = re.sub(r"\n\s*\n+", "\n", instructions)
    sigma_block = sigma_block.replace("\n\n", "\n")
    if tool_list:
        sigma_block += "\n" + toolslib.tools_section(tool_list)

    agent = {
        "id": agent_id,
        "name": name,
        "description": (aam.as_text(m.get("description")) or f"Migrated from {m['asset']['source']['platform']} "
                        f"{m['asset']['source']['kind']}")[:500],
        "instructions": instructions + sigma_block,
        "dataSources": data_sources,
    }
    if tool_list:
        agent["tools"] = tool_list  # omit the key entirely for a read-only analyst
    starters = [s for s in m.get("conversation_starters", []) if s][:4]
    if args.greeting == "static":
        msg = f"Hi! I'm {name}, now running in Sigma on live warehouse data."
        if starters:
            msg += " Try asking:\n" + "\n".join(f"- {s}" for s in starters)
        agent["greeting"] = {"mode": "static", "message": msg.replace("{{", "{ {")}
    elif args.greeting == "generated":
        agent["greeting"] = {"mode": "generated",
                             "prompt": "Greet the user, say what you can help with, and suggest two questions about the data."}

    elements.append({"id": "chat-1", "kind": "chat", "agentId": agent_id})
    layout_rows.append(f'  <Element elementId="chat-1" gridColumn="17 / 25" gridRow="1 / {max(row, 30)}"/>')

    page_id = "pg-main"
    spec = {
        "name": args.workbook_name or name,
        "folderId": args.folder_id,
        "description": f"Migrated by ai-to-sigma from {m['asset']['source']['platform']} "
                       f"({m['asset']['source']['kind']}). Manifest: {m['asset']['id']}",
        "contents": {
            "schemaVersion": 1,
            "kind": "workbook",
            "elements": elements,
            "pages": [{"id": page_id, "name": name[:60]}],
            "agents": [agent],
            "layout": ('<?xml version="1.0" encoding="utf-8"?>\n'
                       f'<Page type="grid" gridTemplateColumns="repeat(24, 1fr)" gridTemplateRows="auto" id="{page_id}">\n'
                       + "\n".join(layout_rows) + "\n</Page>\n"),
        },
    }
    if len(agent["instructions"]) > 8000:
        print(f"NOTE: instructions are {len(agent['instructions'])} chars; consider trimming or moving reference "
              "material into a data source.", file=sys.stderr)

    if args.format == "mcp":
        spec = {"name": spec["name"], "description": spec["description"], "document": spec["contents"],
                **({"folderId": args.folder_id} if args.folder_id else {})}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, indent=2) + "\n")
    print(f"Wrote {out}  (agent {agent_id}, {len(data_sources)} data source(s), {len(tool_list)} tool(s), "
          "chat element chat-1)")
    print("Next: " + ("verifyWorkbookSpec with this file's arguments, then createWorkbookFromSpec."
                      if args.format == "mcp" else "dry-run it with scripts/post-workbook.py --dry-run before creating."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
