#!/usr/bin/env python3
"""Phase 8 (dashboards): check a rebuilt chart's numbers against the data embedded in the source artifact.

Usage:
  python3 scripts/compare-values.py --manifest m.aam.json --dataset revenueByRegion \
      --actual sigma-result.csv --key region=REGION --map revenue=TOTAL_REVENUE [--map orders=ORDERS] \
      [--tolerance 0.005]

--actual is the result of querying the rebuilt Sigma element (Sigma MCP `query`, or the REST
export of the element), saved as CSV or JSON (list of objects). --key / --map pair a source
field with the Sigma column. Repeat --key (or comma-separate pairs) for a composite key.
Numbers compare within --tolerance; text compares trimmed and case-blind.

A chat artifact's embedded data is a snapshot from when the chat ran, so differences
can be real data changes rather than build errors. The report says which rows differ;
a person decides whether the warehouse table is the right source.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import aam  # noqa: E402


def load_rows(p: Path) -> list[dict]:
    if p.suffix.lower() == ".csv":
        with open(p, newline="") as fh:
            return list(csv.DictReader(fh))
    data = json.loads(p.read_text())
    if isinstance(data, dict):
        data = data.get("rows") or data.get("data") or []
    return data


def num(v):
    """A number from a cell: drops thousands commas, a currency sign and a trailing %.
    "20.8%" reads as 20.8 (not 0.208): map a Sigma ratio column with that in mind."""
    try:
        return float(str(v).strip().replace(",", "").replace("$", "").rstrip("%"))
    except (TypeError, ValueError):
        return None


def is_empty(v) -> bool:
    """A null in the source or an empty cell in Sigma's export."""
    return v is None or str(v).strip().lower() in ("", "null", "none")


def resolve_source(path: str, manifest: Path) -> Path:
    """The manifest stores the export path as read-exports saw it, usually relative to the
    folder it ran in. Try the current folder, then the manifest's folder and its parents."""
    p = Path(path)
    if p.is_absolute() or p.is_file():
        if p.is_file():
            return p
    else:
        for base in manifest.resolve().parents:
            if (base / p).is_file():
                return base / p
    raise SystemExit(f"Source file {path!r} (from the manifest's asset.source.path) not found "
                     f"in the current folder or above {manifest.parent}. Run from the folder "
                     "read-exports.py ran in, or fix the path in the manifest.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--actual", required=True)
    ap.add_argument("--key", required=True, action="append",
                    help="sourceField=SigmaColumn; repeat it (or comma-separate pairs) for a composite key")
    ap.add_argument("--map", action="append", default=[], help="sourceField=SigmaColumn (repeatable)")
    ap.add_argument("--tolerance", type=float, default=0.0,
                    help="relative tolerance; default 0 = exact match (loosen only if the source rounded its numbers)")
    args = ap.parse_args()

    mp = Path(args.manifest)
    m = json.loads(mp.read_text())
    src = aam.read_text(resolve_source(m["asset"]["source"]["path"], mp))
    datasets = aam.extract_datasets(src)
    if args.dataset not in datasets:
        raise SystemExit(f"Dataset {args.dataset!r} not found. Available: {', '.join(datasets)}")
    expected = datasets[args.dataset]
    actual = load_rows(Path(args.actual))
    keys = [p.split("=", 1) for k in args.key for p in k.split(",") if p.strip()]
    if any(len(k) != 2 for k in keys):
        raise SystemExit("--key takes sourceField=SigmaColumn pairs.")
    src_key = lambda row: " | ".join(str(row.get(f)).strip().lower() for f, _ in keys)  # noqa: E731
    act_key = lambda row: " | ".join(str(row.get(c)).strip().lower() for _, c in keys)  # noqa: E731
    show_key = lambda row: " | ".join(str(row.get(f)) for f, _ in keys)  # noqa: E731
    pairs = [x.split("=", 1) for x in args.map]
    amap, dupes = {}, []
    for r in actual:
        k = act_key(r)
        if k in amap:
            dupes.append(k)
        amap[k] = r

    rows, bad = [], 0
    for e in expected:
        k = src_key(e)
        a = amap.get(k)
        if a is None:
            rows.append((show_key(e), "missing in Sigma", "", "", ""))
            bad += 1
            continue
        for sf, ac in pairs:
            ev, av = num(e.get(sf)), num(a.get(ac))
            both_empty = is_empty(e.get(sf)) and is_empty(a.get(ac))
            if ev is None and av is None and not both_empty:
                # text on both sides (a brand, a label): compare as text, trimmed and case-blind
                ev, av = str(e.get(sf)).strip(), str(a.get(ac)).strip()
                ok = ev.casefold() == av.casefold()
            else:
                ok = both_empty or (ev is not None and av is not None
                                    and abs(ev - av) <= max(args.tolerance * abs(ev), 1e-6))
            bad += 0 if ok else 1
            rows.append((show_key(e), sf, ev, av, "match" if ok else "DIFF"))
    extra = set(amap) - {src_key(e) for e in expected}
    bad += len(extra) + len(dupes)

    print(f"{'KEY':<18} {'FIELD':<14} {'SOURCE':>14} {'SIGMA':>14}  RESULT")
    for r in rows:
        print(f"{str(r[0]):<18} {str(r[1]):<14} {str(r[2]):>14} {str(r[3]):>14}  {r[4]}")
    if extra:
        print(f"Rows only in Sigma: {', '.join(sorted(extra))}")
    if dupes:
        print(f"Keys repeated in Sigma (each repeat counts as a difference): {', '.join(sorted(set(dupes)))}")
    verdict = "pass" if bad == 0 else f"{bad} difference(s)"
    print(f"\nResult: {verdict}")

    v = m.setdefault("validation", {})
    v.setdefault("value_checks", []).append({"dataset": args.dataset, "actual": args.actual, "result": verdict,
                                             "rows_only_in_sigma": sorted(extra),
                                             "keys_repeated_in_sigma": sorted(set(dupes))})
    mp.write_text(json.dumps(m, indent=2) + "\n")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
