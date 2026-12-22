"""build-dashboard-spec.py on the dashboard corpus with the committed mappings.

Run: python3 -m unittest tests.test_dashboard_spec   (from the skill folder)
"""
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402
import dashboards  # noqa: E402

CORPUS = SKILL / "fixtures" / "artifacts-corpus"
MAPPINGS = SKILL / "fixtures" / "dashboard-mappings"
SCRIPT = SKILL / "scripts" / "build-dashboard-spec.py"
TABLE_PATH = ["RETAIL", "PLUGS_ELECTRONICS", "PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA"]
REAL_COLUMNS = {"ORDER_NUMBER", "DATE", "QUANTITY", "COST", "PRICE", "PRODUCT_TYPE", "PRODUCT_FAMILY", "BRAND",
                "STORE_NAME", "STORE_REGION"}

# artifact -> element kinds on the dashboard page, in layout order
KINDS = {
    "01-monthly-line": ["line-chart"],
    "02-stacked-grouped-bars": ["bar-chart", "bar-chart"],
    "03-pie-donut": ["pie-chart", "donut-chart"],
    "04-kpi-tiles": ["kpi-chart"] * 4,
    "05-orders-table": ["table"],
    "06-price-scatter": ["scatter-chart"],
    "07-filter-control": ["control", "bar-chart"],
    "08-joined-datasets": ["bar-chart"],
    "09-computed-topn": ["bar-chart", "table"],
    "10-top-brands-d3": ["bar-chart"],
    "11-chartjs-orders": ["bar-chart", "donut-chart"],
    "12-date-strings": ["area-chart", "line-chart", "line-chart"],
    "13-formatted-strings": ["combo-chart"],
    "14-nulls-and-nesting": ["bar-chart", "line-chart", "line-chart", "table"],
    "15-plotly-funnel": ["bar-chart"],
}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        arts = cls.tmp / "artifacts"
        arts.mkdir()
        for p in CORPUS.iterdir():
            if p.suffix in (".jsx", ".html"):
                shutil.copy(p, arts / p.name)
        subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / "read-exports.py"), str(arts),
                        "--out", str(cls.tmp / "m"), "--platform", "claude"], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def manifest_path(self, name):
        (p,) = (self.tmp / "m").glob(f"*-{name}-*.aam.json")
        return p

    def mapping(self, name):
        return json.loads((MAPPINGS / f"{name}.mapping.json").read_text())

    def build(self, name, mapping=None, manifest=None):
        mp = self.manifest_path(name)
        m = manifest or aam.load_manifest(mp)
        return dashboards.build(m, mapping or self.mapping(name), dashboards.source_text(m, mp))

    def cli(self, mapping, name="01-monthly-line", out="o.json"):
        path = self.tmp / "bad.mapping.json"
        path.write_text(mapping if isinstance(mapping, str) else json.dumps(mapping))
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--manifest", str(self.manifest_path(name)),
                               "--mapping", str(path), "--folder-id", "F", "--out", str(self.tmp / out)],
                              capture_output=True, text=True)


def page(contents):
    """Elements of the dashboard (first) page in layout order."""
    root = ET.fromstring("<r>" + contents["layout"].split("\n", 1)[1] + "</r>")
    ids = [e.get("elementId") for e in root.find("Page").findall("Element")]
    by_id = {e["id"]: e for e in contents["elements"]}
    return [by_id[i] for i in ids]


def formulas(el):
    return {c["name"]: c["formula"] for c in el["columns"]}


def strip_base(formula):
    return re.sub(r"\[[^\[\]/]+/", "[", formula)


def source_of(contents, el):
    return next(e for e in contents["elements"] if e["id"] == el["source"]["elementId"])


