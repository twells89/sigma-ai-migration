#!/usr/bin/env python3
"""Validate AI Asset Manifest files against the v0.1 contract in refs/manifest.md.

Usage: python3 scripts/validate-manifest.py ./ai-migration/manifests/*.aam.json
Exit code 1 if any manifest is invalid.
"""
import json
import sys
from pathlib import Path

TYPES = {"agent", "skill", "knowledge", "artifact-dashboard", "artifact-app", "tool", "workflow", "interop"}
TARGETS = {"sigma-agent", "sigma-workbook", "app-package", "sigma-mcp-connector", "sigma-automated-action",
           "warehouse-or-search-service", "none", "review"}
FIDELITY = {"direct", "partial", "assisted", "manual", "n/a"}
STATUS = {"planned", "approved", "built", "verified", "packaged", "skipped", "failed"}
KCLASS = {"structured", "unstructured", "code", "unknown"}


def check(m: dict) -> list[str]:
    errs = []
    if m.get("aam_version") != "0.1":
        errs.append("aam_version must be '0.1'")
    a = m.get("asset") or {}
    for k in ("id", "name", "type", "source"):
        if not a.get(k):
            errs.append(f"asset.{k} is required")
    if a.get("type") and a["type"] not in TYPES:
        errs.append(f"asset.type '{a['type']}' not in {sorted(TYPES)}")
    src = a.get("source") or {}
    for k in ("platform", "kind", "path"):
        if not src.get(k):
            errs.append(f"asset.source.{k} is required")
    ins = m.get("instructions") or {}
    if a.get("type") in ("agent", "skill") and not (ins.get("text") or "").strip():
        errs.append("instructions.text is empty for an agent/skill (capture it manually before building)")
    for i, k in enumerate(m.get("knowledge") or []):
        if k.get("class") not in KCLASS:
            errs.append(f"knowledge[{i}].class invalid")
    t = (m.get("targets") or {}).get("sigma") or {}
    if t.get("kind") not in TARGETS:
        errs.append(f"targets.sigma.kind '{t.get('kind')}' invalid")
    if t.get("fidelity") not in FIDELITY:
        errs.append(f"targets.sigma.fidelity '{t.get('fidelity')}' invalid")
    if t.get("status") not in STATUS:
        errs.append(f"targets.sigma.status '{t.get('status')}' invalid")
    if t.get("status") in ("built", "verified") and not t.get("workbook_id"):
        errs.append("targets.sigma.workbook_id required once status is built/verified")
    if t.get("status") == "packaged" and not t.get("app_package"):
        errs.append("targets.sigma.app_package required once status is packaged")
    for i, x in enumerate(t.get("tools") or []):
        if not (isinstance(x, dict) and x.get("toolId") and x.get("kind")):
            errs.append(f"targets.sigma.tools[{i}] needs toolId and kind")
    if not isinstance(t.get("gaps", []), list):
        errs.append("targets.sigma.gaps must be a list")
    return errs


def main() -> int:
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    files = [Path(p) for p in sys.argv[1:] if not p.endswith("index.json")]
    if not files:
        print(__doc__)
        return 2
    bad = 0
    for f in files:
        try:
            errs = check(json.loads(f.read_text()))
        except Exception as e:  # noqa: BLE001
            errs = [f"unreadable JSON: {e}"]
        if errs:
            bad += 1
            print(f"FAIL {f}")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"ok   {f}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
