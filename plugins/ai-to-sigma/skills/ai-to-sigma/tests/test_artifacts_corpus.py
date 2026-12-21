"""Workstream C1: chart detection, dataset extraction and compare-values on the artifact corpus.

Run: python3 -m unittest tests.test_artifacts_corpus   (from the skill folder)

Tests named test_bug_* assert what a correct reader should do and currently fail; each docstring
has a one-line diagnosis. The corpus values are offline placeholders (see the corpus README).
"""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402

CORPUS = SKILL / "fixtures" / "artifacts-corpus"
COMPARE = SKILL / "scripts" / "compare-values.py"

R = "recharts"
CJS = "chart.js-or-similar"

# file -> (chart_libs, charts as (library, type, data, x, y), datasets as {name: rows})
# Charts listed here are what a correct reader finds; where the current reader is known to be
# wrong the expectation lives in a test_bug_* test instead and the entry holds None for that field.
EXPECTED = {
    "01-monthly-line.jsx": (["recharts"], [(R, "line", "monthlyRevenue", "month", ["revenue", "profit"])],
                            {"monthlyRevenue": 6}),
    "02-stacked-grouped-bars.jsx": (["recharts"],
                                    [(R, "bar", "familyByRegion", "region", ["audio", "video", "mobile"]),
                                     (R, "bar", "costVsRevenue", "region", ["cost", "revenue"])],
                                    {"familyByRegion": 4, "costVsRevenue": 4}),
    "03-pie-donut.jsx": (["recharts"], [(R, "pie", None, "brand", ["revenue"]), (R, "pie", None, "family", ["orders"])],
                         {"brandShare": 4, "familyShare": 3}),
    "04-kpi-tiles.jsx": ([], [], {"kpis": 4}),
    "05-orders-table.html": ([], [], {"orders": 5}),
    "06-price-scatter.jsx": (["recharts"], [(R, "scatter", None, "price", None)], {"brandPoints": 5}),
    "07-filter-control.jsx": (["recharts"], [(R, "bar", "filtered", "brand", ["revenue"])], {None: 6}),
    "08-joined-datasets.jsx": (["recharts"], [(R, "bar", "joined", "brand", ["revenue", "units"])],
                               {"revenueByBrand": 4, "unitsByBrand": 4}),
    "09-computed-topn.jsx": (["recharts"], [(R, "bar", "topFive", None, ["revenue"])], {"brandEconomics": 7}),
    "10-top-brands-d3.html": (["d3"], [], {"topBrands": 5}),
    "11-chartjs-orders.html": (["chart.js"], [(CJS, "bar", None, None, []), (CJS, "doughnut", None, None, [])],
                               {"regionOrders": 5}),
    "12-date-strings.jsx": (["recharts"], [(R, "area", "dailyOrders", "day", ["orders"])],
                            {"dailyOrders": 4, "usDates": 3, "timestamps": 3}),
    "13-formatted-strings.jsx": (["recharts"], [(R, "composed", "regionMargins", "region", ["revenue", "margin"])],
                                 {"regionMargins": 5}),
    "14-nulls-and-nesting.jsx": (["recharts"], [(R, "radar", "storeScores", None, ["rating"])],
                                 {"storeScores": 4, "West": 3, "East": 3}),
    "15-plotly-funnel.html": (["plotly"], [(CJS, "bar", None, None, [])], {"stages": 4}),
}


def src_of(name):
    return aam.read_text(CORPUS / name)


