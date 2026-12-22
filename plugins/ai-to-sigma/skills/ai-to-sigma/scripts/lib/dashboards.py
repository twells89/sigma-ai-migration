"""Dashboard manifest + dataset mapping -> Sigma workbook code representation.

Used by scripts/build-dashboard-spec.py, whose docstring defines the mapping schema.
Every table and column name comes from the mapping: nothing here invents one.
Standard library only. Calls no network.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import quoteattr

import aam

CHART_KINDS = {"bar": "bar-chart", "line": "line-chart", "area": "area-chart", "pie": "pie-chart",
               "donut": "donut-chart", "doughnut": "donut-chart", "scatter": "scatter-chart",
               "composed": "combo-chart", "combo": "combo-chart", "radar": "bar-chart"}
AGG_RE = re.compile(r"\b(Sum|Count|CountDistinct|Avg|Min|Max|Median|StdDev|Variance|ArrayAgg|ListAgg|"
                    r"Percentile\w*)(If)?\s*\(", re.I)
STRING_RE = re.compile(r'("(?:\\.|[^"\\])*")')
REF_RE = re.compile(r"\[([^\[\]]*)\]")
STRING_SQL_RE = re.compile(r"'(?:''|[^'])*'")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
NUMBER_FORMAT_RE = re.compile(r"[(+ -]?\$?,?(?:\.\d+)?~?[defgs%]")  # d3 number formats
DEFAULT_NUMBER_FORMAT = ",.2~f"  # up to 2 decimals: a raw float is unreadable, but don't guess $ or %
BUCKETS = {"month": "%Y-%m", "day": "%Y-%m-%d", "quarter": None}

DATASET_KEYS = {"table", "sql", "connection", "source_columns", "columns", "filters", "top", "sort"}
DERIVED_KEYS = {"from", "source_columns", "columns", "filters", "top", "sort"}
CHART_KEYS = {"dataset", "type", "x", "y", "title", "manifest_chart", "stacking", "orientation", "y2"}
TOP_KEYS = {"title", "dataset", "value", "note"}
TEXT_KEYS = {"title", "items"}
TABLE_KEYS = {"title", "dataset", "fields"}
CONTROL_KEYS = {"also", "title", "dataset", "field", "values", "default"}
ROOT_KEYS = {"title", "datasets", "derived", "charts", "kpis", "tables", "controls", "texts"}


class MappingError(SystemExit):
    """A mapping the script can't use. A SystemExit, so the CLI prints the message alone."""


def fail(msg: str):
    raise MappingError(f"Mapping error: {msg}")


def slug(s: str, n: int = 28) -> str:
    return (re.sub(r"[^a-zA-Z0-9]+", "-", str(s)).strip("-").lower()[:n].strip("-")) or "x"


def words(s: str) -> str:
    """A name that is safe inside a [Element/Column] reference."""
    return re.sub(r"[^A-Za-z0-9]+", " ", str(s)).strip() or "x"


# --------------------------------------------------------------------------
# Mapping validation
# --------------------------------------------------------------------------

def _obj(v: Any, where: str, keys: set[str] | None = None) -> dict:
    if not isinstance(v, dict):
        fail(f"{where} must be an object")
    if keys is not None:
        extra = sorted(set(v) - keys)
        if extra:
            fail(f"{where} has unknown key(s) {', '.join(extra)} (allowed: {', '.join(sorted(keys))})")
    return v


def _list(v: Any, where: str) -> list:
    if not isinstance(v, list):
        fail(f"{where} must be a list")
    return v


def _text(v: Any, where: str) -> str:
    if not isinstance(v, str) or not v.strip():
        fail(f"{where} must be a non-empty string")
    return v


def parse_table(spec: Any, where: str) -> tuple[str, list[str]]:
    spec = _text(spec, f"{where}.table")
    if ":" not in spec:
        fail(f"{where}.table must look like <connectionId>:DB.SCHEMA.TABLE (got {spec!r})")
    conn, path = spec.split(":", 1)
    parts = path.split(".")
    if not conn or not 2 <= len(parts) <= 3 or not all(parts):
        fail(f"{where}.table path must have 2 or 3 parts (got {spec!r})")
    if "<" in path:
        fail(f"{where}.table is still a placeholder ({spec!r}): fill in the real table")
    return conn, parts


def refs(formula: str) -> list[str]:
    """Warehouse columns a formula names as [COLUMN], ignoring text inside string literals."""
    out = []
    for i, part in enumerate(STRING_RE.split(formula)):
        if i % 2 == 0:
            out += REF_RE.findall(part)
    return out


def qualify(formula: str, prefix: str) -> str:
    """[COL] -> [prefix/COL], leaving string literals alone."""
    parts = STRING_RE.split(formula)
    for i in range(0, len(parts), 2):
        parts[i] = REF_RE.sub(lambda m: f"[{prefix}/{m.group(1)}]", parts[i])
    return "".join(parts)


