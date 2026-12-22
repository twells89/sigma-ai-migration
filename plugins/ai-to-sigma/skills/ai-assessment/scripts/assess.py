#!/usr/bin/env python3
"""Read-only inventory of an AI-assistant estate, ranked for migration to Sigma.

Usage:
  python3 scripts/assess.py <export-path> [...] --out ./ai-migration/assessment \
      [--usage usage.csv] [--platform claude]

--usage: optional CSV with columns `name,uses` (for example from ChatGPT workspace
analytics, GPT usage). Used assets rank higher; unused ones are flagged as retire candidates.

Writes assessment.json and assessment.md. Never executes source code, never calls a
network, never writes to Sigma.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

CONVERTER = Path(__file__).resolve().parents[2] / "ai-to-sigma" / "scripts" / "lib"
sys.path.insert(0, str(CONVERTER))
import aam  # noqa: E402

BASE_EFFORT = {"sigma-agent": 1, "sigma-workbook": 2, "app-package": 3, "sigma-mcp-connector": 1,
               "sigma-automated-action": 3, "warehouse-or-search-service": 1, "none": 0, "review": 2}
WAVE = {"direct": 1, "partial": 2, "assisted": 3, "manual": 3, "n/a": 9}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", default="./ai-migration/assessment")
    ap.add_argument("--usage")
    ap.add_argument("--platform")
    ap.add_argument("--workdir", default="./ai-migration/.work")
    a = ap.parse_args()

    ms = aam.read_paths(a.paths, a.workdir)
    if a.platform:
        for m in ms:
            if m["asset"]["source"]["platform"] in ("agent-skills", "unknown"):
                m["asset"]["source"]["platform"] = a.platform
    usage = {}
    if a.usage:
        with open(a.usage, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    usage[r["name"].strip().lower()] = int(float(r.get("uses") or 0))
                except (KeyError, ValueError):
                    continue

    rows = []
    for m in ms:
        t = m["targets"]["sigma"]
        sens = sum(f["count"] for f in m["governance"]["sensitive_findings"])
        effort = BASE_EFFORT.get(t["kind"], 2) + min(len(t["gaps"]), 6) + (2 if sens else 0)
        uses = usage.get(m["asset"]["name"].lower()) if usage else None
        wave = WAVE.get(t["fidelity"], 3)
        # Copilot topics are redesigned by hand (SKILL.md: Wave 3), though the agent's
        # instructions move as-is and its manifest fidelity stays "partial" (refs/mapping.md).
        if m["asset"]["source"]["kind"] == "copilot-studio-agent" and any("topic(s)" in g for g in t["gaps"]):
            wave = max(wave, 3)
        if usage and not uses:
            wave = 9
        rows.append({
            "name": m["asset"]["name"], "type": m["asset"]["type"], "platform": m["asset"]["source"]["platform"],
            "kind": m["asset"]["source"]["kind"], "target": t["kind"], "fidelity": t["fidelity"],
            "gaps": t["gaps"], "effort": effort, "uses": uses, "sensitive": sens, "wave": wave,
            "owner": m["governance"]["owner"],
        })
    rows.sort(key=lambda r: (r["wave"], -(r["uses"] or 0), r["effort"], r["name"].lower()))

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "assessment.json").write_text(json.dumps(rows, indent=2) + "\n")

    wave_name = {1: "Wave 1 — direct", 2: "Wave 2 — partial (data or tool work)",
                 3: "Wave 3 — assisted/manual", 9: "Retire or archive (unused or not migratable)"}
    L = ["# AI assistant estate — Sigma migration assessment", "",
         f"{len(rows)} assets · " + ", ".join(f"{k}: {v}" for k, v in Counter(r['platform'] for r in rows).most_common()), "",
         "| Wave | Assets |", "|---|---|"]
    for w, n in sorted(Counter(r["wave"] for r in rows).items()):
        L.append(f"| {wave_name[w]} | {n} |")
    L.append("")
    for w in sorted({r["wave"] for r in rows}):
        L += [f"## {wave_name[w]}", "", "| Asset | Source | Sigma target | Effort | Uses | Main gaps |", "|---|---|---|---|---|---|"]
        for r in [x for x in rows if x["wave"] == w]:
            short = [g.split(": ")[0].split("; ")[0].rstrip(".")[:70] for g in r["gaps"][:2]]
            gaps = "; ".join(short) + (f" (+{len(r['gaps']) - 2} more)" if len(r["gaps"]) > 2 else "")
            flag = " ⚠ sensitive content" if r["sensitive"] else ""
            L.append(f"| {r['name']}{flag} | {r['platform']} / {r['kind']} | {r['target']} | {r['effort']} | "
                     f"{'' if r['uses'] is None else r['uses']} | {gaps or '—'} |")
        L.append("")
    L += ["Effort is relative (1 = minutes, ~10 = a day or more): base by target plus one point per gap, "
          "plus two for sensitive content to review.", "",
          "Next: pick the Wave 1 assets to migrate and run the `ai-to-sigma` skill on them."]
    (out / "assessment.md").write_text("\n".join(L) + "\n")
    print(f"Wrote {out / 'assessment.md'} and assessment.json ({len(rows)} assets)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
