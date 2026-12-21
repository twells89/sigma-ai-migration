#!/usr/bin/env python3
"""Record a workbook built through the Sigma MCP (`build_workbook`) in its manifest.

Usage:
  python3 scripts/record-build.py --manifest m.aam.json --workbook-id <id> --url "<url exactly as returned>" \
      [--agent-id <agentId>] [--page-id <pageId>] [--program ./ai-migration/programs/<id>.py]

Keep the URL exactly as Sigma returned it (query parameters included).
"""
import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--workbook-id", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--agent-id")
    ap.add_argument("--page-id")
    ap.add_argument("--program")
    a = ap.parse_args()
    mp = Path(a.manifest)
    m = json.loads(mp.read_text())
    t = m["targets"]["sigma"]
    t.update({"workbook_id": a.workbook_id, "workbook_url": a.url, "status": "built", "build_path": "mcp"})
    if a.agent_id:
        t["agent_id"] = a.agent_id
    if a.page_id:
        t["page_id"] = a.page_id
    if a.program:
        t["program"] = str(Path(a.program).resolve())
    mp.write_text(json.dumps(m, indent=2) + "\n")
    print(f"Recorded workbook {a.workbook_id} in {mp.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
