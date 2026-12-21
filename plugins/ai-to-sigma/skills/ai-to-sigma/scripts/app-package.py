#!/usr/bin/env python3
"""Phase 6 (apps): build an app-builder handoff package for a chat-built app.

Usage:
  python3 scripts/app-package.py --manifest m.aam.json \
      [--mapping data-mapping.json] [--screenshot app.png] [--strip-data] \
      [--purpose "One sentence on what the app is for"] [--inputs "bullet;bullet"] \
      [--leave-out "bullet;bullet"] [--acceptance "..."] \
      --out ./ai-migration/app-package/<asset-id>

Produces <out>/ with:
  prompt.md          the app builder prompt (from templates/app-prompt.md)
  <source file>      the original artifact (embedded arrays cut to 3 sample rows with --strip-data)
  data-mapping.json  dataset -> warehouse table/column mapping (from --mapping, or a stub to fill in);
                     optional "writeback": {"connectionId", "schema"} for where input tables save
  screenshot.*       if given
  prompt-inline.md   the same prompt with the source and mapping pasted in (no uploads needed)
  README.md          how to hand it to the app builder, and what is not covered
and <out>.zip of the same files. Records the package in the manifest (status: packaged).

Refuses to package when the manifest has sensitive findings unless --allow-sensitive
is passed after a human review.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import aam  # noqa: E402


PLATFORM_NAMES = {"claude": "Claude", "chatgpt-enterprise": "ChatGPT", "microsoft-copilot": "Microsoft Copilot",
                  "google-gemini": "Gemini", "agent-skills": "an AI assistant", "unknown": "an AI assistant"}


def bullets(s: str | None, default: str) -> str:
    if not s:
        return default
    return "\n".join(f"- {x.strip()}" for x in s.split(";") if x.strip())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--mapping")
    ap.add_argument("--screenshot")
    ap.add_argument("--strip-data", action="store_true")
    ap.add_argument("--purpose")
    ap.add_argument("--inputs")
    ap.add_argument("--leave-out")
    ap.add_argument("--acceptance")
    ap.add_argument("--allow-sensitive", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    mp = Path(args.manifest)
    m = aam.load_manifest(mp)
    mapping = aam.load_json_file(args.mapping, "mapping") if args.mapping else None
    if mapping is not None and not (isinstance(mapping, dict) and isinstance(mapping.get("datasets", {}), dict)
                                    and all(isinstance(v, dict) for v in mapping.get("datasets", {}).values())
                                    and isinstance(mapping.get("writeback") or {}, dict)):
        raise SystemExit(f"Mapping {args.mapping} must be an object with \"datasets\": {{name: {{table, columns}}}} "
                         "(and optionally \"writeback\": {connectionId, schema}).")
    if m["asset"]["type"] not in ("artifact-app", "artifact-dashboard"):
        raise SystemExit(f"Asset type {m['asset']['type']} is not an artifact.")
    sens = m["governance"]["sensitive_findings"]
    if sens and not args.allow_sensitive:
        kinds = ", ".join(f"{f['kind']}×{f['count']}" for f in sens)
        raise SystemExit(f"Sensitive-looking content in source ({kinds}). Review/redact it, then rerun with "
                         "--allow-sensitive.")

    src = Path(m["asset"]["source"]["path"])
    out = Path(args.out)
    if out.exists():
        if any(out.iterdir()) and not (out / "data-mapping.json").exists():
            raise SystemExit(f"--out {out} is not empty and is not an app package folder; pick a new folder.")
        shutil.rmtree(out)
    out.mkdir(parents=True)

    text = aam.read_text(src, limit=-1)  # the whole file: the package must not cut the source off
    removed = 0
    if args.strip_data:
        text, removed = aam.strip_hardcoded_data(text)
    (out / src.name).write_text(text)

    art = m.get("artifact") or {}
    datasets = art.get("hardcoded_datasets", [])
    if mapping is None:
        mapping = {"datasets": {
            (d.get("name") or f"dataset_{i}"): {
                "table": "<connectionId>:DB.SCHEMA.TABLE  # fill in from Sigma MCP search/describe",
                "columns": {c: "<WAREHOUSE_COLUMN>" for c in d.get("columns", [])},
                "rows_in_source": d.get("rows"),
            } for i, d in enumerate(datasets, 1)}}
    (out / "data-mapping.json").write_text(json.dumps(mapping, indent=2) + "\n")
    unmapped = [k for k, v in mapping.get("datasets", {}).items() if "<" in str(v.get("table", "<"))]

    mapping_lines = []
    for k, v in mapping.get("datasets", {}).items():
        cols = ", ".join(f"{a} → {b}" for a, b in (v.get("columns") or {}).items())
        tbl = str(v.get("table"))
        if ":" in tbl and not tbl.startswith("<"):
            conn, path = tbl.split(":", 1)
            tbl = f"{path}` (connection `{conn}`)"
        else:
            tbl = tbl + "`"
        mapping_lines.append(f"- `{k}` → `{tbl}" + (f": {cols}" if cols else "")
                             + (f". Note: {v['note']}" if v.get("note") else ""))
    if not mapping_lines:
        mapping_lines = ["- No embedded datasets were detected. Point the app at: <fill in tables>"]

    # Where saved entries go: the data tables' connection is often read-only (e.g. a sample
    # database), so the mapping can name a write-back connection for the app's input tables.
    wb = mapping.get("writeback") or {}
    if wb.get("connectionId"):
        where = f"connection `{wb['connectionId']}`" + (f", write-back schema `{wb['schema']}`" if wb.get("schema") else "")
        writeback_line = (f"\n- Save entries (plans, notes, approvals) in Sigma input tables on {where}. "
                          "The data tables' connection may not allow writes.")
    else:
        writeback_line = ""

    shot_name = None
    if args.screenshot:
        sp = Path(args.screenshot)
        shot_name = "screenshot" + sp.suffix.lower()
        shutil.copy(sp, out / shot_name)

    vendor_changes = []
    if art.get("network_calls"):
        vendor_changes.append("\n- The original calls an API or the chat model directly. Re-create those calls as Sigma "
                              "actions or an agent tool; do not embed keys.")
    tpl = (HERE.parent / "templates" / "app-prompt.md").read_text()
    prompt = (tpl.replace("{{purpose}}", args.purpose or f"{m['asset']['name']} — describe the purpose in one sentence.")
                 .replace("{{framework}}", art.get("framework", "web"))
                 .replace("{{platform}}", PLATFORM_NAMES.get(m["asset"]["source"]["platform"], m["asset"]["source"]["platform"]))
                 .replace("{{source_file}}", src.name + (f", screenshot {shot_name}" if shot_name else ""))
                 .replace("{{data_mapping}}", "\n".join(mapping_lines))
                 .replace("{{inputs}}", bullets(args.inputs, f"- (list the inputs; the source has {art.get('input_signals', 0)} input signals)"))
                 .replace("{{vendor_changes}}", "".join(vendor_changes) + writeback_line)
                 .replace("{{reference_files}}", "source and screenshot" if shot_name else "source")
                 .replace("{{leave_out}}", bullets(args.leave_out, "- No exclusions."))
                 .replace("{{acceptance}}", args.acceptance or "A user can complete the app's main task end to end."))
    (out / "prompt.md").write_text(prompt)
    # Same brief with the files pasted in, for when files can't be uploaded (or the uploader
    # refuses .jsx): paste this one prompt and attach the mapped tables as data sources.
    lang = {"react": "jsx", "html": "html"}.get(art.get("framework", ""), "")
    mapping_text = json.dumps(mapping, indent=2)
    # A fence longer than any backtick run inside, so a ``` in the source can't close it early.
    fence = "`" * max([3] + [len(r) + 1 for r in re.findall(r"`{3,}", text + mapping_text)])
    inline = (prompt.replace("Rebuild the attached app", "Rebuild the app below")
                    .replace("The attached source has", "The source below has")
                    .replace("Use the attached source", "Use the source below")
                    .replace("(full mapping in `data-mapping.json`)", "(full mapping below)")
              + "\n\n## Data mapping (data-mapping.json)\n" + fence + "json\n" + mapping_text
              + "\n" + fence + "\n\n## Original source (" + src.name + ", sample data only)\n" + fence + lang + "\n"
              + text.rstrip() + "\n" + fence + "\n")
    (out / "prompt-inline.md").write_text(inline)

    readme = [f"# App package: {m['asset']['name']}", "",
              "1. Open the app builder and start a new app.",
              "2. Paste `prompt.md` as the prompt.",
              f"3. Upload `{src.name}`" + (f", `{shot_name}`" if shot_name else "") + " and `data-mapping.json`.",
              "   Can't upload files? Paste `prompt-inline.md` instead (it has the source and mapping in it)",
              "   and attach the mapped tables with Add › Attach data source.",
              "4. After the build, check every number against the mapped tables (Sigma MCP `query`).", "",
              "## Notes",
              f"- Embedded arrays trimmed to sample rows: {removed}" if args.strip_data else
              "- Source uploaded unmodified (embedded data included). Consider --strip-data.",
              ]
    if unmapped:
        readme.append(f"- UNMAPPED datasets (fill in data-mapping.json before handing off): {', '.join(unmapped)}")
    for g in m["targets"]["sigma"]["gaps"]:
        readme.append(f"- Gap: {g}")
    readme.append("- If the app builder is not enabled for this org, keep this package: it is ready to run later, or use it "
                  "as the brief for a manual Sigma data app build.")
    (out / "README.md").write_text("\n".join(readme) + "\n")

    zpath = out.parent / (out.name + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(out.iterdir()):
            # fixed timestamp and mode, so the same package gives the same zip bytes
            info = zipfile.ZipInfo(f.name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, f.read_bytes())

    t = m["targets"]["sigma"]
    t["app_package"] = str(zpath.resolve())
    t["status"] = "packaged"
    mp.write_text(json.dumps(m, indent=2) + "\n")
    print(f"Package: {out}/  ({zpath.name})")
    if unmapped:
        print(f"WARNING: {len(unmapped)} dataset(s) still unmapped: {', '.join(unmapped)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
