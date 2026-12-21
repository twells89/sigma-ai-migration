#!/usr/bin/env python3
"""Phase 9: write the migration report from all manifests.

Usage: python3 scripts/gap-report.py ./ai-migration/manifests --out ./ai-migration/report.md

Sections: summary, per-asset results and gaps, MCP connector checklist for the
admin, sharing/grant plan, sensitive findings, and assets still to do.
"""
import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifests")
    ap.add_argument("--out", default="./ai-migration/report.md")
    args = ap.parse_args()

    ms = [json.loads(p.read_text()) for p in sorted(Path(args.manifests).glob("*.aam.json"))]
    if not ms:
        raise SystemExit("No manifests found.")
    L = [f"# AI assistant → Sigma migration report", "", f"Generated {date.today().isoformat()} · {len(ms)} assets", ""]

    status = Counter(m["targets"]["sigma"]["status"] for m in ms)
    fid = Counter(m["targets"]["sigma"]["fidelity"] for m in ms)
    plat = Counter(m["asset"]["source"]["platform"] for m in ms)
    L += ["## Summary", "",
          "| | |", "|---|---|",
          "| By status | " + ", ".join(f"{k}: {v}" for k, v in status.most_common()) + " |",
          "| By fidelity | " + ", ".join(f"{k}: {v}" for k, v in fid.most_common()) + " |",
          "| By source | " + ", ".join(f"{k}: {v}" for k, v in plat.most_common()) + " |", ""]

    L += ["## Assets", "", "| Asset | Source | Sigma target | Fidelity | Status | Result |", "|---|---|---|---|---|---|"]
    for m in ms:
        t = m["targets"]["sigma"]
        result = (f"[workbook]({t['workbook_url']})" if t.get("workbook_url")
                  else (Path(t["app_package"]).name if t.get("app_package") else ""))
        L.append(f"| {m['asset']['name']} | {m['asset']['source']['platform']} / {m['asset']['source']['kind']} | "
                 f"{t['kind']} | {t['fidelity']} | {t['status']} | {result} |")
    L.append("")

    L += ["## Gaps and validation by asset", ""]
    for m in ms:
        gaps = m["targets"]["sigma"]["gaps"]
        vv = m.get("validation", {})
        if gaps or vv.get("result") or vv.get("note"):
            L.append(f"**{m['asset']['name']}**")
            L += [f"- {g}" for g in gaps]
            if m["targets"]["sigma"].get("tools"):
                L.append("- Tools attached: " + ", ".join(f"{x['toolId']} ({x['kind']})"
                                                         for x in m["targets"]["sigma"]["tools"]))
            v = m.get("validation", {})
            if v.get("result"):
                done = [g for g in v.get("golden_prompts", []) if g.get("result")]
                passed = sum(1 for g in done if g["result"] == "pass")
                extra = f" ({passed}/{len(done)} golden prompts pass)" if done else ""
                L.append(f"- Validation: {v['result']}{extra}")
            for g in v.get("golden_prompts", []):
                if g.get("note"):
                    L.append(f"- Note on \"{g['prompt']}\": {g['note']}")
            if v.get("note"):
                L.append(f"- Note: {v['note']}")
            L.append("")

    conns = {}
    for m in ms:
        for t in m.get("tools", []):
            if t.get("protocol") == "mcp":
                conns.setdefault(t["name"], {"url": t.get("url"), "used_by": []})["used_by"].append(m["asset"]["name"])
        for i in m["instructions"].get("tool_intents", []):
            if i["intent"].startswith("connector:"):
                n = i["intent"].split(":", 1)[1]
                conns.setdefault(n, {"url": None, "used_by": []})["used_by"].append(m["asset"]["name"])
    L += ["## MCP connector checklist (for a Sigma admin)", ""]
    if conns:
        L += ["| Connector | URL | Needed by | Done |", "|---|---|---|---|"]
        for n, c in sorted(conns.items()):
            L.append(f"| {n} | {c['url'] or 'find the vendor’s remote MCP server'} | {', '.join(sorted(set(c['used_by'])))} | ☐ |")
        L += ["", "Admins add each connector in Sigma, grant **Can use** to the right teams, and users sign in once "
              "(OAuth tokens are per user). No credentials were exported or moved.", ""]
    else:
        L += ["None needed.", ""]

    L += ["## Sharing and grant plan", "", "Code representations don't carry sharing, so apply these grants after build.", "",
          "| Asset | Owner | Shared with in source | Sigma grant to apply |", "|---|---|---|---|"]
    for m in ms:
        g = m["governance"]
        L.append(f"| {m['asset']['name']} | {g.get('owner') or '—'} | {', '.join(g.get('shared_with') or []) or '—'} | "
                 f"{'map to Sigma team(s)' if g.get('shared_with') else 'owner only'} |")
    L.append("")

    sens = [(m["asset"]["name"], f) for m in ms for f in m["governance"]["sensitive_findings"]]
    L += ["## Sensitive content found", ""]
    if sens:
        L += [f"- {n}: {f['kind']} × {f['count']}" for n, f in sens]
        L += ["", "Values are not shown. Review and redact the source before building or packaging."]
    else:
        L.append("None detected (pattern scan only; not a substitute for review).")
    L.append("")

    todo = [m for m in ms if m["targets"]["sigma"]["status"] in ("planned", "approved", "failed")]
    L += ["## Still to do", ""] + ([f"- {m['asset']['name']} ({m['targets']['sigma']['kind']}, "
                                    f"{m['targets']['sigma']['status']})" for m in todo] or ["Nothing."])
    L += ["", "## Keep for the next migration", "",
          "Commit the `manifests/`, `instructions/`, `programs/` or `specs/` folders and any app packages to Git. Together they are a "
          "provider-neutral record of every agent, its instructions (as SKILL.md-compatible text), data sources and "
          "tools. The Sigma workbooks stay where they are when the company changes AI providers again."]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
