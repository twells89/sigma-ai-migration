#!/usr/bin/env python3
"""Phase 8 (dashboards): check a rebuilt chart's numbers against the data embedded in the source artifact.

Usage:
  python3 scripts/compare-values.py --manifest m.aam.json --dataset revenueByRegion \
      --actual sigma-result.csv --key region=REGION --map revenue=TOTAL_REVENUE [--map orders=ORDERS] \
      [--tolerance 0.005]

--actual is the result of querying the rebuilt Sigma element (Sigma MCP `query`, or the REST
export of the element), saved as CSV or JSON (list of objects). --key / --map pair a source
field with the Sigma column. Repeat --key (or comma-separate pairs) for a composite key.
Numbers compare within --tolerance; text compares trimmed and case-blind. When only one field
was rounded in the source, give it its own tolerance: --map margin=MARGIN~0.005

Charts often draw data derived in code (`topFive = [...rows].sort(…).slice(0, 5)`), which has
no rows of its own in the source. Check it from its base dataset:
  --dataset rows --sort revenue:desc --limit 5        # top 5
  --dataset rows --where region=West                  # a filtered view

A chat artifact's embedded data is a snapshot from when the chat ran, so differences
can be real data changes rather than build errors. The report says which rows differ;
a person decides whether the warehouse table is the right source.
"""
import argparse
import csv
import json
import re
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


def parse_map(text: str, default_tol: float) -> tuple:
    """"field=COLUMN" or "field=COLUMN~0.005" -> (field, column, tolerance)."""
    if "=" not in text:
        raise SystemExit(f"--map {text!r}: use sourceField=SigmaColumn[~tolerance].")
    field, col = text.split("=", 1)
    tol = default_tol
    if "~" in col:
        col, t = col.rsplit("~", 1)
        try:
            tol = float(t)
        except ValueError:
            raise SystemExit(f"--map {text!r}: {t!r} is not a tolerance.")
    return field, col, tol


def select_rows(rows: list, where: list, sort: str, limit: int) -> list:
    """The base rows after --where, --sort and --limit (stable sort; nulls last)."""
    fields = {k for r in rows for k in r}

    def known(f: str) -> str:
        if f not in fields:
            raise SystemExit(f"Field {f!r} is not in the source dataset. Fields: {', '.join(sorted(fields))}")
        return f

    for w in where:
        if "=" not in w:
            raise SystemExit(f"--where {w!r}: use field=value.")
        f, v = w.split("=", 1)
        known(f)
        rows = [r for r in rows if str(r.get(f)).strip().casefold() == v.strip().casefold()]
    if sort:
        f, _, direction = sort.partition(":")
        known(f)
        if direction not in ("", "asc", "desc"):
            raise SystemExit(f"--sort {sort!r}: use field, field:asc or field:desc.")
        have = [r for r in rows if not is_empty(r.get(f))]
        numeric = all(num(r[f]) is not None for r in have)
        have.sort(key=lambda r: num(r[f]) if numeric else str(r[f]), reverse=direction == "desc")
        rows = have + [r for r in rows if is_empty(r.get(f))]
    if limit is not None:
        if limit < 1:
            raise SystemExit("--limit must be 1 or more.")
        rows = rows[:limit]
    if (where or limit) and not rows:
        raise SystemExit("No source rows left after --where; nothing to compare.")
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--actual", required=True)
    ap.add_argument("--key", required=True, action="append",
                    help="sourceField=SigmaColumn; repeat it (or comma-separate pairs) for a composite key")
    ap.add_argument("--map", action="append", default=[], help="sourceField=SigmaColumn[~tolerance] (repeatable)")
    ap.add_argument("--tolerance", type=float, default=0.0,
                    help="relative tolerance; default 0 = exact match (loosen only if the source rounded its numbers)")
    ap.add_argument("--where", action="append", default=[], help="keep source rows where field=value (repeatable)")
    ap.add_argument("--sort", help="sort the source rows: field[:desc] (use with --limit)")
    ap.add_argument("--limit", type=int, help="keep the first N source rows after --where and --sort")
    args = ap.parse_args()

    mp = Path(args.manifest)
    m = json.loads(mp.read_text())
    src = aam.read_text(resolve_source(m["asset"]["source"]["path"], mp))
    datasets = aam.extract_datasets(src)
    if args.dataset not in datasets:
        hint = ""
        if re.search(r"\b(?:const|let|var)\s+" + re.escape(args.dataset) + r"\b", src):
            hint = (" It is computed in the source: use its base dataset with --where, --sort and --limit.")
        raise SystemExit(f"Dataset {args.dataset!r} not found. Available: {', '.join(datasets)}.{hint}")
    expected = select_rows(datasets[args.dataset], args.where, args.sort, args.limit)
    actual = load_rows(Path(args.actual))
    keys = [p.split("=", 1) for k in args.key for p in k.split(",") if p.strip()]
    if any(len(k) != 2 for k in keys):
        raise SystemExit("--key takes sourceField=SigmaColumn pairs.")
    src_key = lambda row: " | ".join(str(row.get(f)).strip().lower() for f, _ in keys)  # noqa: E731
    act_key = lambda row: " | ".join(str(row.get(c)).strip().lower() for _, c in keys)  # noqa: E731
    show_key = lambda row: " | ".join(str(row.get(f)) for f, _ in keys)  # noqa: E731
    pairs = [parse_map(x, args.tolerance) for x in args.map]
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
        for sf, ac, tol in pairs:
            ev, av = num(e.get(sf)), num(a.get(ac))
            both_empty = is_empty(e.get(sf)) and is_empty(a.get(ac))
            if ev is None and av is None and not both_empty:
                # text on both sides (a brand, a label): compare as text, trimmed and case-blind
                ev, av = str(e.get(sf)).strip(), str(a.get(ac)).strip()
                ok = ev.casefold() == av.casefold()
            else:
                ok = both_empty or (ev is not None and av is not None
                                    and abs(ev - av) <= max(tol * abs(ev), 1e-6))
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
