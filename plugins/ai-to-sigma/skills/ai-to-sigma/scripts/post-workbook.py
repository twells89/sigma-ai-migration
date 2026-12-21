#!/usr/bin/env python3
"""Phase 7: dry-run or create a workbook from a spec, and record the result in the manifest.

Usage:
  python3 scripts/post-workbook.py --spec spec.json --dry-run
  python3 scripts/post-workbook.py --spec spec.json --manifest m.aam.json        # creates

Needs SIGMA_BASE_URL and SIGMA_API_TOKEN in the environment. Get the token with the
sigma-authoring › sigma-api skill (scripts/get-token.sh) — this script never asks for
or stores client secrets.

Uses POST /v2/workbooks (body {name, folderId, description?, dryRun?, contents}).
Creating is a write: only run without --dry-run after the user approved the plan.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import tools as toolslib  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--manifest")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    base = toolslib.checked_base_url(os.environ.get("SIGMA_BASE_URL", ""))
    token = os.environ.get("SIGMA_API_TOKEN", "")
    if not base or not token:
        print("Set SIGMA_BASE_URL and SIGMA_API_TOKEN first (sigma-api skill: scripts/get-token.sh).", file=sys.stderr)
        return 2

    body = json.loads(Path(args.spec).read_text())
    if args.dry_run:
        body["dryRun"] = True
    req = urllib.request.Request(
        f"{base}/v2/workbooks", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with toolslib.urlopen(req, timeout=120) as r:
            resp = json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        print(f"HTTP {e.code}: {detail[:4000]}", file=sys.stderr)
        print("A shape error usually means the spec drifted from the live API; compare with the compiled OpenAPI "
              "(sigma-workbooks skill › 'Consulting the shapes').", file=sys.stderr)
        return 1

    if args.dry_run:
        print("Dry run passed." if resp is not None else "Dry run returned no body.")
        print(json.dumps(resp, indent=2)[:3000])
        return 0

    wid = resp.get("workbookId")
    url = resp.get("url")
    print(f"Created workbook {wid}\n{url}")
    status = 0
    if wid:
        rb_req = urllib.request.Request(f"{base}/v2/workbooks/{wid}?includeContents=true",
                                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        with toolslib.urlopen(rb_req, timeout=120) as r:
            readback = json.loads(r.read().decode() or "{}")
        rb_path = Path(args.spec).with_suffix(".readback.json")
        rb_path.write_text(json.dumps(readback, indent=2) + "\n")
        problems = toolslib.compare_readback(body.get("contents") or {}, readback.get("contents") or {})
        problems += [f"GET reports: {w}" for w in toolslib.read_warnings(readback)]
        if problems:
            print("Readback does NOT match the spec:\n- " + "\n- ".join(problems), file=sys.stderr)
            status = 1
        else:
            print(f"Readback matches the spec; saved {rb_path.name}.")
    if args.manifest and wid:
        mp = Path(args.manifest)
        m = json.loads(mp.read_text())
        t = m["targets"]["sigma"]
        t.update({"workbook_id": wid, "workbook_url": url, "status": "built", "build_path": "rest",
                  "spec": str(Path(args.spec).resolve())})
        spec_tools = [x for ag in body.get("contents", {}).get("agents", []) for x in ag.get("tools", [])]
        if spec_tools:
            t["tools"] = [{"toolId": x["toolId"], "kind": x["kind"]} for x in spec_tools]
            t["tools_path"] = "code-rep (POST)"
        mp.write_text(json.dumps(m, indent=2) + "\n")
        print(f"Recorded in {mp}")
    return status


if __name__ == "__main__":
    sys.exit(main())
