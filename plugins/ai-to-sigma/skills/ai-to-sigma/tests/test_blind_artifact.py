"""A dashboard artifact written by an agent that knew nothing about this plugin (fixtures/blind-artifacts/).

It is the reality check on the corpus: data as CSV text, series built in code, a button-group filter."""
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402

SRC = SKILL / "fixtures" / "blind-artifacts" / "SupportOpsDashboard.jsx"


class SupportOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = aam.analyze_artifact(SRC)
        (cls.m,) = aam.read_paths([str(SRC)])
        cls.gaps = " ".join(cls.m["targets"]["sigma"]["gaps"])

    def test_csv_text_datasets(self):
        got = {d["name"]: (d["rows"], d["columns"]) for d in self.a["hardcoded_datasets"]}
        self.assertEqual(got, {
            "MONTHLY": (36, ["month", "team", "calls", "escalated", "avg_wait_min", "avg_handle_min"]),
            "HOURLY": (24, ["hour", "calls", "avg_wait_min"]),
            "REASONS": (9, ["reason", "level", "escalations"]),
            "MERCHANTS": (12, ["merchant", "calls", "fraud_flagged"])})

    def test_csv_rows_are_typed(self):
        ds = aam.extract_datasets(SRC.read_text())
        self.assertEqual(ds["MONTHLY"][0], {"month": "2024-05", "team": "Account Support", "calls": 8078, "escalated": 358,
                                            "avg_wait_min": 6.76, "avg_handle_min": 8.56})
        self.assertEqual(sum(r["calls"] for r in ds["MONTHLY"]), 502384)

    def test_chart_with_series_built_in_code_says_so(self):
        by = {c["data"]: c for c in self.a["charts"] if c["type"] == "bar"}
        self.assertTrue(by["trend"]["dynamic_series"])
        self.assertNotIn("dynamic_series", by["HOURLY"])
        self.assertIn("series in code", self.gaps)

    def test_controls_and_tables_are_reported(self):
        self.assertEqual(self.a["controls"], ["team", "volMode", "merchSort"])
        self.assertEqual(self.a["html_tables"], 1)
        self.assertIn("team, volMode, merchSort", self.gaps)
        self.assertIn("table", self.gaps)


class Migration(unittest.TestCase):
    def test_mapping_builds_every_part(self):
        import json
        import dashboards
        (m,) = aam.read_paths([str(SRC)])
        mapping = json.loads(SRC.with_suffix(".mapping.json").read_text())
        contents, b = dashboards.build(m, mapping, SRC.read_text())
        kinds = [e["kind"] for e in contents["elements"] if "-data-" not in e["id"]]
        self.assertEqual({k: kinds.count(k) for k in set(kinds)},
                         {"control": 1, "kpi-chart": 4, "bar-chart": 4, "line-chart": 2, "table": 1, "text": 10})
        self.assertEqual(b.skipped, [])
        (ctl,) = [e for e in contents["elements"] if e["kind"] == "control"]
        self.assertEqual(len(ctl["filters"]), 3)
        text = " ".join(e["body"] for e in contents["elements"] if e["kind"] == "text")
        self.assertIn("Escalations are creeping up", text)   # one of the outcomes...
        self.assertIn("Escalations: no clear trend yet", text)  # ...chosen by the data, not frozen
        # a team comparison must not follow the team filter
        filtered = {f["source"]["elementId"] for f in ctl["filters"]}
        names = {e["name"]: e["id"] for e in contents["elements"] if "-data-" in e["id"]}
        self.assertNotIn(next(i for n, i in names.items() if "ALL_TEAMS" in n.upper().replace(" ", "_")), filtered)


class CsvText(unittest.TestCase):
    def names(self, src):
        return {k: v for k, v in aam.extract_datasets(src).items()}

    def test_header_row_and_quotes(self):
        src = 'const raw = `region,note,rev\nWest,"a, b",10\nEast,"c ""q""",-2.5\nNorth,,3`;'
        self.assertEqual(self.names(src), {"raw": [{"region": "West", "note": "a, b", "rev": 10},
                                                   {"region": "East", "note": 'c "q"', "rev": -2.5},
                                                   {"region": "North", "note": "", "rev": 3}]})

    def test_no_header_gets_numbered_columns(self):
        self.assertEqual(list(self.names("const d = `\nA,1\nB,2\nC,3\n`;")["d"][0]), ["col_1", "col_2"])

    def test_other_template_text_is_not_data(self):
        for src in ("const css = `a { color: red, blue }\nb { x: 1, 2 }\nc { y: 1, 2 }`;",
                    "const t = `Hello, world\nThis is, a letter\nBest, regards`;",
                    "const q = `a,${x}\nb,${y}\nc,${z}`;", "const s = `one,two`;",
                    "const u = `M0,0 L10,20\nM1,1 L11,21\nM2,2 L12,22`;"):
            with self.subTest(src):
                self.assertEqual(self.names(src), {})

    def test_strip_data_cuts_csv_text(self):
        out, n = aam.strip_hardcoded_data(SRC.read_text())
        self.assertEqual(n, 4)
        self.assertEqual({k: len(v) for k, v in aam.extract_datasets(out).items()},
                         {"MONTHLY": 3, "HOURLY": 3, "REASONS": 3, "MERCHANTS": 3})
        self.assertNotIn("2024-09", out)


class NoFalseDatasets(unittest.TestCase):
    def test_array_without_fields_is_not_a_dataset(self):
        self.assertEqual(aam.find_hardcoded_datasets("x([{a}, {b}, {c}])"), [])


if __name__ == "__main__":
    unittest.main()