class Corpus(Base):
    def test_every_artifact_has_a_mapping_and_an_expectation(self):
        arts = sorted(p.stem for p in CORPUS.iterdir() if p.suffix in (".jsx", ".html"))
        self.assertEqual(arts, sorted(KINDS))
        self.assertEqual(arts, sorted(p.name[:-len(".mapping.json")] for p in MAPPINGS.glob("*.mapping.json")))

    def test_mappings_use_real_columns_and_a_placeholder_connection(self):
        for p in MAPPINGS.glob("*.mapping.json"):
            for name, d in json.loads(p.read_text())["datasets"].items():
                self.assertEqual(d["table"], "<CONNECTION_ID>:" + ".".join(TABLE_PATH), f"{p.name} {name}")
                self.assertLessEqual(set(d.get("source_columns", [])), REAL_COLUMNS, p.name)

    def test_kinds_and_nothing_skipped(self):
        for name, kinds in KINDS.items():
            contents, b = self.build(name)
            self.assertEqual([e["kind"] for e in page(contents)], kinds, name)
            self.assertEqual(b.skipped, [], name)

    def test_structure_is_consistent(self):
        for name in KINDS:
            contents, _ = self.build(name)
            els = contents["elements"]
            ids = [e["id"] for e in els]
            self.assertEqual(len(ids), len(set(ids)), name)
            cols = [c["id"] for e in els for c in e.get("columns", [])]
            self.assertEqual(len(cols), len(set(cols)), name)
            root = ET.fromstring("<r>" + contents["layout"].split("\n", 1)[1] + "</r>")
            placed = [e.get("elementId") for e in root.iter("Element")]
            self.assertEqual(sorted(placed), sorted(ids), name)
            self.assertEqual([p.get("id") for p in root], [p["id"] for p in contents["pages"]], name)
            by_id = {e["id"]: e for e in els}
            names = {e.get("name") for e in els}
            for e in els:
                own = {c["id"] for c in e.get("columns", [])}
                src = e.get("source", {})
                if src.get("kind") == "table":
                    self.assertIn(src["elementId"], by_id, name)
                elif src.get("kind") == "warehouse-table":
                    self.assertEqual(src["path"], TABLE_PATH)
                for c in e.get("columns", []):
                    for ref in dashboards.refs(c["formula"]):
                        target, col = ref.split("/", 1)
                        if src.get("kind") == "warehouse-table":
                            self.assertEqual(target, TABLE_PATH[-1], name)
                            self.assertIn(col, REAL_COLUMNS, name)
                        else:
                            self.assertIn(target, names, name)
                            parent = by_id[src["elementId"]]
                            self.assertEqual(target, parent["name"], name)
                            self.assertIn(col, {x["name"] for x in parent["columns"]}, f"{name}: {ref}")
                for key in ("xAxis", "color", "value"):
                    spot = e.get(key)
                    ref = (spot.get("columnId") or spot.get("column")) if isinstance(spot, dict) else None
                    if ref:
                        self.assertIn(ref, own, f"{name} {e['id']} {key}")
                for y in e.get("yAxis", {}).get("columnIds", []):
                    self.assertIn(y["columnId"] if isinstance(y, dict) else y, own, name)
                for f in e.get("filters", []):
                    if e["kind"] != "control":
                        self.assertIn(f["columnId"], own, name)

    def test_deterministic_and_independent_of_key_order(self):
        for name in KINDS:
            first = json.dumps(self.build(name)[0])
            self.assertEqual(first, json.dumps(self.build(name)[0]), name)
            flipped = self.mapping(name)
            flipped["datasets"] = dict(reversed(list(flipped["datasets"].items())))
            self.assertEqual(first, json.dumps(self.build(name, flipped)[0]), name)

    def test_line_chart_date_filter_and_month_format(self):
        contents, _ = self.build("01-monthly-line")
        (line,) = page(contents)
        f = {k: strip_base(v) for k, v in formulas(line).items()}
        self.assertEqual(f["month"], 'DateFormat([DATE], "%Y-%m")')
        self.assertEqual(f["revenue"], "Sum([PRICE] * [QUANTITY])")
        self.assertEqual(f["profit"], "Sum(([PRICE] - [COST]) * [QUANTITY])")
        base = source_of(contents, line)
        (flt,) = base["filters"]
        self.assertEqual(flt["values"], ["true"])
        keep = next(c for c in base["columns"] if c["id"] == flt["columnId"])
        self.assertIn('>= Date("2026-01-01")', keep["formula"])
        self.assertIn('< Date("2026-07-01")', keep["formula"])

    def test_stacked_versus_grouped(self):
        stacked, grouped = page(self.build("02-stacked-grouped-bars")[0])
        self.assertNotIn("stacking", stacked)   # Sigma's default is stacked
        self.assertEqual(grouped["stacking"], "none")
        self.assertIn('SumIf(', formulas(stacked)["video"])
        self.assertIn('"TV & Home Theater"', formulas(stacked)["video"])
        for name in ("08-joined-datasets",):
            self.assertEqual(page(self.build(name)[0])[0]["stacking"], "none", name)

    def test_pie_donut_and_top_n(self):
        pie, donut = page(self.build("03-pie-donut")[0])
        (top,) = pie["filters"]
        self.assertEqual((top["kind"], top["rowCount"], top["rankingFunction"]), ("top-n", 4, "rank"))
        self.assertEqual(top["columnId"], pie["value"]["columnId"])
        self.assertNotIn("filters", donut)
        self.assertIn("CountDistinct(", formulas(donut)["orders"])

    def test_donut_comes_from_inner_radius_in_the_source(self):
        m = aam.load_manifest(self.manifest_path("03-pie-donut"))
        contents, _ = dashboards.build(m, self.mapping("03-pie-donut"), None)
        self.assertEqual([e["kind"] for e in page(contents)], ["pie-chart", "pie-chart"])

    def test_kpis(self):
        tiles = page(self.build("04-kpi-tiles")[0])
        self.assertEqual([t["name"] for t in tiles], ["Revenue", "Profit", "Orders", "Avg order value"])
        for t in tiles:
            self.assertEqual(t["value"]["columnId"], t["columns"][0]["id"])
        self.assertEqual(strip_base(tiles[3]["columns"][0]["formula"]),
                         "Sum([PRICE] * [QUANTITY]) / CountDistinct([ORDER_NUMBER])")

    def test_table_grouping_and_tie_break(self):
        (t,) = page(self.build("05-orders-table")[0])
        by_name = {c["name"]: c["id"] for c in t["columns"]}
        (g,) = t["groupings"]
        self.assertEqual(g["groupBy"], [by_name["order"], by_name["brand"]])
        self.assertEqual(g["calculations"], [by_name["qty"], by_name["revenue"], by_name["rank key"]])
        self.assertEqual((t["filters"][0]["columnId"], t["filters"][0]["rowCount"]), (by_name["rank key"], 5))
        self.assertEqual(strip_base(formulas(t)["rank key"]),
                         "(Sum([PRICE] * [QUANTITY])) * 1000000000 - Max([ORDER_NUMBER])")

    def test_scatter_is_pre_aggregated(self):
        contents, _ = self.build("06-price-scatter")
        (scatter,) = page(contents)
        src = source_of(contents, scatter)
        self.assertEqual(src["kind"], "table")
        ids = {c["name"]: c["id"] for c in src["columns"]}
        self.assertEqual(src["groupings"][0]["groupBy"], [ids["brand"]])
        self.assertEqual(src["groupings"][0]["calculations"], [ids["price"], ids["margin"]])
        f = formulas(scatter)
        self.assertRegex(f["margin"], r"^Max\(\[.*/margin\]\)$")
        self.assertNotIn("Avg(", f["price"])
        base = source_of(contents, src)
        self.assertEqual(base["filters"][0]["values"], ["Samsung", "Apple", "LG", "Sony", "Percussion"])

    def test_control_filters_the_table_the_chart_reads(self):
        contents, _ = self.build("07-filter-control")
        control, chart = page(contents)
        base = source_of(contents, chart)
        (target,) = control["filters"]
        self.assertEqual(target["source"]["elementId"], base["id"])
        column = next(c for c in base["columns"] if c["id"] == target["columnId"])
        self.assertTrue(column["formula"].endswith("/STORE_REGION]"))
        self.assertEqual((control["value"], control["source"]["values"]), ("West", ["West", "East"]))

    def test_derived_datasets(self):
        (bar,) = page(self.build("08-joined-datasets")[0])
        self.assertEqual(list(formulas(bar)), ["brand", "revenue", "units"])
        topn, table = page(self.build("09-computed-topn")[0])
        self.assertEqual(topn["orientation"], "horizontal")
        self.assertEqual(topn["filters"][0]["rowCount"], 5)
        self.assertNotIn("filters", table)
        self.assertEqual(topn["source"], table["source"])

    def test_derived_dataset_without_mapping_is_skipped_with_reason(self):
        mapping = self.mapping("09-computed-topn")
        del mapping["derived"]
        contents, b = self.build("09-computed-topn", mapping)
        self.assertEqual([e["kind"] for e in page(contents)], ["table"])
        self.assertIn("'topFive' is not a mapped dataset", " ".join(b.skipped))

    def test_chartjs_charts_need_declarations(self):
        mapping = self.mapping("11-chartjs-orders")
        mapping["charts"] = mapping["charts"][:1]
        contents, b = self.build("11-chartjs-orders", mapping)
        self.assertEqual([e["kind"] for e in page(contents)], ["bar-chart"])
        self.assertEqual(len(b.skipped), 1)
        self.assertIn('"manifest_chart": 1', b.skipped[0])

    def test_dates_and_combo_and_radar(self):
        dates = page(self.build("12-date-strings")[0])
        self.assertEqual([strip_base(e["columns"][0]["formula"]) for e in dates],
                         ['DateFormat([DATE], "%Y-%m-%d")', 'DateFormat([DATE], "%m/%d/%Y")',
                          'DateFormat([DATE], "%Y-%m-%dT00:00:00Z")'])
        (combo,) = page(self.build("13-formatted-strings")[0])
        revenue, margin = combo["yAxis"]["columnIds"]
        self.assertIsInstance(revenue, str)
        self.assertEqual(margin["type"], "line")
        _, b = self.build("14-nulls-and-nesting")
        self.assertIn("no radar chart", " ".join(b.notes))

    def test_unrebuilt_fields_are_reported(self):
        _, b = self.build("04-kpi-tiles")
        self.assertRegex(" ".join(b.notes), r"'kpis': field\(s\) .*delta")