class Corpus(unittest.TestCase):
    def test_corpus_is_complete(self):
        arts = sorted(p.name for p in CORPUS.iterdir() if p.suffix in (".jsx", ".html"))
        self.assertEqual(arts, sorted(EXPECTED))
        for a in arts:
            self.assertTrue((CORPUS / (Path(a).stem + ".sql")).is_file(), f"{a} has no .sql next to it")
        self.assertTrue((CORPUS / "README.md").is_file())

    def test_corpus_has_no_identifiers(self):
        for p in CORPUS.iterdir():
            text = p.read_text()
            self.assertEqual(aam.scan_sensitive(text), [], p.name)
            self.assertNotRegex(text, r"https?://(?!cdn\.example\.invalid)", p.name)
            self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", p.name)

    def test_libraries_and_framework(self):
        for name, (libs, _, _) in EXPECTED.items():
            a = aam.analyze_artifact(CORPUS / name)
            self.assertEqual(a["chart_libs"], libs, name)
            self.assertEqual(a["framework"], "react" if name.endswith(".jsx") else "html", name)

    def test_chart_types_found(self):
        """Every chart's library and type is found, in document order."""
        for name, (_, charts, _) in EXPECTED.items():
            got = [(c["library"], c["type"]) for c in aam.find_charts(src_of(name))]
            self.assertEqual(got, [(c[0], c[1]) for c in charts], name)

    def test_chart_data_and_axes(self):
        """Data key, x field and y series per chart, for artifacts where the reader is right today."""
        skip = {"03-pie-donut.jsx", "06-price-scatter.jsx", "09-computed-topn.jsx", "14-nulls-and-nesting.jsx"}
        for name, (_, charts, _) in EXPECTED.items():
            if name in skip:
                continue
            got = [(c["library"], c["type"], c["data"], c["x"], c["y"]) for c in aam.find_charts(src_of(name))]
            self.assertEqual(got, charts, name)

    def test_chart_data_keys_where_axes_are_odd(self):
        got = {n: [c["data"] for c in aam.find_charts(src_of(n))]
               for n in ("09-computed-topn.jsx", "14-nulls-and-nesting.jsx")}
        self.assertEqual(got["09-computed-topn.jsx"], ["topFive"])
        self.assertEqual(got["14-nulls-and-nesting.jsx"], ["storeScores"])

    def test_datasets_names_and_row_counts(self):
        for name, (_, _, datasets) in EXPECTED.items():
            if name == "07-filter-control.jsx":
                continue  # dataset naming for useState is test_bug_usestate_dataset_unnamed
            got = {k: len(v) for k, v in aam.extract_datasets(src_of(name)).items()}
            self.assertEqual(got, datasets, name)

    def test_usestate_dataset_found_with_six_rows(self):
        ds = aam.extract_datasets(src_of("07-filter-control.jsx"))
        self.assertEqual([len(v) for v in ds.values()], [6])
        self.assertEqual(ds[next(iter(ds))][0], {"region": "West", "brand": "Samsung", "revenue": 190100000})

    def test_analyze_artifact_matches_extract(self):
        for name, (_, charts, datasets) in EXPECTED.items():
            a = aam.analyze_artifact(CORPUS / name)
            self.assertEqual(len(a["charts"]), len(charts), name)
            self.assertEqual(sorted(d["rows"] for d in a["hardcoded_datasets"]), sorted(datasets.values()), name)

    def test_kinds(self):
        # a lone <select> filter is a dashboard control, not a write-back app
        for name in ("07-filter-control.jsx", "01-monthly-line.jsx", "04-kpi-tiles.jsx", "05-orders-table.html", "10-top-brands-d3.html"):
            self.assertEqual(aam.analyze_artifact(CORPUS / name)["kind"], "artifact-dashboard", name)

    def test_values_parse_with_types(self):
        ds = aam.extract_datasets(src_of("01-monthly-line.jsx"))["monthlyRevenue"]
        self.assertEqual(ds[0], {"month": "2026-01", "revenue": 48210000.5, "profit": 9650000.25})
        self.assertIsInstance(ds[3]["revenue"], int)  # 50340000 has no decimals
        d = aam.extract_datasets(src_of("12-date-strings.jsx"))
        self.assertEqual(d["dailyOrders"][0], {"day": "2026-03-01", "orders": 1840})
        self.assertEqual(d["usDates"][1], {"date": "03/02/2026", "revenue": 5801250})
        self.assertEqual(d["timestamps"][2]["ts"], "2026-03-03T00:00:00Z")

    def test_formatted_strings_stay_strings(self):
        rows = aam.extract_datasets(src_of("13-formatted-strings.jsx"))["regionMargins"]
        self.assertEqual(rows[0], {"region": "West", "revenue": "$731,529,620.61", "margin": "20.8%"})

    def test_nulls_negatives_and_scientific(self):
        rows = aam.extract_datasets(src_of("14-nulls-and-nesting.jsx"))["storeScores"]
        self.assertEqual(rows[0]["profit"], 1.2e6)
        self.assertIsNone(rows[1]["profit"])
        self.assertIsNone(rows[1]["rating"])
        self.assertEqual(rows[2]["profit"], -45000.5)
        self.assertIsNone(rows[2]["returns"])
        self.assertEqual(rows[3], {"store": "Prairie", "profit": 880000, "returns": 190, "rating": 4.1})
        self.assertEqual(set(rows[1]), {"store", "profit", "returns", "rating"})  # null keys are kept

    def test_object_keyed_datasets(self):
        ds = aam.extract_datasets(src_of("14-nulls-and-nesting.jsx"))
        self.assertEqual(ds["West"][2], {"quarter": "Q3", "revenue": 190200000})
        self.assertEqual(ds["East"][0], {"quarter": "Q1", "revenue": 112000000})

    def test_html_table_dataset(self):
        ds = aam.extract_datasets(src_of("05-orders-table.html"))
        self.assertEqual(ds["orders"][4], {"order": "PO-100235", "brand": "Apple", "qty": 5, "revenue": 6495})

    def test_strip_data_keeps_three_rows(self):
        for name in EXPECTED:
            out, _ = aam.strip_hardcoded_data(src_of(name), keep_rows=3)
            for k, rows in aam.extract_datasets(out).items():
                self.assertLessEqual(len(rows), 3, f"{name}:{k}")

    def test_read_paths_builds_a_manifest_per_artifact(self):
        ms = aam.read_paths([str(CORPUS)], tempfile.mkdtemp())
        arts = [m for m in ms if m["asset"]["type"].startswith("artifact-")]
        self.assertEqual(len(arts), len(EXPECTED))
        # the .sql and README files beside them are read as knowledge, not artifacts
        self.assertEqual({m["asset"]["type"] for m in ms} - {"artifact-dashboard", "artifact-app"}, {"knowledge"})
        for m in arts:
            self.assertEqual(m["governance"]["sensitive_findings"], [])

    # ---- known bugs ----

    def test_bug_pie_data_on_child(self):
        """aam.py:find_charts reads data= only from the <PieChart> tag, but Recharts puts it on <Pie data={...}>, so data is None."""
        got = [c["data"] for c in aam.find_charts(src_of("03-pie-donut.jsx"))]
        self.assertEqual(got, ["brandShare", "familyShare"])

    def test_bug_scatter_data_and_series(self):
        """aam.py:find_charts misses <Scatter data={...}> (data None) and the numeric YAxis dataKey (y is empty)."""
        c = aam.find_charts(src_of("06-price-scatter.jsx"))[0]
        self.assertEqual((c["data"], c["x"], c["y"]), ("brandPoints", "price", ["margin"]))

    def test_bug_vertical_bar_category_axis(self):
        """aam.py:find_charts only reads <XAxis dataKey>; a layout="vertical" chart keeps its category on <YAxis dataKey>, so x is None."""
        c = aam.find_charts(src_of("09-computed-topn.jsx"))[0]
        self.assertEqual(c["x"], "brand")

    def test_bug_radar_angle_axis(self):
        """aam.py:find_charts ignores <PolarAngleAxis dataKey>, so a radar chart has no category field (x is None)."""
        c = aam.find_charts(src_of("14-nulls-and-nesting.jsx"))[0]
        self.assertEqual(c["x"], "store")

    def test_bug_usestate_dataset_unnamed(self):
        """aam.py:find_hardcoded_datasets names a dataset only from `const x =` or `x:`/`x=`, so `const [rows] = useState([...])` becomes dataset_1 and --dataset rows fails."""
        self.assertEqual(list(aam.extract_datasets(src_of("07-filter-control.jsx"))), ["rows"])


