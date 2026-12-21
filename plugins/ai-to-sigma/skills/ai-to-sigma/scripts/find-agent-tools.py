#!/usr/bin/env python3
"""Phase 4 (tools): list the non-action agent tools already wired up in a Sigma org. Read-only.

Sigma has no public API that lists MCP connectors (a connector is an inode of type
`mcpConnector`; /v2/files refuses it), and warehouse agents / search services are only
named by connection + path. The reliable source of real IDs is an agent someone already
set up in the UI. This script reads every workbook that has an agent
(GET /v2/workbookAgents, then GET /v2/workbooks/{id}?includeContents=true) and prints each
mcp-connector, warehouse-agent and search-service tool with the workbook it came from.

Usage:
  python3 scripts/find-agent-tools.py [--kind mcp-connector] [--out ./ai-migration/org-tools.json]
  python3 scripts/find-agent-tools.py --from-file get1.json --from-file get2.json   # offline

Copy a tool object from the output into ./ai-migration/tools/<asset-id>.json (give it your own
toolId). Reusing a connectorId still needs the chatting user to have **Can use** on it.
If a connector or service you need is not listed, an admin has to add it in Sigma first.

Needs SIGMA_BASE_URL and SIGMA_API_TOKEN (sigma-api skill: scripts/get-token.sh).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import tools as toolslib  # noqa: E402


def get(base: str, token: str, path: str) -> dict:
    req = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {token}",
                                                       "Accept": "application/json"})
    with toolslib.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode() or "{}")


def agent_workbook_ids(base: str, token: str) -> list[str]:
    ids, page = [], None
    while True:
        q = "?limit=100" + (f"&pageToken={urllib.parse.quote(page, safe='')}" if page else "")
        d = get(base, token, "/v2/workbookAgents" + q)
        entries = d.get("entries") or []
        ids += [e["workbookId"] for e in entries if e.get("workbookId")]
        page = d.get("nextPageToken")
        if not page or not entries:
            return sorted(set(ids))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", choices=["mcp-connector", "warehouse-agent", "search-service"])
    ap.add_argument("--from-file", action="append", help="saved GET ?includeContents=true response (repeatable)")
    ap.add_argument("--out", help="write the found tools as JSON")
    a = ap.parse_args()

    responses = []
    if a.from_file:
        responses = [json.loads(Path(f).read_text()) for f in a.from_file]
    else:
        base = toolslib.checked_base_url(os.environ.get("SIGMA_BASE_URL", ""))
        token = os.environ.get("SIGMA_API_TOKEN", "")
        if not base or not token:
            raise SystemExit("Set SIGMA_BASE_URL and SIGMA_API_TOKEN first (sigma-api skill: scripts/get-token.sh).")
        ids = agent_workbook_ids(base, token)
        print(f"Reading {len(ids)} workbooks with agents...", file=sys.stderr)
        for wid in ids:
            try:
                responses.append(get(base, token, f"/v2/workbooks/{wid}?includeContents=true"))
            except urllib.error.HTTPError as e:
                print(f"  skipped {wid}: HTTP {e.code}", file=sys.stderr)

    found = [f for r in responses for f in toolslib.existing_tools(r) if not a.kind or f["tool"]["kind"] == a.kind]
    seen, unique = set(), []
    for f in found:
        t = f["tool"]
        key = (t["kind"], t.get("connectorId") or t.get("connectionId"), tuple(t.get("path") or []))
        if key not in seen:
            seen.add(key)
            unique.append(f)
    if not unique:
        print("No mcp-connector, warehouse-agent or search-service tools found. An admin has to add the connector "
              "or service in Sigma (and attach it to one agent) before its ID can be used.")
    for f in unique:
        t = f["tool"]
        where = t.get("connectorId") or f"{t.get('connectionId')}:{'.'.join(t.get('path') or [])}"
        print(f"{t['kind']:16} {t.get('name') or (t.get('path') or ['?'])[-1]:28} {where}  "
              f"(in '{f['workbook']}', agent '{f['agent']}')")
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(unique, indent=2) + "\n")
        print(f"Wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