class Readable(Base):
    """Found by looking at the live pages: right numbers, unreadable charts."""

    def els(self, name, **kw):
        return self.build(name, **kw)[0]["elements"]

    def test_every_measure_has_a_number_format(self):
        for name in ("04-kpi-tiles", "05-orders-table", "09-computed-topn", "13-formatted-strings"):
            raw = self.mapping(name)
            aggs = {f for d in raw["datasets"].values() for f, v in d["columns"].items() if isinstance(v, dict) and "agg" in v}
            seen = 0
            for e in self.els(name):
                for c in e.get("columns", []):
                    if c["name"] in aggs and not e["id"].count("-data-"):
                        self.assertEqual(c.get("format", {}).get("kind"), "number", (name, c["name"]))
                        seen += 1
            self.assertGreater(seen, 0, name)

    def test_number_format_is_used_and_checked(self):
        raw = self.mapping("09-computed-topn")
        cols = raw["datasets"]["brandEconomics"]["columns"]
        cols["margin"]["number_format"] = ".1%"
        fmt = [c["format"]["formatString"] for e in self.els("09-computed-topn", mapping=raw) for c in e.get("columns", [])
               if c["name"] == "margin"]
        self.assertEqual(set(fmt), {".1%"})
        for bad in ("", "dollars", 5, "$,.0f; x"):
            cols["margin"]["number_format"] = bad
            with self.assertRaises(SystemExit):
                self.build("09-computed-topn", mapping=raw)

    def test_rank_key_is_hidden(self):
        keys = [c for e in self.els("05-orders-table") for c in e.get("columns", []) if c["name"] == "rank key"]
        self.assertEqual([k.get("hidden") for k in keys], [True])

    def test_second_axis(self):
        combo = [e for e in self.els("13-formatted-strings") if e["kind"] == "combo-chart"][0]
        name = {c["id"]: c["name"] for c in combo["columns"]}
        ids = lambda ax: [name[a["columnId"] if isinstance(a, dict) else a] for a in combo[ax]["columnIds"]]  # noqa: E731
        # live API: yAxis keeps every series, yAxis2 takes plain column ids (an object is rejected)
        self.assertEqual((ids("yAxis"), ids("yAxis2")), (["revenue", "margin"], ["margin"]))
        self.assertIsInstance(combo["yAxis2"]["columnIds"][0], str)

    def test_bad_second_axis(self):
        for y2 in (["nope"], ["revenue", "margin"], "margin"):
            raw = self.mapping("13-formatted-strings")
            raw["charts"][0]["y2"] = y2
            with self.assertRaises(SystemExit):
                self.build("13-formatted-strings", mapping=raw)