class Field:
    """One mapped field. kind is "dim" (row level) or "agg"."""

    def __init__(self, name: str, spec: Any, where: str):
        self.name, self.label, self.column, self.number_format = name, name, None, None
        if isinstance(spec, str):
            self.kind, self.column = "dim", _text(spec, where)
            self.formula = f"[{spec}]"
            if "[" in spec or "]" in spec or "/" in spec:
                fail(f"{where}: a string value is a warehouse column name; write formulas as "
                     '{"formula": ...} or {"agg": ...}')
            return
        _obj(spec, where, {"formula", "agg", "date", "bucket", "format", "number_format", "label", "text"})
        self.label = _text(spec["label"], f"{where}.label") if "label" in spec else name
        if "[" in self.label or "]" in self.label or "/" in self.label:
            fail(f"{where}.label can't contain [, ] or /")
        is_text = spec.get("text", False)
        if not isinstance(is_text, bool) or (is_text and ("agg" not in spec or "number_format" in spec)):
            fail(f'{where}: "text": true marks an "agg" formula that returns words, without a number_format')
        fmt = spec.get("number_format")
        if "number_format" in spec:
            if "date" in spec:
                fail(f'{where}: "number_format" doesn\'t go with "date"')
            if not isinstance(fmt, str) or not NUMBER_FORMAT_RE.fullmatch(fmt):
                fail(f'{where}.number_format must be a d3 number format such as "$,.0f", ".1%" or ",.2f" (got {fmt!r})')
        self.number_format = fmt or (DEFAULT_NUMBER_FORMAT if "agg" in spec and not is_text else None)
        forms = [k for k in ("formula", "agg", "date") if k in spec]
        if len(forms) != 1:
            fail(f'{where} needs exactly one of "formula", "agg" or "date"')
        form = forms[0]
        if form != "date" and ("bucket" in spec or "format" in spec):
            fail(f'{where}: "bucket" and "format" only go with "date"')
        if form == "date":
            col = _text(spec["date"], f"{where}.date")
            bucket = spec.get("bucket")
            if bucket not in BUCKETS:
                fail(f"{where}.bucket must be one of {', '.join(sorted(BUCKETS))}")
            fmt = spec.get("format", BUCKETS[bucket])
            if bucket == "quarter":
                if "format" in spec:
                    fail(f'{where}: a quarter bucket is always "Q1".."Q4" and takes no format')
                self.formula = f'"Q" & Text(DatePart("quarter", [{col}]))'
            else:
                fmt = _text(fmt, f"{where}.format")
                if '"' in fmt:
                    fail(f'{where}.format can\'t contain a double quote')
                self.formula = f'DateFormat([{col}], "{fmt}")'
            self.kind = "dim"
            return
        self.formula = _text(spec[form], f"{where}.{form}")
        self.kind = "agg" if form == "agg" else "dim"
        has_agg = bool(AGG_RE.search("".join(STRING_RE.split(self.formula)[0::2])))
        if form == "agg" and not has_agg:
            fail(f'{where}: "agg" formula has no aggregate function; use "formula" for a row-level value')
        if form == "formula" and has_agg:
            fail(f'{where}: "formula" is row level; put aggregate formulas under "agg"')


class Dataset:
    """A mapped dataset, or a derived one merged over its base."""

    def __init__(self, name: str, raw: dict, where: str):
        self.name = name
        self.sql = None
        if "sql" in raw or "connection" in raw:
            if "table" in raw:
                fail(f'{where} has both "table" and "sql"; use one')
            self.conn, self.path = _text(raw.get("connection"), f"{where}.connection"), ["Custom SQL"]
            self.sql = _text(raw.get("sql"), f"{where}.sql").strip().rstrip(";")
            if not re.match(r"(?:select|with)\b", self.sql, re.I) or ";" in STRING_SQL_RE.sub("", self.sql):
                fail(f"{where}.sql must be a single SELECT (or WITH … SELECT) statement")
        else:
            self.conn, self.path = parse_table(raw.get("table"), where)
        cols = _obj(raw.get("columns"), f"{where}.columns")
        if not cols:
            fail(f"{where}.columns is empty")
        self.fields = {k: Field(k, v, f"{where}.columns.{k}") for k, v in cols.items()}
        allowed = {_text(c, f"{where}.source_columns[]") for c in _list(raw.get("source_columns", []),
                                                                      f"{where}.source_columns")}
        allowed |= {f.column for f in self.fields.values() if f.column}
        self.allowed = allowed
        for f in self.fields.values():
            self._check(f.formula, f"{where}.columns.{f.name}")

        self.filters = _list(raw.get("filters", []), f"{where}.filters")
        for i, flt in enumerate(self.filters):
            w = f"{where}.filters[{i}]"
            _obj(flt, w, {"column", "in", "from", "before", "formula"})
            keys = set(flt)
            if keys == {"column", "in"}:
                if not _list(flt["in"], f"{w}.in"):
                    fail(f"{w}.in is empty")
                self._column(flt["column"], w)
            elif "column" in keys and keys <= {"column", "from", "before"} and len(keys) > 1:
                self._column(flt["column"], w)
                for k in ("from", "before"):
                    if k in flt and not (isinstance(flt[k], str) and DATE_RE.fullmatch(flt[k])):
                        fail(f"{w}.{k} must be a YYYY-MM-DD date")
            elif keys == {"formula"}:
                self._check(_text(flt["formula"], f"{w}.formula"), w)
            else:
                fail(f'{w} must be {{column, in}}, {{column, from, before}} or {{formula}}')

        self.top = raw.get("top")
        if self.top is not None:
            w = f"{where}.top"
            _obj(self.top, w, {"by", "count", "tie_break"})
            self._measure(self.top.get("by"), f"{w}.by")
            n = self.top.get("count")
            if not isinstance(n, int) or isinstance(n, bool) or n < 1:
                fail(f"{w}.count must be a positive whole number")
            tb = self.top.get("tie_break")
            if tb is not None:
                _obj(tb, f"{w}.tie_break", {"field", "order", "scale"})
                if tb.get("field") not in self.fields:
                    fail(f"{w}.tie_break.field {tb.get('field')!r} is not one of this dataset's columns")
                if tb.get("order", "asc") not in ("asc", "desc"):
                    fail(f'{w}.tie_break.order must be "asc" or "desc"')
                scale = tb.get("scale")
                if not isinstance(scale, int) or isinstance(scale, bool) or scale < 1:
                    fail(f"{w}.tie_break.scale must be a positive whole number")
        self.sort = raw.get("sort")
        if self.sort is not None:
            w = f"{where}.sort"
            _obj(self.sort, w, {"by", "direction"})
            if self.sort.get("by") not in self.fields:
                fail(f"{w}.by {self.sort.get('by')!r} is not one of this dataset's columns")
            if self.sort.get("direction", "asc") not in ("asc", "desc"):
                fail(f'{w}.direction must be "asc" or "desc"')

    def _column(self, col: Any, where: str) -> None:
        if col not in self.allowed:
            fail(f"{where}: column {col!r} is not in source_columns")

    def _check(self, formula: str, where: str) -> None:
        for r in refs(formula):
            if r not in self.allowed:
                fail(f"{where}: [{r}] is not in source_columns (formulas name warehouse columns only)")

    def _measure(self, field: Any, where: str) -> None:
        if field not in self.fields or self.fields[field].kind != "agg":
            fail(f"{where} {field!r} must be a column of this dataset with an \"agg\" formula")


