#!/usr/bin/env python3
"""Phase 8: record the result of one golden-prompt test (Sigma MCP call_agent) in a manifest.

Usage:
  python3 scripts/record-validation.py --manifest m.aam.json --prompt "Summarize health for Acme" \
      --verdict pass|partial|fail [--expected "..."] [--answer "..."] [--note "..."]

When every golden prompt has a result, the manifest's validation.result is set to
"pass" (all pass) or "review" (anything else), and status moves to "verified" only on
an all-pass.
"""
import argparse
import json
from datetime import date
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--verdict", required=True, choices=["pass", "partial", "fail"])
    ap.add_argument("--expected")
    ap.add_argument("--answer")
    ap.add_argument("--note")
    a = ap.parse_args()

    mp = Path(a.manifest)
    m = json.loads(mp.read_text())
    v = m.setdefault("validation", {})
    gps = v.setdefault("golden_prompts", [])
    row = next((g for g in gps if g.get("prompt") == a.prompt), None)
    if row is None:
        row = {"prompt": a.prompt, "expected": None}
        gps.append(row)
    if a.expected:
        row["expected"] = a.expected
    row.update({"result": a.verdict, "answer": (a.answer or "")[:2000], "note": a.note})
    v["last_run"] = date.today().isoformat()
    done = [g for g in gps if g.get("result")]
    if gps and len(done) == len(gps):
        v["result"] = "pass" if all(g["result"] == "pass" for g in gps) else "review"
        if v["result"] == "pass" and m["targets"]["sigma"].get("workbook_id"):
            m["targets"]["sigma"]["status"] = "verified"
    mp.write_text(json.dumps(m, indent=2) + "\n")
    print(f"{len(done)}/{len(gps)} golden prompts recorded; overall: {v.get('result') or 'in progress'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