class LiveText(Base):
    def mapped(self, **over):
        raw = self.mapping("04-kpi-tiles")
        (name, ds), = raw["datasets"].items()
        ds["columns"]["big"] = {"agg": 'If(Sum([PRICE]) > 5, "Up", "Flat")', "text": True}
        self.ds, raw["kpis"][0]["note"] = name, "was {{%s.%s}}" % (name, raw["kpis"][0]["value"])
        raw["texts"] = [{"title": "What to say", "items": [
            {"head": "Demand is {{%s.big}}" % name, "body": "{{%s.%s}} in total" % (name, raw["kpis"][0]["value"])}]}]
        raw.update(over)
        return raw

    def texts(self, raw):
        contents, _ = self.build("04-kpi-tiles", mapping=raw)
        return contents, [e for e in contents["elements"] if e["kind"] == "text"]

    def test_numbers_and_claims_are_formulas(self):
        raw = self.mapped()
        contents, texts = self.texts(raw)
        base = [e for e in contents["elements"] if "-data-" in e["id"]][0]["name"]
        body = " ".join(t["body"] for t in texts)
        self.assertIn('{{If(Sum([%s/PRICE]) > 5, "Up", "Flat")}}' % base, body)
        fmt = raw["datasets"][self.ds]["columns"][raw["kpis"][0]["value"]].get("number_format", ",.2~f")
        self.assertRegex(body, r"\{\{[^{}]*\[" + re.escape(base) + r"/[^{}]* \| " + re.escape(fmt) + r"\}\}")
        self.assertNotIn(self.ds + ".", body)

    def test_text_and_notes_are_on_the_page(self):
        contents, texts = self.texts(self.mapped())
        self.assertEqual(len(texts), 3)  # heading, one point, one KPI note
        on_page = [e["id"] for e in page(contents)]
        for t in texts:
            self.assertIn(t["id"], on_page)
        self.assertLess(on_page.index(texts[0]["id"]), on_page.index([e for e in page(contents) if e["kind"] == "kpi-chart"][0]["id"]))

    def test_bad_text(self):
        for bad in ("{{nope.x}}", "{{%s.nope}}", "{{Sum([PRICE])}}", "{{ }}", "open {{ only"):
            raw = self.mapped()
            raw["texts"][0]["items"][0]["body"] = bad.replace("%s", self.ds)
            with self.subTest(bad), self.assertRaises(SystemExit):
                self.build("04-kpi-tiles", mapping=raw)

    def test_row_level_field_in_text_is_an_error(self):
        raw = self.mapped()
        raw["datasets"][self.ds]["columns"]["dim"] = {"formula": "Upper(\"a\")"}
        raw["texts"][0]["items"][0]["body"] = "{{%s.dim}}" % self.ds
        with self.assertRaises(SystemExit):
            self.build("04-kpi-tiles", mapping=raw)

    def test_labels_name_the_columns(self):
        raw = self.mapping("09-computed-topn")
        raw["datasets"]["brandEconomics"]["columns"]["revenue"]["label"] = "Revenue ($)"
        contents, _ = self.build("09-computed-topn", mapping=raw)
        (t,) = [e for e in page(contents) if e["kind"] == "table"]
        self.assertIn("Revenue ($)", formulas(t))
        raw = self.mapping("06-price-scatter")
        for f in list(raw["datasets"].values())[0]["columns"].values():
            if isinstance(f, dict):
                f["label"] = "L" + str(id(f))[-4:]
        contents, _ = self.build("06-price-scatter", mapping=raw)
        by = {e["name"]: e for e in contents["elements"] if e.get("name")}
        (sc,) = [e for e in contents["elements"] if e["kind"] == "scatter-chart"]
        for f in formulas(sc).values():  # every reference resolves to a column of the points table
            el, col = re.search(r"\[([^\[\]/]+)/([^\[\]]+)\]", f).groups()
            self.assertIn(col, formulas(by[el]))