class Mapping:
    def __init__(self, raw: Any):
        _obj(raw, "the mapping", ROOT_KEYS | {"writeback"})  # writeback: app-package mappings
        self.title = raw.get("title")
        datasets = _obj(raw.get("datasets"), '"datasets"')
        derived = _obj(raw.get("derived", {}), '"derived"')
        self.datasets: dict[str, Dataset] = {}
        for name, d in datasets.items():
            _obj(d, f"datasets.{name}", DATASET_KEYS)
            self.datasets[name] = Dataset(name, d, f"datasets.{name}")
        self.base_of = {n: n for n in self.datasets}
        for name, d in derived.items():
            w = f"derived.{name}"
            _obj(d, w, DERIVED_KEYS)
            src = d.get("from")
            if src not in datasets:
                fail(f"{w}.from {src!r} is not a mapped dataset")
            if name in datasets:
                fail(f"{name!r} is in both datasets and derived")
            base = datasets[src]
            merged = dict(base)
            merged["columns"] = {**base.get("columns", {}), **_obj(d.get("columns", {}), f"{w}.columns")}
            merged["source_columns"] = list(base.get("source_columns", [])) + \
                list(_list(d.get("source_columns", []), f"{w}.source_columns"))
            merged["filters"] = list(base.get("filters", [])) + list(_list(d.get("filters", []), f"{w}.filters"))
            for k in ("top", "sort"):
                if k in d:
                    merged[k] = d[k]
            self.datasets[name] = Dataset(name, merged, w)
            self.base_of[name] = src

        def entries(key: str, allowed: set[str]) -> list[dict]:
            out = []
            for i, e in enumerate(_list(raw.get(key, []), f'"{key}"')):
                w = f"{key}[{i}]"
                _obj(e, w, allowed)
                if e.get("dataset") not in self.datasets:
                    fail(f"{w}.dataset {e.get('dataset')!r} is not in datasets or derived")
                out.append(e)
            return out

        self.charts = entries("charts", CHART_KEYS)
        self.kpis = entries("kpis", TOP_KEYS)
        self.texts = _list(raw.get("texts", []), '"texts"')
        for i, t in enumerate(self.texts):
            _obj(t, f"texts[{i}]", TEXT_KEYS)
            items = _list(t.get("items"), f"texts[{i}].items")
            if not items:
                fail(f"texts[{i}].items is empty")
            for j, it in enumerate(items):
                _obj(it, f"texts[{i}].items[{j}]", {"head", "body"})
                for k in it:
                    _text(it[k], f"texts[{i}].items[{j}].{k}")
                if not it:
                    fail(f"texts[{i}].items[{j}] needs a head or a body")
        self.tables = entries("tables", TABLE_KEYS)
        self.controls = entries("controls", CONTROL_KEYS)
        for i, c in enumerate(self.charts):
            w, ds = f"charts[{i}]", self.datasets[c["dataset"]]
            if c.get("type") not in CHART_KINDS:
                fail(f"{w}.type must be one of {', '.join(sorted(CHART_KINDS))}")
            ys = _list(c.get("y"), f"{w}.y")
            if not ys:
                fail(f"{w}.y is empty")
            for f in [c.get("x")] + ys:
                if f not in ds.fields:
                    fail(f"{w}: {f!r} is not a column of dataset {ds.name!r}")
            if c.get("stacking") not in (None, "none", "stacked"):
                fail(f'{w}.stacking must be "none" or "stacked"')
            if "y2" in c:
                y2 = _list(c["y2"], f"{w}.y2")
                if CHART_KINDS[c["type"]] != "combo-chart":
                    fail(f'{w}.y2 only goes with type "composed"')
                if not y2 or any(f not in ys for f in y2) or not set(ys) - set(y2):
                    fail(f"{w}.y2 must list some, not all, of its y fields")
            if c.get("orientation") not in (None, "horizontal", "vertical"):
                fail(f'{w}.orientation must be "horizontal" or "vertical"')
        for i, k in enumerate(self.kpis):
            self.datasets[k["dataset"]]._measure(k.get("value"), f"kpis[{i}].value")
        for i, t in enumerate(self.tables):
            fields = _list(t.get("fields"), f"tables[{i}].fields")
            if not fields:
                fail(f"tables[{i}].fields is empty")
            for f in fields:
                if f not in self.datasets[t["dataset"]].fields:
                    fail(f"tables[{i}]: {f!r} is not a column of dataset {t['dataset']!r}")
        for i, c in enumerate(self.controls):
            w = f"controls[{i}]"
            for d in [c["dataset"]] + _list(c.get("also", []), f"{w}.also"):
                if d not in self.datasets:
                    fail(f"{w}.also {d!r} is not in datasets or derived")
                f = self.datasets[d].fields.get(c.get("field"))
                if f is None or f.kind != "dim":
                    fail(f"{w}.field {c.get('field')!r} must be a row-level column of dataset {d!r}")
            values = _list(c.get("values"), f"{w}.values")
            if not values or not all(isinstance(v, str) for v in values):
                fail(f"{w}.values must be a non-empty list of strings")
            if "default" in c and c["default"] not in values:
                fail(f"{w}.default must be one of its values")