# ---------------------------------------------------------------------------
# compare-values.py
# ---------------------------------------------------------------------------

class CompareValues(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "exports").mkdir()
        (self.tmp / "results" / "manifests").mkdir(parents=True)
        for p in CORPUS.glob("*.jsx"):
            shutil.copy(p, self.tmp / "exports" / p.name)
        self.manifest = self.tmp / "results" / "manifests" / "m.aam.json"

    def run_compare(self, artifact, dataset, rows, key, maps, tolerance=None, suffix="csv", raw=None):
        self.manifest.write_text(json.dumps({"asset": {"source": {"path": f"exports/{artifact}"}}}))
        actual = self.tmp / f"actual.{suffix}"
        if raw is not None:
            actual.write_text(raw)
        elif suffix == "csv":
            cols = list(rows[0]) if rows else [key.split("=")[1]]
            with open(actual, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=cols)
                w.writeheader()
                w.writerows(rows)
        else:
            actual.write_text(json.dumps(rows))
        cmd = [sys.executable, str(COMPARE), "--manifest", str(self.manifest), "--dataset", dataset,
               "--actual", str(actual), "--key", key]
        for m in maps:
            cmd += ["--map", m]
        if tolerance is not None:
            cmd += ["--tolerance", str(tolerance)]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(self.tmp))
        return r, r.stdout + r.stderr

    # costVsRevenue in 02-stacked-grouped-bars.jsx
    COST = [{"REGION": "West", "REVENUE": 731000000, "COST": 579000000},
            {"REGION": "South", "REVENUE": 609000000, "COST": 489000000},
            {"REGION": "East", "REVENUE": 481000000, "COST": 381000000},
            {"REGION": "Midwest", "REVENUE": 257000000, "COST": 211000000}]

    def cost(self, rows, **kw):
        return self.run_compare("02-stacked-grouped-bars.jsx", "costVsRevenue", rows, "region=REGION",
                                ["revenue=REVENUE", "cost=COST"], **kw)

    def rows(self, **overrides):
        out = [dict(r) for r in self.COST]
        for i, v in overrides.items():
            out[int(i)].update(v)
        return out

    def test_exact_csv_passes(self):
        r, out = self.cost(self.COST)
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("Result: pass", out)
        self.assertNotIn("DIFF", out)

    def test_exact_json_passes_in_both_shapes(self):
        r, out = self.cost(self.COST, suffix="json")
        self.assertEqual(r.returncode, 0, out)
        r, out = self.cost(None, suffix="json", raw=json.dumps({"rows": self.COST}))
        self.assertEqual(r.returncode, 0, out)

    def test_key_match_ignores_case_and_whitespace_and_row_order(self):
        rows = list(reversed(self.rows()))
        rows[0]["REGION"] = " midwest "
        r, out = self.cost(rows)
        self.assertEqual(r.returncode, 0, out)

    def test_float_text_equals_integer(self):
        rows = self.rows(**{"0": {"REVENUE": "731000000.0"}})
        r, out = self.cost(rows)
        self.assertEqual(r.returncode, 0, out)

    def test_rounded_within_tolerance_passes(self):
        rows = self.rows(**{"0": {"REVENUE": 730900000}, "1": {"REVENUE": 609050000}})
        r, out = self.cost(rows, tolerance=0.001)
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("Result: pass", out)

    def test_rounded_fails_with_default_exact_tolerance(self):
        rows = self.rows(**{"0": {"REVENUE": 730900000}})
        r, out = self.cost(rows)
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("1 difference(s)", out)

    def test_outside_tolerance_fails_and_names_the_row(self):
        rows = self.rows(**{"1": {"REVENUE": 640000000}})  # about 5% off
        r, out = self.cost(rows, tolerance=0.01)
        self.assertEqual(r.returncode, 1, out)
        diff = [l for l in out.splitlines() if l.rstrip().endswith("DIFF")]
        self.assertEqual(len(diff), 1, out)
        self.assertIn("South", diff[0])
        self.assertIn("1 difference(s)", out)

    def test_each_seeded_mismatch_is_counted(self):
        rows = self.rows(**{"0": {"REVENUE": 1}, "2": {"COST": 2}, "3": {"REVENUE": 3, "COST": 4}})
        r, out = self.cost(rows)
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("4 difference(s)", out)

    def test_missing_row_reported(self):
        rows = [r for r in self.COST if r["REGION"] != "South"]
        r, out = self.cost(rows)
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"South\s+missing in Sigma")
        self.assertIn("1 difference(s)", out)

    def test_empty_actual_reports_every_row_missing(self):
        r, out = self.cost(None, suffix="json", raw="[]")
        self.assertEqual(r.returncode, 1, out)
        self.assertEqual(out.count("missing in Sigma"), 4)

    def test_extra_row_reported(self):
        rows = self.rows() + [{"REGION": "Northwest", "REVENUE": 5, "COST": 4}]
        r, out = self.cost(rows)
        self.assertIn("Rows only in Sigma: northwest", out)

    def test_bug_extra_row_still_passes(self):
        """compare-values.py:main counts only source rows missing or different, so an extra Sigma row is printed but the run still exits 0 with 'Result: pass'."""
        rows = self.rows() + [{"REGION": "Northwest", "REVENUE": 5, "COST": 4}]
        r, out = self.cost(rows)
        self.assertNotEqual(r.returncode, 0, out)
        self.assertNotIn("Result: pass", out)

    def test_bug_duplicate_key_in_actual_is_hidden(self):
        """compare-values.py:main builds amap by key so a duplicate Sigma row with the same key overwrites the first and is never reported (exit 0)."""
        rows = self.rows() + [dict(self.COST[0])]  # West twice: the rebuilt chart has a duplicated bar
        r, out = self.cost(rows)
        self.assertNotEqual(r.returncode, 0, out)

    def test_missing_actual_column_fails(self):
        r, out = self.run_compare("02-stacked-grouped-bars.jsx", "costVsRevenue", self.COST, "region=REGION",
                                  ["revenue=NO_SUCH_COLUMN"])
        self.assertEqual(r.returncode, 1, out)
        self.assertEqual(out.count("DIFF"), 4)

    def test_unknown_dataset_lists_available(self):
        r, out = self.run_compare("02-stacked-grouped-bars.jsx", "nope", self.COST, "region=REGION", ["revenue=REVENUE"])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("familyByRegion", out)
        self.assertIn("costVsRevenue", out)

    def test_currency_strings_in_source_and_actual(self):
        rows = [{"REGION": "West", "REVENUE": "731529620.61", "MARGIN": "x"},
                {"REGION": "South", "REVENUE": "$609,874,886.44", "MARGIN": "x"},
                {"REGION": "Southwest", "REVENUE": 558105321.95, "MARGIN": "x"},
                {"REGION": "East", "REVENUE": "481,799,526.75", "MARGIN": "x"},
                {"REGION": "Midwest", "REVENUE": "$257,090,694.23", "MARGIN": "x"}]
        r, out = self.run_compare("13-formatted-strings.jsx", "regionMargins", rows, "region=REGION",
                                  ["revenue=REVENUE"])
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("Result: pass", out)

    def test_currency_mismatch_fails(self):
        rows = [{"REGION": "West", "REVENUE": "$731,529,620.62"}, {"REGION": "South", "REVENUE": 609874886.44},
                {"REGION": "Southwest", "REVENUE": 558105321.95}, {"REGION": "East", "REVENUE": 481799526.75},
                {"REGION": "Midwest", "REVENUE": 257090694.23}]
        r, out = self.run_compare("13-formatted-strings.jsx", "regionMargins", rows, "region=REGION",
                                  ["revenue=REVENUE"])
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("1 difference(s)", out)

    def test_bug_percent_strings_never_match(self):
        """compare-values.py:num strips ',' and '$' but not '%', so a source value like \"20.8%\" parses to None and is a DIFF even against an identical actual."""
        rows = [{"REGION": "West", "MARGIN": "20.8%"}, {"REGION": "South", "MARGIN": "19.7%"},
                {"REGION": "Southwest", "MARGIN": "17.4%"}, {"REGION": "East", "MARGIN": "20.9%"},
                {"REGION": "Midwest", "MARGIN": "17.8%"}]
        r, out = self.run_compare("13-formatted-strings.jsx", "regionMargins", rows, "region=REGION",
                                  ["margin=MARGIN"])
        self.assertEqual(r.returncode, 0, out)

    def test_percent_value_mismatch_fails(self):
        rows = [{"REGION": "West", "MARGIN": 20.8}, {"REGION": "South", "MARGIN": 25}]
        r, out = self.run_compare("13-formatted-strings.jsx", "regionMargins", rows, "region=REGION",
                                  ["margin=MARGIN"])
        self.assertEqual(r.returncode, 1, out)

    STORES = [{"STORE": "Harbor", "PROFIT": 1200000, "RETURNS": 310},
              {"STORE": "Lakeside", "PROFIT": "", "RETURNS": 275},
              {"STORE": "Summit", "PROFIT": -45000.5, "RETURNS": ""},
              {"STORE": "Prairie", "PROFIT": 880000, "RETURNS": 190}]

    def stores(self, rows, maps=("profit=PROFIT", "returns=RETURNS")):
        return self.run_compare("14-nulls-and-nesting.jsx", "storeScores", rows, "store=STORE", list(maps))

    def test_bug_null_matches_empty_cell(self):
        """compare-values.py:main treats a source null (num -> None) as a DIFF even when the Sigma cell is also empty, so a faithful rebuild with nulls never passes."""
        r, out = self.stores(self.STORES)
        self.assertEqual(r.returncode, 0, out)

    def test_null_vs_number_fails(self):
        rows = [dict(r) for r in self.STORES]
        rows[1]["PROFIT"] = 5  # source is null
        r, out = self.stores(rows, maps=("profit=PROFIT",))
        self.assertEqual(r.returncode, 1, out)

    def test_number_vs_empty_fails(self):
        rows = [dict(r) for r in self.STORES]
        rows[0]["PROFIT"] = ""  # source is 1.2e6
        r, out = self.stores(rows, maps=("profit=PROFIT",))
        self.assertEqual(r.returncode, 1, out)

    def test_nonnull_columns_match_with_negatives_and_scientific(self):
        rows = [r for r in self.STORES if r["STORE"] in ("Harbor", "Prairie")]
        # only compare the rows both sides have; the other two are reported missing
        r, out = self.stores(rows, maps=("profit=PROFIT",))
        self.assertEqual(out.count("missing in Sigma"), 2, out)
        self.assertIn("2 difference(s)", out)
        self.assertEqual(out.count(" match"), 2, out)

    def test_manifest_records_the_check(self):
        self.cost(self.COST)
        checks = json.loads(self.manifest.read_text())["validation"]["value_checks"]
        self.assertEqual(checks[-1]["dataset"], "costVsRevenue")
        self.assertEqual(checks[-1]["result"], "pass")
        self.cost(self.rows(**{"0": {"REVENUE": 1}}))
        self.assertEqual(json.loads(self.manifest.read_text())["validation"]["value_checks"][-1]["result"],
                         "1 difference(s)")

    def test_dataset_found_by_extra_row_name_in_object_keyed_source(self):
        rows = [{"QUARTER": "Q1", "REVENUE": 171000000}, {"QUARTER": "Q2", "REVENUE": 182500000},
                {"QUARTER": "Q3", "REVENUE": 190200000}]
        r, out = self.run_compare("14-nulls-and-nesting.jsx", "West", rows, "quarter=QUARTER", ["revenue=REVENUE"])
        self.assertEqual(r.returncode, 0, out)


if __name__ == "__main__":
    unittest.main()