class SqlSource(Base):
    SQL = "select a.REGION, b.KIND, a.N from DB.S.A a join DB.S.B b using (ID)"

    def with_sql(self, **kw):
        raw = self.mapping("07-filter-control")
        (name, main), = raw["datasets"].items()
        raw["datasets"]["joined_ds"] = {"connection": "<CONNECTION_ID>", "sql": self.SQL, "source_columns": ["N"],
                                        "columns": {"region": "REGION", "kind": "KIND", "n": {"agg": "Sum([N])"}}, **kw}
        raw.setdefault("charts", []).append({"dataset": "joined_ds", "type": "bar", "x": "kind", "y": ["n"]})
        return raw

    def test_dataset_from_a_query(self):
        contents, _ = self.build("07-filter-control", mapping=self.with_sql())
        base = [e for e in contents["elements"] if e.get("source", {}).get("kind") == "sql"]
        self.assertEqual(len(base), 1)
        self.assertEqual(base[0]["source"], {"kind": "sql", "connectionId": "<CONNECTION_ID>", "statement": self.SQL})
        self.assertEqual(formulas(base[0])["N"], "[Custom SQL/N]")

    def test_control_can_filter_several_datasets(self):
        raw = self.with_sql()
        raw["controls"][0]["also"] = ["joined_ds"]
        contents, _ = self.build("07-filter-control", mapping=raw)
        (ctl,) = [e for e in contents["elements"] if e["kind"] == "control"]
        by_id = {e["id"]: e for e in contents["elements"]}
        self.assertEqual(sorted(by_id[f["source"]["elementId"]]["source"]["kind"] for f in ctl["filters"]),
                         ["sql", "warehouse-table"])
        for f in ctl["filters"]:
            self.assertIn(f["columnId"], [c["id"] for c in by_id[f["source"]["elementId"]]["columns"]])

    def test_bad_sql_sources(self):
        for kw in ({"table": "c:D.S.T"}, {"sql": ""}, {"connection": None}, {"sql": "drop table x"},
                   {"sql": "select 1; delete from t"}):
            with self.subTest(kw), self.assertRaises(SystemExit):
                self.build("07-filter-control", mapping=self.with_sql(**kw))
        raw = self.with_sql()
        raw["controls"][0]["also"] = ["nope"]
        with self.assertRaises(SystemExit):
            self.build("07-filter-control", mapping=raw)