# --------------------------------------------------------------------------
# What the artifact source adds to the manifest's chart list
# --------------------------------------------------------------------------

def source_text(manifest: dict, manifest_path: Path) -> str | None:
    """The artifact's source (path as read-exports saw it: cwd, then the manifest's parents)."""
    p = Path(str(manifest["asset"]["source"].get("path") or ""))
    bases = [Path(".")] + list(manifest_path.resolve().parents)
    for c in ([p] if p.is_absolute() else [b / p for b in bases]):
        if c.is_file():
            return aam.read_text(c)
    return None


def chart_hints(src: str | None, charts: list[dict]) -> list[dict | None]:
    """Per manifest chart: stacking, orientation, innerRadius and series shapes read from Recharts JSX."""
    out: list[dict | None] = [None] * len(charts)
    if src is None:
        return out
    blocks = aam._recharts_blocks(src)
    for i, c in enumerate(charts):
        if c.get("library") != "recharts":
            continue
        block = next(blocks, None)
        if block is None or block[0].lower() != str(c.get("type")):
            continue
        _, attrs, inner = block
        series = re.findall(r"<(Bar|Line|Area)\b([^>]*)>", inner)
        shapes, stacks, axes = {}, [], {}
        for tag, a in series:
            key = re.search(r"dataKey=[\"']([^\"']+)", a)
            if key:
                shapes[key.group(1)] = tag.lower()
                ax = re.search(r"\byAxisId=(?:\{\s*)?[\"']?([\w-]+)", a)
                axes[key.group(1)] = ax.group(1) if ax else None
            stack = re.search(r"\bstackId=(?:\{\s*)?[\"']?([\w-]+)", a)
            stacks.append(stack.group(1) if stack else None)
        first = next(iter(axes.values()), None)
        out[i] = {"stacks": stacks, "shapes": shapes, "y2": [f for f, a in axes.items() if a != first],
                  "horizontal": bool(re.search(r"\blayout=[\"']vertical[\"']", attrs)),
                  "donut": bool(re.search(r"<Pie\b[^>]*\binnerRadius=(?!\{\s*0\s*\})(?![\"']0[\"'%])", inner))}
    return out


# --------------------------------------------------------------------------
# Spec
# --------------------------------------------------------------------------

