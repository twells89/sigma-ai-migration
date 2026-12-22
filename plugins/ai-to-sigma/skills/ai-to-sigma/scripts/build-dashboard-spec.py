#!/usr/bin/env python3
"""Phase 6: turn a dashboard artifact's manifest and a dataset-to-table mapping into a workbook spec.

Usage:
  python3 scripts/build-dashboard-spec.py --manifest m.aam.json --mapping m.mapping.json \
      --folder-id <folderId> [--workbook-name "name"] --out ./ai-migration/specs/<id>.workbook.json

Writes the POST /v2/workbooks body {name, folderId, description, contents} and prints what
was built and what was skipped, with reasons. It calls no API: dry-run and create with
scripts/post-workbook.py.

Mapping (same "datasets" shape app-package.py reads; table and column names come from you,
from Sigma MCP `describe`; the script never invents one):

{
  "title": "page name",                        optional
  "datasets": {
    "<artifact dataset name>": {
      "table": "<connectionId>:DB.SCHEMA.TABLE",
      "source_columns": ["PRICE", "DATE"],     warehouse columns formulas and filters may use
      "columns": {                             artifact field -> one of:
        "region": "STORE_REGION",                a warehouse column
        "month":  {"date": "DATE", "bucket": "month", "format": "%Y-%m"},   month | day | quarter
                                                 (a quarter is "Q1".."Q4" with no year: filter to one year)
        "size":   {"formula": "Upper([BRAND])"},                            row-level formula
        "revenue": {"agg": "Sum([PRICE] * [QUANTITY])"}                     aggregate (ratios too)
                                   add "number_format": "$,.0f" | ".1%" | ",.2f" … (default: up to 2 decimals)
      },
      "filters": [{"column": "BRAND", "in": ["A", "B"]},                    optional row filters
                  {"column": "DATE", "from": "2026-01-01", "before": "2026-07-01"},
                  {"formula": "[QUANTITY] > 0"}],
      "top":  {"by": "revenue", "count": 5,    optional; "by" is an agg field
               "tie_break": {"field": "order", "order": "asc", "scale": 1000000000}},
      "sort": {"by": "revenue", "direction": "desc"}                        optional
    }
  },
  "derived": {"topFive": {"from": "<dataset>", "columns": {}, "filters": [], "top": {}, "sort": {}}},
  "charts":  [{"dataset": "d", "type": "bar", "x": "field", "y": ["field"], "title": "t",
               "manifest_chart": 0, "stacking": "none|stacked", "orientation": "horizontal",
               "y2": ["field"]}],                 composed only: y fields drawn on a second axis
  "kpis":    [{"dataset": "d", "value": "agg field", "title": "Revenue",
               "note": "{{d.change}} vs last quarter"}],      optional live text under the tile
  "texts":   [{"title": "Talking points", "items": [{"head": "…", "body": "{{d.revenue}} in total"}]}],
  "tables":  [{"dataset": "d", "fields": ["a", "b"], "title": "t"}],
  "controls": [{"dataset": "d", "field": "region", "values": ["West", "East"], "default": "West"}]
}

Instead of "table", a dataset can read a query, for joins: "connection": "<connectionId>", "sql":
"SELECT …" (one statement); "columns" and formulas then name the query's output columns.
A control's "also": ["other dataset"] filters more datasets that have the same field.

In text, {{dataset.field}} becomes that agg field's live formula, so it follows filters and new
data. Words that make a claim should be a field too: {"agg": "If(… > 0, \"up\", \"down\")", "text": true}.
"label" on a column sets the name shown in tables, legends and tooltips.

"derived" says which dataset a computed chart variable (topFive, joined, filtered) comes from;
without it that chart is skipped. "charts" declares what the manifest can't say (Chart.js, D3,
Plotly, extra datasets); "manifest_chart" (0-based) replaces that manifest chart. Chart types:
bar, line, area, pie, donut, scatter, composed, radar (built as bar).

"tie_break" ranks by  by*scale -/+ Max(field): the field must be a number, and scale must be
larger than its range divided by the smallest difference between two "by" values.

The result has a dashboard page and a hidden data page holding one source table per dataset
(row filters and controls sit there, so every chart reading it is filtered).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import aam  # noqa: E402
import dashboards  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--folder-id", required=True, help="target folder (My Documents: homeFolderId)")
    ap.add_argument("--workbook-name", help="workbook name (default: the artifact's name)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    m = aam.load_manifest(args.manifest)
    mapping = aam.load_json_file(args.mapping, "mapping")
    try:
        contents, b = dashboards.build(m, mapping, dashboards.source_text(m, Path(args.manifest)))
    except (KeyError, TypeError, AttributeError) as e:
        raise SystemExit(f"Can't build from this manifest and mapping ({type(e).__name__}: {e}). "
                         "Check the mapping against --help and the manifest with scripts/validate-manifest.py.")
    for el in contents["elements"]:
        if str(el.get("source", {}).get("connectionId", "")).startswith("<"):
            print("WARNING: the connection id is still a placeholder; fill it in before posting.", file=sys.stderr)
            break

    src = m["asset"]["source"]
    spec = {
        "name": args.workbook_name or m["asset"]["name"],
        "folderId": args.folder_id,
        "description": f"Migrated by ai-to-sigma from {src.get('platform')} ({src.get('kind')}). "
                       f"Manifest: {m['asset']['id']}",
        "contents": contents,
    }
    out = Path(args.out)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(spec, indent=2) + "\n")
    except OSError as e:
        raise SystemExit(f"Can't write {out}: {e.strerror or e}")

    print(f"Wrote {out}")
    for title, items in (("Built", b.built), ("Skipped", b.skipped), ("Notes", b.notes)):
        print(f"{title} ({len(items)}):")
        for line in items:
            print(f"  - {line}")
    print("Next: dry-run it with scripts/post-workbook.py --dry-run before creating.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