class SecondAxisFromSource(unittest.TestCase):
    def test_yaxisid_in_recharts_source(self):
        src = """<ComposedChart data={d}><XAxis dataKey="r"/><YAxis yAxisId="l"/><YAxis yAxisId="r" orientation="right"/>
          <Bar yAxisId="l" dataKey="rev"/><Line yAxisId="r" dataKey="m"/></ComposedChart>"""
        self.assertEqual(dashboards.chart_hints(src, [{"library": "recharts", "type": "composed"}])[0]["y2"], ["m"])
        shared = src.replace('yAxisId="r"', 'yAxisId="l"')
        self.assertEqual(dashboards.chart_hints(shared, [{"library": "recharts", "type": "composed"}])[0]["y2"], [])


class NeverInvents(Base):
    def test_unmapped_field_is_skipped_not_guessed(self):
        mapping = self.mapping("02-stacked-grouped-bars")
        del mapping["datasets"]["costVsRevenue"]["columns"]["cost"]
        contents, b = self.build("02-stacked-grouped-bars", mapping)
        self.assertEqual(len(page(contents)), 1)
        self.assertIn("cost not mapped", b.skipped[0])
        self.assertNotIn('"cost"', json.dumps(contents))

    def test_unmapped_dataset_is_skipped_and_reported(self):
        mapping = self.mapping("02-stacked-grouped-bars")
        del mapping["datasets"]["costVsRevenue"]
        _, b = self.build("02-stacked-grouped-bars", mapping)
        self.assertIn("costVsRevenue", b.skipped[0])
        self.assertIn("'costVsRevenue': no element reads it", " ".join(b.notes))

    def test_measure_without_aggregate_is_not_charted(self):
        mapping = self.mapping("02-stacked-grouped-bars")
        mapping["datasets"]["costVsRevenue"]["source_columns"].append("PRICE")
        mapping["datasets"]["costVsRevenue"]["columns"]["cost"] = "PRICE"
        contents, b = self.build("02-stacked-grouped-bars", mapping)
        self.assertEqual(len(page(contents)), 1)
        self.assertIn('every y an "agg"', b.skipped[0])


