#!/usr/bin/env python3
"""Add tools to an agent in an existing workbook through the code representation.

Use this when the workbook was built through the Sigma MCP (`build_workbook`), which can
only create `action` tools, and the agent needs an `mcp-connector`, `warehouse-agent` or
`search-service` tool. It reads the workbook's code representation, adds the tools to
one agent, and writes the whole representation back.

Usage:
  python3 scripts/add-agent-tools.py --workbook-id <id> --agent "<agent id or name>" \
      --tools-file ./ai-migration/tools/<asset-id>.json [--data-source <elementId>] [--manifest m.aam.json] \
      [--apply] [--force]

Without --apply it only reads the workbook and writes, under ./ai-migration/tool-updates/<id>/:
  before.json   the GET response (keep it: it's the rollback copy)
  after.json    the PUT body it would send
  summary.txt   tools added/replaced and the element kinds in the workbook
With --apply it sends PUT /v2/workbooks/{id}/contents and records the tools in the manifest.

Needs SIGMA_BASE_URL and SIGMA_API_TOKEN (sigma-api skill: scripts/get-token.sh).

Safety: PUT replaces the whole document (no partial updates), and GET drops features the
code representation can't express. GET lists those in a top-level `warnings` array (e.g.
"Dropping series style on element ..."). So --apply refuses when GET reported any warning,
or when the workbook contains element kinds outside a small known-safe list, unless --force
is given after a person has checked the workbook (or made a copy). Workbooks built by this
plugin have no warnings and only safe kinds.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import tools as toolslib  # noqa: E402

# input-table: a live PUT (2026-12-09) kept the table's rows and its data-entry permission, and an
# agent insert-rows still worked afterwards. Linked input tables were not tested.
# Tested 2026-12-09: after a PUT of an unchanged document, a linked input table kept its key and
# editable values and its data-entry permission, but its columns carried over from the parent
# (e.g. Store Name) came back empty for every row.
LINKED_WARNING = ("Linked input table: a PUT empties its columns carried over from the parent table "
                  "(tested). Edit this workbook with MCP build_workbook instead, or re-add those columns "
                  "after the PUT.")
SAFE_KINDS = {"table", "chat", "bar-chart", "line-chart", "area-chart", "kpi-chart", "pivot-table", "text",
              "donut-chart", "pie-chart", "scatter-chart", "combo-chart", "control", "input-table"}


def call(method: str, url: str, token: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/json",
        **({"Content-Type": "application/json"} if data else {})})
    try:
        with toolslib.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"HTTP {e.code} on {method} {url}: {e.read().decode(errors='replace')[:3000]}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workbook-id", required=True)
    ap.add_argument("--agent", required=True, help="agent id (from MCP describe) or agent name")
    ap.add_argument("--tools-file", required=True)
    ap.add_argument("--manifest")
    ap.add_argument("--data-source", action="append", default=[],
                    help="element id to add to the agent's dataSources (e.g. the input table a write tool targets, "
                         "so the agent can check the row landed); repeatable")
    ap.add_argument("--out-dir", default="./ai-migration/tool-updates")
    ap.add_argument("--apply", action="store_true", help="send the PUT (otherwise read-only)")
    ap.add_argument("--force", action="store_true", help="allow element kinds outside the safe list")
    ap.add_argument("--from-file", help="use a saved GET response (REST) or getWorkbookSpec result (MCP) instead "
                                        "of calling the API")
    ap.add_argument("--format", choices=["rest", "mcp"], default="rest",
                    help="mcp: read a getWorkbookSpec result from --from-file and write updateWorkbookSpec "
                         "arguments {workbookId, document} to after.json; nothing is sent")
    a = ap.parse_args()

    tool_list, errs, warns = toolslib.validate_tools(json.loads(Path(a.tools_file).read_text()))
    for w in warns:
        print(f"NOTE: {w}", file=sys.stderr)
    if errs:
        raise SystemExit("Tool errors:\n- " + "\n- ".join(errs))

    toolslib.checked_id(a.workbook_id, "--workbook-id")
    base = toolslib.checked_base_url(os.environ.get("SIGMA_BASE_URL", ""))
    token = os.environ.get("SIGMA_API_TOKEN", "")
    if a.from_file:
        current = json.loads(Path(a.from_file).read_text())
    else:
        if not base or not token:
            raise SystemExit("Set SIGMA_BASE_URL and SIGMA_API_TOKEN first (sigma-api skill: scripts/get-token.sh).")
        current = call("GET", f"{base}/v2/workbooks/{a.workbook_id}?includeContents=true", token)

    if a.format == "mcp" and not a.from_file:
        raise SystemExit("--format mcp needs --from-file with the getWorkbookSpec result.")
    contents = current.get("document") if a.format == "mcp" else current.get("contents")
    if not isinstance(contents, dict):
        raise SystemExit("The response has no 'contents'. Is includeContents supported for this workbook?")
    kinds = Counter(toolslib.element_kind(e) for e in contents.get("elements", []))
    unsafe = sorted(k for k in kinds if k not in SAFE_KINDS)
    dropped = toolslib.read_warnings(current)

    try:
        new_contents, summary = toolslib.merge_agent_tools(contents, a.agent, tool_list,
                                                           data_sources=a.data_source)
    except ValueError as e:
        raise SystemExit(str(e))
    if a.format == "mcp":
        body = {"workbookId": a.workbook_id, "document": new_contents}
    else:
        body = {"contents": new_contents}
        if current.get("documentVersion") is not None:
            body["documentVersion"] = current["documentVersion"]

    out = Path(a.out_dir) / a.workbook_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "before.json").write_text(json.dumps(current, indent=2) + "\n")
    # Keep one copy per version, never overwritten, so a later run can't replace the rollback copy.
    ver = current.get("documentVersion")
    versioned = out / f"before.v{ver}.json"
    if ver is not None and not versioned.exists():
        versioned.write_text(json.dumps(current, indent=2) + "\n")
    (out / "after.json").write_text(json.dumps(body, indent=2) + "\n")
    lines = [f"Workbook {a.workbook_id}, agent {summary['agent']}",
             f"Tools added: {summary['added'] or '-'}; replaced: {summary['replaced'] or '-'}; "
             f"total on agent: {summary['total_tools']}"
             + (f"; data sources added: {summary['added_sources']}" if summary["added_sources"] else ""),
             "Element kinds: " + ", ".join(f"{k}×{n}" for k, n in kinds.items())]
    if unsafe:
        lines.append(f"Element kinds outside the safe list: {unsafe}")
    if "input-table:linked" in unsafe:
        lines.append(LINKED_WARNING)
    if dropped:
        lines.append("GET dropped features (a PUT would delete them):")
        lines.extend(f"  - {w}" for w in dropped)
    (out / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"Files: {out}/before.json and before.v{ver}.json (rollback copy), after.json, summary.txt")

    if a.format == "mcp":
        print("Next: verifyWorkbookSpec, then updateWorkbookSpec with after.json (full replacement), then "
              "getWorkbookSpec to confirm the tools survived. Keep before.json as the rollback copy.")
        return 0
    if not a.apply:
        print("Read-only run. Review after.json, then rerun with --apply.")
        return 0
    if unsafe and not a.force:
        raise SystemExit("Refusing to PUT: the workbook has element kinds this script hasn't been checked against, "
                         "and GET may have dropped features. Check the workbook (or work on a copy), then use --force.")
    if dropped and not a.force:
        raise SystemExit("Refusing to PUT: the GET reported features it could not express (listed above); the PUT "
                         "would delete them. Rebuild them after, or work on a copy, then use --force.")
    if a.from_file:
        raise SystemExit("--apply needs a live GET (drop --from-file).")
    resp = call("PUT", f"{base}/v2/workbooks/{a.workbook_id}/contents", token, body)
    print("Updated. New version:", resp.get("documentVersion") or resp.get("latestVersion") or "(not returned)")

    readback = call("GET", f"{base}/v2/workbooks/{a.workbook_id}?includeContents=true", token)
    (out / "readback.json").write_text(json.dumps(readback, indent=2) + "\n")
    problems = toolslib.compare_readback(new_contents, readback.get("contents") or {})
    problems += [f"GET now reports: {w}" for w in toolslib.read_warnings(readback)]
    if problems:
        print("Readback does NOT match what was sent:\n- " + "\n- ".join(problems), file=sys.stderr)
        print(f"Rollback: PUT the 'contents' of {versioned.name} back (see refs/tools.md).", file=sys.stderr)
        return 1
    print(f"Readback matches what was sent (version {readback.get('documentVersion')}); saved readback.json.")

    if a.manifest:
        mp = Path(a.manifest)
        m = json.loads(mp.read_text())
        t = m["targets"]["sigma"]
        t["tools"] = toolslib.manifest_tool_entries(new_contents, summary["agent"])
        t["tools_path"] = "code-rep (PUT contents)"
        mp.write_text(json.dumps(m, indent=2) + "\n")
        print(f"Recorded tools in {mp.name}. Re-run the golden prompts and one prompt per tool.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