class Builder:
    def __init__(self, mapping: Mapping, page_name: str):
        self.m = mapping
        self.page_name = page_name
        self.prefix = "d-" + slug(page_name, 30)
        self.bases: dict[tuple, dict] = {}
        self.data_elements: list[dict] = []
        self.placed: list[tuple[str, str]] = []  # (element id, layout class) on the dashboard page
        self.elements: list[dict] = []
        self.counts: dict[str, int] = {}
        self.names: set[str] = set()
        self.built: list[str] = []
        self.skipped: list[str] = []
        self.notes: list[str] = []
        self.used: dict[str, set[str]] = {}
        self.note_of: dict[str, str] = {}  # KPI element id -> the text element under it

    def new_id(self, what: str) -> str:
        self.counts[what] = self.counts.get(what, 0) + 1
        return f"{self.prefix}-{what}-{self.counts[what]}"

    def unique_name(self, name: str) -> str:
        out, n = name, 2
        while out.lower() in self.names:
            out, n = f"{name} {n}", n + 1
        self.names.add(out.lower())
        return out

    # -- source tables -----------------------------------------------------
    def base(self, ds: Dataset) -> dict:
        """The table element a dataset's charts read: its warehouse columns, with its row filters.
        A derived dataset with the same table and filters shares its base's element."""
        key = (self.m.base_of[ds.name], ds.conn, tuple(ds.path), ds.sql, json.dumps(ds.filters, sort_keys=True))
        b = self.bases.get(key)
        if b is None:
            eid = self.new_id("data")
            name = self.unique_name(words(f"{self.page_name} data {ds.name}"))
            b = self.bases[key] = {"id": eid, "name": name, "cols": {}, "filters": []}
            el = {"id": eid, "kind": "table", "name": name,
                  "source": {"kind": "sql", "connectionId": ds.conn, "statement": ds.sql} if ds.sql else
                            {"kind": "warehouse-table", "connectionId": ds.conn, "path": ds.path}, "columns": []}
            b["el"] = el
            self.data_elements.append(el)
            table = ds.path[-1]
            for i, flt in enumerate(ds.filters):
                if "in" in flt:
                    col, values = self.passthrough(b, table, flt["column"]), flt["in"]
                else:
                    if "formula" in flt:
                        test = qualify(flt["formula"], table)
                    else:
                        ref = f"[{table}/{flt['column']}]"
                        tests = [f'{ref} >= Date("{flt["from"]}")' if "from" in flt else "",
                                 f'{ref} < Date("{flt["before"]}")' if "before" in flt else ""]
                        test = " and ".join(t for t in tests if t)
                    col = f"{eid}-keep-{i + 1}"
                    el["columns"].append({"id": col, "name": f"Keep {i + 1}", "formula": f"Text({test})"})
                    values = ["true"]
                el.setdefault("filters", []).append(
                    {"id": f"{eid}-filter-{i + 1}", "columnId": col, "kind": "list", "mode": "include",
                     "values": values})
        return b

    def passthrough(self, base: dict, table: str, column: str) -> str:
        cid = base["cols"].get(column)
        if cid is None:
            cid = f"{base['id']}-col-{len(base['cols']) + 1}-{slug(column)}"
            base["cols"][column] = cid
            base["el"]["columns"].append({"id": cid, "name": column, "formula": f"[{table}/{column}]"})
        return cid

    def column(self, eid: str, ds: Dataset, base: dict, field: str, formula: str | None = None) -> dict:
        """A chart column for a mapped field, reading the base element."""
        f = ds.fields[field]
        for r in refs(f.formula):
            self.passthrough(base, ds.path[-1], r)
        self.used.setdefault(ds.name, set()).add(field)
        col = {"id": f"{eid}-{slug(field)}-{list(ds.fields).index(field) + 1}", "name": f.label,
               "formula": formula or qualify(f.formula, base["name"])}
        if f.number_format:
            col["format"] = {"kind": "number", "formatString": f.number_format}
        return col

    def element(self, eid: str, kind: str, name: str, base: dict, columns: list, **extra) -> dict:
        return {"id": eid, "kind": kind, "name": name, "source": {"kind": "table", "elementId": base["id"]},
                "columns": columns, **extra}

    def top_filter(self, eid: str, ds: Dataset, column_id: str) -> dict:
        return {"id": f"{eid}-top", "columnId": column_id, "kind": "top-n", "rankingFunction": "rank",
                "mode": "top-n", "rowCount": ds.top["count"], "includeNulls": "never"}

    def tie_key(self, eid: str, ds: Dataset, base: dict) -> dict:
        """One rank key for "by, then tie-break": rank() keeps ties and takes one column."""
        by, tb = ds.fields[ds.top["by"]], ds.top["tie_break"]
        other = ds.fields[tb["field"]]
        for r in refs(by.formula) + refs(other.formula):
            self.passthrough(base, ds.path[-1], r)
        tie = qualify(other.formula, base["name"])
        if other.kind != "agg":
            tie = f"Max({tie})"
        sign = "-" if tb.get("order", "asc") == "asc" else "+"
        return {"id": f"{eid}-rankkey", "name": "rank key", "hidden": True,
                "formula": f"({qualify(by.formula, base['name'])}) * {tb['scale']} {sign} {tie}"}

    # -- elements ------------------------------------------------------------
    def add(self, el: dict, layout: str, described: str) -> None:
        self.elements.append(el)
        self.placed.append((el["id"], layout))
        self.built.append(f"{el['kind']} \"{el['name']}\" ({described})")

    def chart(self, ctype: str, ds: Dataset, x: str, ys: list[str], title: str | None,
              stacking: str | None, orientation: str | None, hint: dict | None,
              y2: list[str] | None = None) -> None:
        hint = hint or {}
        if ctype == "pie" and hint.get("donut"):
            ctype = "donut"
        kind = CHART_KINDS[ctype]
        name = title or words(f"{' and '.join(ys)} by {x}")
        if kind != "scatter-chart" and (ds.fields[x].kind == "agg" or any(ds.fields[y].kind != "agg" for y in ys)):
            self.skipped.append(f"{ctype} \"{name}\": x must be a row-level column and every y an \"agg\" "
                                f"formula in dataset {ds.name!r}")
            return
        base = self.base(ds)
        if ctype == "radar":
            self.notes.append(f"\"{name}\": Sigma has no radar chart; built as a bar chart.")
        if kind == "scatter-chart":
            self.scatter(ds, base, x, ys, name)
            return
        eid = self.new_id("chart")
        cols = [self.column(eid, ds, base, f) for f in [x] + ys]
        xid, yids = cols[0]["id"], [c["id"] for c in cols[1:]]
        sort = None
        if ds.sort:
            by = self.column(eid, ds, base, ds.sort["by"])
            if by["id"] not in [c["id"] for c in cols]:
                cols.append(by)
            sort = {"by": by["id"], "direction": "descending" if ds.sort.get("direction") == "desc" else "ascending"}
        el = self.element(eid, kind, name, base, cols)
        if kind in ("pie-chart", "donut-chart"):
            if len(ys) != 1:
                self.notes.append(f"\"{name}\": a {ctype} chart draws one value; only {ys[0]} is used.")
            el["color"] = {"columnId": xid, **({"sort": sort} if sort else {})}
            el["value"] = {"columnId": yids[0]}
        else:
            el["xAxis"] = {"columnId": xid, **({"sort": sort} if sort else {})}
            axis = list(yids)
            if kind == "combo-chart":
                shapes = hint.get("shapes", {})
                axis = [{"columnId": c, "type": "line"} if shapes.get(y) in ("line", "area") else c
                        for c, y in zip(yids, ys)]
                if "area" in shapes.values():
                    self.notes.append(f"\"{name}\": area series are drawn as lines.")
                if not any(isinstance(a, dict) for a in axis):
                    self.notes.append(f"\"{name}\": no line series known for this combo chart; all drawn as bars.")
                right = [y for y in (hint.get("y2", []) if y2 is None else y2) if y in ys]
                if right:
                    # yAxis keeps every series (with its type); yAxis2 names the ones drawn on the right
                    el["yAxis2"] = {"columnIds": [c for c, y in zip(yids, ys) if y in right]}
                else:
                    self.notes.append(f"\"{name}\": all series share one y axis. If one is a percentage or much "
                                      "smaller, it will look flat: list it under \"y2\" in the mapping's chart.")
            el["yAxis"] = {"columnIds": axis}
            if kind in ("bar-chart", "area-chart") and len(ys) > 1:
                stacks = hint.get("stacks") or []
                if stacking is None:
                    stacking = "stacked" if stacks and all(stacks) else "none"
                    if len(set(stacks)) > 1:
                        self.notes.append(f"\"{name}\": series use different or partial stackIds; "
                                          f"built {'stacked' if stacking == 'stacked' else 'side by side'}.")
                    if not stacks and not hint:
                        self.notes.append(f"\"{name}\": stacking unknown from the source; built side by side.")
                if stacking == "none":  # stacked is Sigma's default, and it drops the key on write
                    el["stacking"] = stacking
            horizontal = orientation == "horizontal" or (orientation is None and hint.get("horizontal"))
            if horizontal:
                if kind == "bar-chart":
                    el["orientation"] = "horizontal"
                else:
                    self.notes.append(f"\"{name}\": horizontal layout is only applied to bar charts.")
        if ds.top:
            if ds.top.get("tie_break"):
                key = self.tie_key(eid, ds, base)
                cols.append(key)
                el["filters"] = [self.top_filter(eid, ds, key["id"])]
            else:
                by = self.column(eid, ds, base, ds.top["by"])
                if by["id"] not in [c["id"] for c in cols]:
                    cols.append(by)
                el["filters"] = [self.top_filter(eid, ds, by["id"])]
                self.notes.append(f"\"{name}\": top {ds.top['count']} uses rank, which keeps ties at the cut.")
        self.add(el, "chart", f"dataset {ds.name}: {x} / {', '.join(ys)}")

    def scatter(self, ds: Dataset, base: dict, x: str, ys: list[str], name: str) -> None:
        """Sigma scatter charts don't aggregate: group in a table first, one row per point."""
        grain = [f for f, v in ds.fields.items() if v.kind == "dim" and f != x and f not in ys]
        measures = [x] + ys
        if not grain or any(ds.fields[f].kind != "agg" for f in measures):
            self.skipped.append(f"scatter \"{name}\": needs at least one row-level column (one point per value) "
                                f"and \"agg\" formulas for {', '.join(measures)}")
            return
        sid = self.new_id("points")
        sname = self.unique_name(words(f"{self.page_name} points {ds.name}"))
        cols = [self.column(sid, ds, base, f) for f in grain + measures]
        src = self.element(sid, "table", sname, base, cols, groupings=[{
            "id": f"{sid}-group", "groupBy": [c["id"] for c in cols[:len(grain)]],
            "calculations": [c["id"] for c in cols[len(grain):]]}])
        if ds.top:
            by = self.column(sid, ds, base, ds.top["by"])
            if by["id"] not in [c["id"] for c in cols]:
                cols.append(by)
                src["groupings"][0]["calculations"].append(by["id"])
            src["filters"] = [self.top_filter(sid, ds, by["id"])]
        self.data_elements.append(src)

        eid = self.new_id("chart")
        points = []
        for f in grain[:1] + measures:
            ref = f"[{sname}/{ds.fields[f].label}]"
            points.append(self.column(eid, ds, base, f, f"Max({ref})" if f in ys else ref))
        el = {"id": eid, "kind": "scatter-chart", "name": name, "source": {"kind": "table", "elementId": sid},
              "columns": points, "color": {"by": "category", "column": points[0]["id"]},
              "xAxis": {"columnId": points[1]["id"]}, "yAxis": {"columnIds": [c["id"] for c in points[2:]]}}
        if len(grain) > 1:
            self.notes.append(f"\"{name}\": points are colored by {grain[0]} only.")
        self.add(el, "chart", f"dataset {ds.name}: {x} / {', '.join(ys)}, one point per {', '.join(grain)}")

    def kpi(self, k: dict) -> None:
        ds = self.m.datasets[k["dataset"]]
        base, eid = self.base(ds), self.new_id("kpi")
        if ds.top:
            self.notes.append(f"KPI {k['value']}: the dataset's top-N is not applied to a KPI.")
        col = self.column(eid, ds, base, k["value"])
        if k.get("note"):
            nid = self.new_id("note")
            self.elements.append({"id": nid, "kind": "text", "body": self.render(k["note"], f"note of KPI {k['value']}")})
            self.note_of[eid] = nid
        self.add(self.element(eid, "kpi-chart", k.get("title") or k["value"], base, [col],
                              value={"columnId": col["id"]}), "kpi", f"dataset {ds.name}: {k['value']}")

    def render(self, template: str, where: str) -> str:
        """Text with {{dataset.field}} replaced by the field's live formula: {{formula | format}}."""
        parts = re.split(r"\{\{(.*?)\}\}", _text(template, where))
        if any("{{" in p or "}}" in p for p in parts[0::2]):
            fail(f"{where}: unmatched {{{{ or }}}}")
        for i in range(1, len(parts), 2):
            dname, _, field = parts[i].strip().partition(".")
            ds = self.m.datasets.get(dname)
            if ds is None or field not in ds.fields:
                fail(f"{where}: {{{{{parts[i]}}}}} must name a mapped field as {{{{dataset.field}}}}")
            f = ds.fields[field]
            if f.kind != "agg":
                fail(f"{where}: {{{{{parts[i]}}}}} is row level; text needs an \"agg\" field")
            base = self.base(ds)
            for r in refs(f.formula):
                self.passthrough(base, ds.path[-1], r)
            self.used.setdefault(ds.name, set()).add(field)
            parts[i] = "{{" + qualify(f.formula, base["name"]) + (f" | {f.number_format}" if f.number_format else "") + "}}"
        return "".join(parts)

    def text(self, t: dict) -> None:
        """A heading and one text element per point."""
        if t.get("title"):
            eid = self.new_id("text")
            self.elements.append({"id": eid, "kind": "text", "body": "## " + self.render(t["title"], "a text title")})
            self.placed.append((eid, "heading"))
        for n, it in enumerate(t["items"], 1):
            eid = self.new_id("text")
            head = f"**{n}. {self.render(it['head'], 'a text head')}**" if it.get("head") else ""
            body = self.render(it["body"], "a text body") if it.get("body") else ""
            self.elements.append({"id": eid, "kind": "text", "body": "\n\n".join(x for x in (head, body) if x)})
            self.placed.append((eid, "point"))
        self.built.append(f"text \"{t.get('title', '')}\" ({len(t['items'])} point(s), numbers live)")

    def table(self, t: dict) -> None:
        ds = self.m.datasets[t["dataset"]]
        base, eid = self.base(ds), self.new_id("table")
        cols = [self.column(eid, ds, base, f) for f in t["fields"]]
        dims = [c["id"] for c, f in zip(cols, t["fields"]) if ds.fields[f].kind == "dim"]
        aggs = [c["id"] for c, f in zip(cols, t["fields"]) if ds.fields[f].kind == "agg"]
        el = self.element(eid, "table", t.get("title") or words(ds.name), base, cols)
        name = el["name"]
        if aggs:
            if not dims:
                self.skipped.append(f"table \"{name}\": only aggregates, no row-level column to group by")
                return
            grouping = {"id": f"{eid}-group", "groupBy": dims, "calculations": aggs}
            el["groupings"] = [grouping]
        if ds.sort:
            by = self.column(eid, ds, base, ds.sort["by"])
            if by["id"] not in [c["id"] for c in cols]:
                self.notes.append(f"\"{name}\": sort field {ds.sort['by']} is not in the table; not sorted.")
            else:
                order = {"columnId": by["id"],
                         "direction": "descending" if ds.sort.get("direction") == "desc" else "ascending"}
                if aggs:
                    el["groupings"][0]["sort"] = [order]
                else:
                    el["sort"] = [order]
        if ds.top:
            if not aggs:
                self.skipped.append(f"table \"{name}\": top-N needs a grouped table with an aggregate")
                return
            if ds.top.get("tie_break"):
                key = self.tie_key(eid, ds, base)
            else:
                key = self.column(eid, ds, base, ds.top["by"])
                self.notes.append(f"\"{name}\": top {ds.top['count']} uses rank, which keeps ties at the cut.")
            if key["id"] not in [c["id"] for c in cols]:
                cols.append(key)
                el["groupings"][0]["calculations"].append(key["id"])
            el["filters"] = [self.top_filter(eid, ds, key["id"])]
        self.add(el, "table", f"dataset {ds.name}: {', '.join(t['fields'])}")

    def control(self, c: dict) -> None:
        """A list control on the dataset's source table, so every element reading it is filtered."""
        targets = [self.control_target(self.m.datasets[d], c["field"]) for d in [c["dataset"]] + c.get("also", [])]
        eid = self.new_id("control")
        name = c.get("title") or words(c["field"]).title()
        el = {"id": eid, "kind": "control", "controlId": slug(f"{self.prefix}-{c['field']}", 60), "name": name,
              "controlType": "list", "mode": "include", "selectionMode": "single",
              "source": {"kind": "manual", "valueType": "text", "values": c["values"], "labels": c["values"]},
              "filters": [{"source": {"kind": "table", "elementId": b}, "columnId": t} for b, t in dict(targets).items()]}
        if "default" in c:
            el["value"] = c["default"]
        self.add(el, "control", f"filters {', '.join([c['dataset']] + c.get('also', []))} on {c['field']}")

    def control_target(self, ds: Dataset, field: str) -> tuple[str, str]:
        """(source table element, column) a control filters for one dataset."""
        base, f, table = self.base(ds), ds.fields[field], ds.path[-1]
        for r in refs(f.formula):
            self.passthrough(base, table, r)
        self.used.setdefault(ds.name, set()).add(field)
        if f.column:
            return base["id"], base["cols"][f.column]
        target = f"{base['id']}-calc-{slug(f.name)}"
        if target not in [x["id"] for x in base["el"]["columns"]]:
            base["el"]["columns"].append({"id": target, "name": f.name, "formula": qualify(f.formula, table)})
        return base["id"], target

    # -- layout --------------------------------------------------------------
    def layout(self, pages: list[tuple[str, list[tuple[str, str]]]]) -> str:
        out = ['<?xml version="1.0" encoding="utf-8"?>']
        for pid, items in pages:
            out.append(f'<Page type="grid" gridTemplateColumns="repeat(24, 1fr)" gridTemplateRows="auto" '
                       f'id={quoteattr(pid)}>')
            row = 1
            for group, height, per_row in (("control", 3, 4), ("heading", 2, 1), ("point", 5, 3), ("kpi", 6, 4), ("chart", 12, 1), ("table", 12, 1)):
                ids = [e for e, g in items if g == group]
                for start in range(0, len(ids), per_row):
                    chunk = ids[start:start + per_row]
                    width = 24 // (per_row if group == "control" else len(chunk))
                    for i, eid in enumerate(chunk):
                        out.append(f'  <Element elementId={quoteattr(eid)} gridColumn="{i * width + 1} / '
                                   f'{(i + 1) * width + 1}" gridRow="{row} / {row + height}"/>')
                    row += height
                    notes = [(i, self.note_of[e]) for i, e in enumerate(chunk) if e in self.note_of]
                    for i, nid in notes:
                        out.append(f'  <Element elementId={quoteattr(nid)} gridColumn="{i * width + 1} / '
                                   f'{(i + 1) * width + 1}" gridRow="{row} / {row + 2}"/>')
                    row += 2 if notes else 0
            out.append("</Page>")
        return "\n".join(out) + "\n"


