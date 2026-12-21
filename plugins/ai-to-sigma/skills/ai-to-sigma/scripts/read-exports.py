#!/usr/bin/env python3
"""Phase 1–3: read AI-assistant exports and write one AI Asset Manifest per asset.

Usage:
  python3 scripts/read-exports.py <export-path> [<export-path> ...] --out ./ai-migration/manifests

Accepts folders, files and .zip archives:
  - Agent Skills folders / zips (Claude, Gemini skill downloads, ChatGPT plugin skills)
  - Claude / Codex plugin folders (.claude-plugin/ or .codex-plugin/ + .mcp.json)
  - Custom GPT configs (Compliance API or builder JSON; a folder with the JSON + knowledge files)
  - Microsoft 365 declarative agent manifests (declarativeAgent.json), Copilot Studio clones (agent.mcs.yaml)
  - Gemini BigQuery data agent JSON, A2A agent cards
  - Chat artifacts (.jsx / .tsx / .html / .js / .svg)

Read-only: never executes source code, never calls a network, never writes to Sigma.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import aam  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", default="./ai-migration/manifests", help="folder for <asset-id>.aam.json files")
    ap.add_argument("--workdir", default="./ai-migration/.work", help="scratch folder for unpacked zips")
    ap.add_argument("--platform", choices=["chatgpt-enterprise", "claude", "microsoft-copilot", "google-gemini"],
                    help="set the source platform when the export can't tell (loose SKILL.md folders, artifacts)")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifests = aam.read_paths(args.paths, args.workdir)
    if not manifests:
        print("No assets found in the given paths.", file=sys.stderr)
        return 1

    if args.platform:
        for m in manifests:
            if m["asset"]["source"]["platform"] in ("agent-skills", "unknown"):
                m["asset"]["source"]["platform"] = args.platform
    index = []
    for m in manifests:
        fn = out / f"{m['asset']['id']}.aam.json"
        fn.write_text(json.dumps(m, indent=2) + "\n")
        t = m["targets"]["sigma"]
        index.append({
            "id": m["asset"]["id"], "name": m["asset"]["name"], "type": m["asset"]["type"],
            "platform": m["asset"]["source"]["platform"], "kind": m["asset"]["source"]["kind"],
            "target": t["kind"], "fidelity": t["fidelity"], "gaps": len(t["gaps"]),
            "sensitive": sum(f["count"] for f in m["governance"]["sensitive_findings"]),
            "manifest": str(fn),
        })
    (out / "index.json").write_text(json.dumps(index, indent=2) + "\n")

    w = max(len(r["name"]) for r in index)
    print(f"{'ASSET'.ljust(w)}  TYPE                PLATFORM            TARGET            FIDELITY  GAPS  SENSITIVE")
    for r in index:
        print(f"{r['name'].ljust(w)}  {r['type'][:18].ljust(18)}  {r['platform'][:18].ljust(18)}  "
              f"{r['target'][:16].ljust(16)}  {r['fidelity'].ljust(8)}  {str(r['gaps']).rjust(4)}  {str(r['sensitive']).rjust(9)}")
    print(f"\n{len(index)} manifest(s) written to {out}/ (index: {out / 'index.json'})")
    if any(r["sensitive"] for r in index):
        print("WARNING: sensitive-looking content found. Review governance.sensitive_findings before building or packaging.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