class BadInput(Base):
    def assert_rejected(self, mutate, message, name="01-monthly-line"):
        mapping = copy.deepcopy(self.mapping(name))
        mutate(mapping)
        r = self.cli(mapping, name, out="never.json")
        self.assertNotEqual(r.returncode, 0, message)
        self.assertIn(message, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((self.tmp / "never.json").exists())

    def test_bad_mappings(self):
        ds = lambda m: m["datasets"]["monthlyRevenue"]  # noqa: E731
        cases = [
            (lambda m: ds(m).__setitem__("table", "no-colon"), "must look like"),
            (lambda m: ds(m).__setitem__("table", "c:DB.SCHEMA.<TABLE>"), "placeholder"),
            (lambda m: ds(m).__setitem__("colums", {}), "unknown key"),
            (lambda m: ds(m)["columns"].__setitem__("revenue", {"agg": "Sum([PRICEY])"}), "[PRICEY] is not in"),
            (lambda m: ds(m)["columns"].__setitem__("revenue", {"agg": "[PRICE]"}), "no aggregate"),
            (lambda m: ds(m)["columns"].__setitem__("month", {"date": "DATE", "bucket": "week"}), "bucket"),
            (lambda m: ds(m)["columns"].__setitem__("month", "Sum([PRICE])"), "warehouse column name"),
            (lambda m: ds(m).__setitem__("filters", [{"column": "NOPE", "in": ["a"]}]), "'NOPE' is not in"),
            (lambda m: ds(m).__setitem__("top", {"by": "month", "count": 3}), '"agg" formula'),
            (lambda m: ds(m).__setitem__("sort", {"by": "nope"}), "'nope'"),
            (lambda m: m.__setitem__("derived", {"d": {"from": "nope"}}), "not a mapped dataset"),
            (lambda m: m.__setitem__("charts", [{"dataset": "monthlyRevenue", "type": "bar", "x": "month",
                                                  "y": ["typo"]}]), "'typo' is not a column"),
            (lambda m: m.__setitem__("charts", [{"dataset": "monthlyRevenue", "type": "bar", "x": "month",
                                                  "y": ["revenue"], "manifest_chart": 7}]), "not an index"),
            (lambda m: m.__setitem__("controls", [{"dataset": "monthlyRevenue", "field": "revenue",
                                                    "values": ["a"]}]), "row-level"),
        ]
        for mutate, message in cases:
            with self.subTest(message):
                self.assert_rejected(mutate, message)

    def test_not_json_and_empty(self):
        r = self.cli("{not json")
        self.assertIn("not valid JSON", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        r = self.cli({"datasets": {}})
        self.assertIn("Nothing to build", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_non_dashboard_manifest(self):
        m = aam.load_manifest(self.manifest_path("01-monthly-line"))
        m["targets"]["sigma"]["kind"] = "sigma-agent"
        with self.assertRaises(SystemExit) as e:
            self.build("01-monthly-line", manifest=m)
        self.assertIn("not sigma-workbook", str(e.exception))

    def test_cli_writes_the_envelope_and_summary(self):
        r = self.cli(self.mapping("01-monthly-line"), out="ok.json")
        self.assertEqual(r.returncode, 0, r.stderr)
        spec = json.loads((self.tmp / "ok.json").read_text())
        self.assertEqual(sorted(spec), ["contents", "description", "folderId", "name"])
        self.assertEqual((spec["folderId"], spec["name"]), ("F", "01-monthly-line"))
        self.assertIn("Built (1):", r.stdout)
        self.assertIn("Skipped (0):", r.stdout)
        self.assertIn("placeholder", r.stderr)


if __name__ == "__main__":
    unittest.main()