def build(manifest: dict, mapping_raw: Any, src: str | None, name: str | None = None) -> tuple[dict, Builder]:
    """(contents, builder). builder.built / .skipped / .notes describe what happened."""
    mapping = Mapping(mapping_raw)
    art = manifest.get("artifact")
    if not isinstance(art, dict) or manifest["targets"]["sigma"].get("kind") != "sigma-workbook":
        raise SystemExit(f"Manifest target is {manifest['targets']['sigma'].get('kind')}, not sigma-workbook "
                         "(a dashboard artifact). Use build-agent-spec.py or app-package.py instead.")
    page_name = str(mapping.title or name or manifest["asset"]["name"])[:60]
    b = Builder(mapping, page_name)
    charts = art.get("charts") or []
    hints = chart_hints(src, charts)
    if src is None and charts:
        b.notes.append("Artifact source not found: donut, stacking, horizontal and line-series details are "
                       "not known.")

    declared: dict[int, list[dict]] = {}
    extra = []
    for i, d in enumerate(mapping.charts):
        n = d.get("manifest_chart")
        if n is None:
            extra.append(d)
        elif isinstance(n, int) and not isinstance(n, bool) and 0 <= n < len(charts):
            declared.setdefault(n, []).append(d)
        else:
            fail(f"charts[{i}].manifest_chart {n!r} is not an index into the manifest's {len(charts)} chart(s)")

    for c in mapping.controls:
        b.control(c)
    for t in mapping.texts:
        b.text(t)
    for k in mapping.kpis:
        b.kpi(k)

    def from_declaration(d: dict, hint: dict | None) -> None:
        b.chart(d["type"], mapping.datasets[d["dataset"]], d["x"], d["y"], d.get("title"),
                d.get("stacking"), d.get("orientation"), hint, d.get("y2"))

    for i, c in enumerate(charts):
        if i in declared:
            for d in declared[i]:
                from_declaration(d, hints[i])
            continue
        ctype, data, x, ys = str(c.get("type")), c.get("data"), c.get("x"), c.get("y") or []
        label = f"manifest chart {i} ({ctype}{f' of {data}' if data else ''})"
        if ctype not in CHART_KINDS:
            b.skipped.append(f"{label}: chart type not supported")
        elif not data:
            b.skipped.append(f"{label}: the manifest names no dataset; declare it in mapping.charts "
                             f"with \"manifest_chart\": {i}")
        elif data not in mapping.datasets:
            b.skipped.append(f"{label}: {data!r} is not a mapped dataset. If it is computed from another "
                             "dataset, name that one under mapping.derived")
        elif not x or not ys:
            b.skipped.append(f"{label}: the manifest lacks x or y; declare it in mapping.charts "
                             f"with \"manifest_chart\": {i}")
        else:
            missing = [f for f in [x] + ys if f not in mapping.datasets[data].fields]
            if missing:
                b.skipped.append(f"{label}: field(s) {', '.join(missing)} not mapped in dataset {data!r}")
            else:
                b.chart(ctype, mapping.datasets[data], x, ys, None, None, None, hints[i])
    for d in extra:
        from_declaration(d, None)
    for t in mapping.tables:
        b.table(t)

    # Every embedded dataset and field the artifact has, and the mapping left out, is reported.
    for d in art.get("hardcoded_datasets") or []:
        dname = d.get("name")
        using = [n for n, base in mapping.base_of.items() if base == dname or n == dname]
        used = set().union(*(b.used.get(n, set()) for n in using)) if using else set()
        if not using or not used:
            b.notes.append(f"Embedded dataset {dname!r}: no element reads it.")
            continue
        unused = [f for f in d.get("columns", []) if f not in used]
        if unused:
            b.notes.append(f"Embedded dataset {dname!r}: field(s) {', '.join(unused)} not rebuilt.")

    if not b.placed:
        raise SystemExit("Nothing to build:\n- " + "\n- ".join(b.skipped or ["the mapping declares no elements"]))
    data_page, page = f"{b.prefix}-pg-data", f"{b.prefix}-pg"
    contents = {
        "schemaVersion": 1,
        "kind": "workbook",
        "elements": b.data_elements + b.elements,
        "pages": [{"id": page, "name": page_name},
                  {"id": data_page, "name": f"{page_name} data"[:60], "visibility": "hidden"}],
        "layout": b.layout([(page, b.placed), (data_page, [(e["id"], "table") for e in b.data_elements])]),
    }
    return contents, b
