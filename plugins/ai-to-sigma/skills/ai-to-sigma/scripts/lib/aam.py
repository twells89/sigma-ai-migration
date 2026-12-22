"""AI Asset Manifest (AAM) — readers, classifiers and the canonical manifest.

Standard library only. Reads assets exported from ChatGPT Enterprise, Claude,
Microsoft Copilot and Google Gemini and normalizes each one into a
provider-neutral manifest (see refs/manifest.md).

Nothing here executes source code, calls a network, or writes to Sigma.
"""
from __future__ import annotations

import bisect
import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

AAM_VERSION = "0.1"

# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def slug(text: str, max_len: int = 48) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "asset").strip().lower()).strip("-")
    return (s or "asset")[:max_len]


def as_text(v: Any) -> str:
    """A config value as text: str as-is, a list of strings joined by lines, null/NaN as ''."""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        return "\n".join(v)
    return str(v)


def read_text(path: Path, limit: int = 2_000_000) -> str:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(limit)
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return ""


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse a SKILL.md-style YAML frontmatter block (flat keys + folded strings).

    Good enough for the Agent Skills fields (name, description, license,
    metadata keys). Unknown nested structures are kept as raw strings.
    """
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    block = text[3:end].strip("\n")
    body = text[end + 4:].lstrip("\n")
    meta: dict[str, Any] = {}
    key = None
    buf: list[str] = []

    def flush():
        if key is not None:
            val = " ".join(x.strip() for x in buf if x.strip())
            meta[key] = val.strip().strip('"').strip("'")

    for line in block.splitlines():
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m and not line.startswith(" "):
            flush()
            key, rest = m.group(1), m.group(2)
            buf = [] if rest in (">", ">-", "|", "|-", "") else [rest]
        else:
            buf.append(line)
    flush()
    return meta, body


def load_yaml_loose(text: str) -> dict[str, Any]:
    """Use PyYAML when present; otherwise pull top-level scalar/block keys."""
    try:  # optional, never required
        import yaml  # type: ignore
        data = yaml.safe_load(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        pass
    out: dict[str, Any] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", lines[i])
        if m:
            k, rest = m.group(1), m.group(2)
            if rest in ("|", "|-", "|+", ">", ">-", ">+"):
                block = []
                i += 1
                while i < len(lines) and (lines[i].startswith(" ") or not lines[i].strip()):
                    block.append(lines[i].strip())
                    i += 1
                out[k] = "\n".join(block).strip()
                continue
            out[k] = rest.strip().strip('"').strip("'")
        i += 1
    return out


def load_json_file(path: str | Path, what: str) -> Any:
    """json.loads a file, or exit with a clear message (no traceback)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
    except OSError as e:
        raise SystemExit(f"Can't read {what} {path}: {e.strerror or e}")
    except ValueError as e:
        raise SystemExit(f"{what.capitalize()} {path} is not valid JSON: {e}")


def load_manifest(path: str | Path) -> dict[str, Any]:
    """A manifest written by read-exports.py, with the keys the build scripts use, or a clear exit."""
    m = load_json_file(path, "manifest")
    ok = (isinstance(m, dict) and isinstance(m.get("asset"), dict) and isinstance(m["asset"].get("source"), dict)
          and isinstance(m.get("targets"), dict) and isinstance(m["targets"].get("sigma"), dict)
          and isinstance(m.get("instructions", {}), dict))
    if not ok:
        raise SystemExit(f"Manifest {path} doesn't have the AAM shape (asset, asset.source, targets.sigma). "
                         "Check it with scripts/validate-manifest.py.")
    for k in ("id", "name"):
        m["asset"][k] = as_text(m["asset"].get(k)) or "asset"
    return m


def read_text_file(path: str | Path) -> str:
    """A text file the user passed (instructions, ...): UTF-8, undecodable bytes replaced."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise SystemExit(f"Can't read {path}: {e.strerror or e}")


# --------------------------------------------------------------------------
# Classifiers
# --------------------------------------------------------------------------

STRUCTURED_EXT = {".csv", ".tsv", ".xlsx", ".xls", ".xlsm", ".parquet", ".jsonl"}
UNSTRUCTURED_EXT = {".pdf", ".docx", ".doc", ".txt", ".md", ".pptx", ".ppt", ".rtf", ".html", ".htm"}
CODE_EXT = {".py", ".js", ".ts", ".sh", ".rb", ".sql", ".ps1"}
INLINE_MAX_BYTES = 8_000

# Tool intents found in instructions. Each maps to a Sigma target or a gap.
TOOL_INTENTS: list[tuple[str, str, str, str]] = [
    # (intent, regex, sigma_target, status)
    ("web_search", r"\b(web ?search|search the (web|internet)|brows(e|ing) the web|web browsing|browser tool|bing|google search|deep research|look (it|this|that)? ?up online)\b",
     "mcp-connector (if a search MCP server is approved)", "gap"),
    ("code_execution", r"\b(code interpreter|advanced data analysis|run (python|code)|execute (python|code)|python sandbox|analysis tool|python tool|code execution tool|bash tool)\b"
     r"|\b(run|execute)\b[^.\n]{0,30}?(\bscripts?/|\.py\b)",
     "Sigma formulas / Python element / warehouse-agent tool", "review"),
    ("image_generation", r"\b(dall[-·]?e|image generation|generate (an |a )?(image|picture)|imagen)\b",
     "none", "gap"),
    ("file_search", r"\b(knowledge (base|files?)|uploaded (\w+ ){0,3}(files?|documents?|csvs?|spreadsheets?)|file search|retrieval"
     r"|attached (files?|documents?)|(csv|files?|documents?|spreadsheets?) (that )?(the user )?(attached|uploaded))\b",
     "search-service tool or agent data source", "review"),
    ("memory", r"\b(remember (this|that|the user)|long[- ]term memory|across conversations)\b",
     "warehouse context table (optional)", "gap"),
    ("canvas_or_artifacts", r"\b(canvas|artifacts?)\b",
     "Sigma workbook elements", "review"),
    ("charting", r"\b(chart|graph|plot|visuali[sz]e|dashboard)\b",
     "workbook charts beside the chat element", "mapped"),
]

CONNECTOR_NAMES = [
    "salesforce", "hubspot", "zendesk", "jira", "confluence", "slack", "gmail", "outlook",
    "google drive", "sharepoint", "onedrive", "teams", "notion", "gong", "github", "gitlab",
    "snowflake", "databricks", "bigquery", "servicenow", "workday", "netsuite", "asana", "linear",
    "gainsight", "box", "dropbox", "figma",
]

# Brand names match in any case; "Gem(s)", "Bard" and "GPTs" only capitalized, since
# "gem", "bard" and "gpts" are also ordinary words.
VENDOR_TERMS = (r"\b((?i:ChatGPT|GPT-[0-9o.]+|OpenAI|Claude|Anthropic|Copilot|Gemini|Codex|Bing)"
                r"|GPTs?|Bard|Gems?)\b")

SENSITIVE_PATTERNS = {
    # the lookbehind starts a match only at the start of a run, keeping long tokens linear
    "email_address": r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "phone_number": r"(?<!\d)(\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)",
    "us_ssn_like": r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)",
    "openai_key_like": r"\bsk-[A-Za-z0-9_-]{20,}",
    "aws_key_like": r"\bAKIA[0-9A-Z]{16}\b",
    "slack_token_like": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "github_token_like": r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    "inline_secret_assignment": r"(?i)\b(api[_-]?key|secret|password|bearer)\b\s*[:=]\s*['\"][^'\"]{8,}['\"]",
}


def scan_sensitive(text: str) -> list[dict[str, Any]]:
    """Return counts per sensitive pattern. Never returns the matched values."""
    findings = []
    for kind, pat in SENSITIVE_PATTERNS.items():
        n = len(re.findall(pat, text))
        if n:
            findings.append({"kind": kind, "count": n})
    return findings


# Connector names that are also ordinary words ("sales teams", "linear trend", "text box").
AMBIGUOUS_CONNECTORS = {"teams", "linear", "box", "notion", "outlook", "slack"}
_SERVICE_NOUN = r"(?=[ -](?:connector|channels?|messages?|api|integration|mcp|dms?|workspace|calendar|inbox)\b)"
_SENTENCE_START = re.compile(r"(?:^|[.!?:]\s+|\n)[\s\-*#>\"'`(\d.)]*$")
_REFERENCE = re.compile(r"@(?:tool|dataSource)\([^)\n]*\)")
_NEGATION = re.compile(r"\b(?:do not|don['\u2019]t|does not|never|cannot|can not|can['\u2019]t|must not|mustn['\u2019]t|"
                       r"should not|shouldn['\u2019]t|not allowed to|without)\b(?P<rest>[^.;:,!?\n]*)$", re.I)
_NEGATION_CANCELLED = re.compile(r"\b(?:unless|until|except|but|instead|forget|hesitate|fail)\b", re.I)


def _is_negated(text: str, start: int) -> bool:
    """True if a "do not / never / can't" in the same clause governs the match at start."""
    m = _NEGATION.search(text[max(0, start - 120):start])
    return bool(m) and not _NEGATION_CANCELLED.search(m.group("rest"))


def _connector_mentions(name: str, text: str) -> list[int]:
    """Start offsets where text means the product `name`. Letter/digit boundaries, so snake_case
    tool names (create_jira_issue) count."""
    word = r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])"
    if name not in AMBIGUOUS_CONNECTORS:
        return [m.start() for m in re.finditer(word, text, flags=re.I)]
    hits = [m.start() for m in re.finditer(word + _SERVICE_NOUN, text, flags=re.I)]
    hits += [m.start() for m in re.finditer(r"(?<=_)" + name + r"(?![A-Za-z0-9])|(?<![A-Za-z0-9])" + name + r"(?=_)",
                                            text, flags=re.I)]
    for m in re.finditer(r"(?<![A-Za-z0-9])" + name.capitalize() + r"(?![A-Za-z0-9])(?! Toolkit)", text):
        # a capital inside a sentence is the product; at the start of one it may just be the word
        if not _SENTENCE_START.search(text[max(0, m.start() - 40):m.start()]) or \
                (name == "slack" and re.match(r" (?:the|a|an|me|them)\b", text[m.end():])):
            hits.append(m.start())
    return sorted(set(hits))


def extract_tool_intents(text: str) -> list[dict[str, Any]]:
    """Tools and services the instructions rely on. `negated: True` marks one that is only ever
    ruled out ("never search the web"): still reword it, but it is not a gap."""
    out = []
    text = _REFERENCE.sub(" ", text)  # ids inside @tool("jira-issues") are already Sigma tools

    def add(intent: str, target: str, status: str, starts: list[int]) -> None:
        if not starts:
            return
        item: dict[str, Any] = {"intent": intent, "sigma_target": target, "status": status}
        if all(_is_negated(text, i) for i in starts):
            item["negated"] = True
        out.append(item)

    for intent, pat, target, status in TOOL_INTENTS:
        add(intent, target, status, [m.start() for m in re.finditer(pat, text, flags=re.I)])
    for name in CONNECTOR_NAMES:
        add(f"connector:{name}", "mcp-connector (admin registers)", "review", _connector_mentions(name, text))
    return out


def vendor_references(text: str) -> list[str]:
    return sorted({m.group(0) for m in re.finditer(VENDOR_TERMS, text)})


def classify_knowledge(path: Path, rel: str) -> dict[str, Any]:
    ext = path.suffix.lower()
    size = path.stat().st_size if path.exists() else 0
    if ext in STRUCTURED_EXT:
        cls, target = "structured", "warehouse"
    elif ext == ".json":
        cls, target = ("structured", "warehouse") if _json_is_tabular(path) else ("unstructured", "search-service")
    elif ext in CODE_EXT:
        cls, target = "code", "review"
    elif ext in UNSTRUCTURED_EXT:
        cls = "unstructured"
        target = "inline" if (ext in {".md", ".txt"} and size <= INLINE_MAX_BYTES) else "search-service"
    else:
        cls, target = "unknown", "review"
    return {"file": rel, "class": cls, "target": target, "bytes": size}


def _json_is_tabular(path: Path) -> bool:
    try:
        data = json.loads(read_text(path, 5_000_000))
    except Exception:
        return False
    return isinstance(data, list) and len(data) >= 2 and all(isinstance(r, dict) for r in data[:20])


# --------------------------------------------------------------------------
# Artifact analysis (chat-built dashboards and apps)
# --------------------------------------------------------------------------

CHART_LIBS = ["recharts", "chart.js", "chartjs", "plotly", "d3", "echarts", "highcharts",
              "victory", "nivo", "apexcharts", "vega", "observablehq/plot", "google.visualization", "mermaid"]
CHART_LIB_ALIASES = {"chartjs": "chart.js"}  # react-chartjs-2 matches "chartjs"; it's the same library
INPUT_SIGNALS = [r"<input\b", r"<select\b", r"<textarea\b", r"<form\b", r"onSubmit", r"type=[\"']checkbox",
                 r"contentEditable", r"localStorage", r"\.push\(", r"setRows\(|setItems\(|setData\("]


def _find_array_literals(src: str) -> list[tuple[int, int]]:
    """Return (start, end) spans of top-level-ish array literals that hold >=3 objects."""
    spans = []
    i, n = 0, len(src)
    while i < n:
        if src[i] == "[":
            depth, j, objs, in_str, quote = 0, i, 0, False, ""
            while j < n:
                c = src[j]
                if in_str:
                    if c == "\\":
                        j += 2
                        continue
                    if c == quote:
                        in_str = False
                elif c in "\"'`":
                    in_str, quote = True, c
                elif c in "[{":
                    depth += 1
                    if c == "{" and depth == 2:
                        objs += 1
                elif c in "]}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if objs >= 3 and j < n:
                spans.append((i, j + 1))
                i = j + 1
                continue
        i += 1
    return spans


_CSV_TEXT_RE = re.compile(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*`([^`]*)`")
_NUM_CELL_RE = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _num_cell(v: str) -> Any:
    v = v.strip()
    if not _NUM_CELL_RE.fullmatch(v):
        return v
    return int(v) if re.fullmatch(r"-?\d+", v) else float(v)


def csv_text_datasets(src: str) -> list[dict[str, Any]]:
    """Datasets pasted as CSV text in a template literal: const X = `a,1\nb,2\n…`.

    Column names come from a header row, else from a comment just above with as many names, else
    col_1…. A variable built from the text (const SALES = parse(SALES_CSV)) names the dataset,
    since that is what the charts use. Text that isn't clearly a table (3+ rows, equal cell
    counts, a numeric column, no ${}) is left alone."""
    out = []
    for m in _CSV_TEXT_RE.finditer(src):
        var, body = m.group(1), m.group(2)
        if "${" in body or "{" in body or re.match(r"\s*[Mm]\s*-?[\d.]", body):  # template, CSS, SVG path
            continue
        lines = [ln for ln in body.splitlines() if ln.strip()]
        cells = [r for r in csv.reader(lines, skipinitialspace=True) if r]
        width = len(cells[0]) if cells else 0
        if width < 2 or len(cells) < 3 or len(cells) != len(lines) or any(len(r) != width for r in cells):
            continue
        header = None
        if all(re.fullmatch(r"[A-Za-z_][\w .%$()/#-]*", c.strip()) for c in cells[0]):
            header = [c.strip() for c in cells[0]]
        data = cells[1:] if header else cells
        numeric = [i for i in range(width) if any(r[i].strip() for r in data)
                   and all(not r[i].strip() or _NUM_CELL_RE.fullmatch(r[i].strip()) for r in data)]
        if not numeric or len(data) < (2 if header else 3):
            continue
        if header is None:
            note = re.search(r"//\s*([^\n]+)\n\s*$", src[:m.start()])
            names = [c.strip() for c in note.group(1).split(",")] if note else []
            header = names if len(names) == width and all(names) else [f"col_{i + 1}" for i in range(width)]
        users = [u.group(1) for u in re.finditer(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([^;]*)", src)
                 if u.group(1) != var and re.search(r"(?<![\w$])" + re.escape(var) + r"(?![\w$])", u.group(2))]
        out.append({"name": users[0] if len(users) == 1 else var, "columns": header,
                    "numeric_columns": [header[i] for i in numeric],
                    "data": [{h: _num_cell(c) for h, c in zip(header, r)} for r in data],
                    "span": [m.start(2), m.end(2)], "lines": lines, "header_lines": len(cells) - len(data)})
    return out


_PAIR_RE = re.compile(r"""([A-Za-z_$][\w$]*|"[^"]+"|'[^']+')\s*:\s*"""
                      r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`[^`]*`|[^,{}]+)""")


def find_hardcoded_datasets(src: str) -> list[dict[str, Any]]:
    out = []
    for start, end in _find_array_literals(src):
        literal = src[start:end]
        prefix = src[max(0, start - 80):start]
        nm = re.search(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*$", prefix) or \
             re.search(r"\[\s*([A-Za-z_$][\w$]*)\s*(?:,\s*[A-Za-z_$][\w$]*\s*)?\]\s*=\s*(?:React\.)?useState\(\s*$", prefix) or \
             re.search(r"([A-Za-z_$][\w$]*)\s*[:=]\s*$", prefix)
        first = re.search(r"\{([^{}]*)\}", literal, flags=re.S)
        # Read key: value pairs with the value consumed, so a "12:30" or "a: 1" inside a string isn't a key.
        pairs = [(k.strip("\"'"), v.strip()) for k, v in _PAIR_RE.findall(first.group(1))] if first else []
        keys = [k for k, _ in pairs]
        rows = len(_split_top_objects(literal))
        numeric_cols = [k for k, v in pairs if re.match(r"-?\.?\d", v)]
        if not keys and not nm:  # e.g. an array of JSX or shorthand objects: nothing to map
            continue
        out.append({
            "name": nm.group(1) if nm else None,
            "rows": rows,
            "columns": keys,
            "numeric_columns": numeric_cols,
            "span": [start, end],
        })
    return out


def analyze_artifact(path: Path) -> dict[str, Any]:
    src = read_text(path)
    low = src.lower()
    framework = "html"
    if re.search(r"\buse(State|Effect|Memo)\b|from ['\"]react['\"]|import React", src):
        framework = "react"
    elif "<svg" in low and "<html" not in low:
        framework = "svg"
    chart_libs = {CHART_LIB_ALIASES.get(lib, lib) for lib in CHART_LIBS
                  if re.search(r"(?<![a-z0-9])" + re.escape(lib) + r"(?![a-z0-9])", low)}
    if path.suffix.lower() in (".mmd", ".mermaid"):
        framework = "mermaid"
        chart_libs.add("mermaid")
    chart_libs = sorted(chart_libs)
    input_hits = sum(len(re.findall(p, src)) for p in INPUT_SIGNALS)
    datasets = find_hardcoded_datasets(src) + [
        {"name": d["name"], "rows": len(d["data"]), "columns": d["columns"], "numeric_columns": d["numeric_columns"]}
        for d in csv_text_datasets(src)] + [
        {"name": name, "rows": len(rows), "columns": list(rows[0]) if rows else [],
         "numeric_columns": [k for k, v in (rows[0].items() if rows else []) if isinstance(v, (int, float))]}
        for name, rows in html_tables(src)]
    fetches = len(re.findall(r"\bfetch\(|axios\.|XMLHttpRequest|window\.claude|window\.openai", src))
    has_inputs = input_hits >= 2
    if has_inputs:
        kind = "artifact-app"
    elif chart_libs or "<svg" in low or datasets:
        kind = "artifact-dashboard"
    else:
        kind = "artifact-app"
    return {
        "framework": framework,
        "chart_libs": chart_libs,
        "input_signals": input_hits,
        "network_calls": fetches,
        "hardcoded_datasets": [{k: v for k, v in d.items() if k != "span"} for d in datasets],
        "charts": find_charts(src),
        "controls": find_controls(src),
        "html_tables": len(re.findall(r"<table\b", src, flags=re.I)),
        "bytes": len(src.encode("utf-8")),
        "kind": kind,
    }


RECHARTS_TYPES = ("Bar", "Line", "Area", "Pie", "Scatter", "Composed", "Radar", "Funnel")
RECHARTS_OPEN_RE = re.compile(r"<(" + "|".join(RECHARTS_TYPES) + r")Chart\b([^>]*)>")


def _recharts_blocks(src: str):
    """(type, attrs, inner) for each <XChart ...>...</XChart>. Close tags are found by position
    lookup, not a lazy regex, so many unclosed tags stay fast."""
    closes = {t: [m.start() for m in re.finditer("</" + t + "Chart>", src)] for t in RECHARTS_TYPES}
    pos = 0
    while True:
        m = RECHARTS_OPEN_RE.search(src, pos)
        if not m:
            return
        lst = closes[m.group(1)]
        i = bisect.bisect_left(lst, m.end())
        if i == len(lst):
            pos = m.end()
            continue
        yield m.group(1), m.group(2), src[m.end():lst[i]]
        pos = lst[i] + len(m.group(1)) + 8


def find_controls(src: str) -> list[str]:
    """React state the viewer changes (filters, toggles, sort): useState variables whose setter is
    passed to an on… handler."""
    out = []
    for var, setter in re.findall(r"\[\s*([A-Za-z_$][\w$]*)\s*,\s*([A-Za-z_$][\w$]*)\s*\]\s*=\s*(?:React\.)?useState\b", src):
        if re.search(r"\bon[A-Z]\w*=\{[^\n]*?(?<![\w$])" + re.escape(setter) + r"(?![\w$])", src):
            out.append(var)
    return out


def find_charts(src: str) -> list[dict[str, Any]]:
    """Best-effort chart inventory (Recharts JSX; chart.js/plotly by type only)."""
    charts = []
    for ctype, attrs, inner in _recharts_blocks(src):
        ctype = ctype.lower()
        # data sits on the chart tag, or on the series (<Pie data>, <Scatter data>)
        data = re.search(r"\bdata=\{([A-Za-z_$][\w$.]*)\}", attrs) or \
            re.search(r"<(?:Pie|Scatter|Line|Area|Bar|Radar)\b[^>]*?\bdata=\{([A-Za-z_$][\w$.]*)\}", inner)
        xaxis = re.search(r"<XAxis\b[^>]*dataKey=[\"']([^\"']+)", inner)
        yaxis = re.search(r"<YAxis\b[^>]*dataKey=[\"']([^\"']+)", inner)
        angle = re.search(r"<PolarAngleAxis\b[^>]*dataKey=[\"']([^\"']+)", inner)
        ys = re.findall(r"<(?:Bar|Line|Area|Scatter|Radar)\b[^>]*dataKey=[\"']([^\"']+)", inner)
        pie = re.findall(r"<Pie\b[^>]*dataKey=[\"']([^\"']+)[^>]*nameKey=[\"']([^\"']+)", inner)
        if ctype == "scatter":
            x = xaxis.group(1) if xaxis else None
            ys = ys or ([yaxis.group(1)] if yaxis else [])
        else:
            # vertical layouts keep the category on the Y axis; radar charts on the angle axis
            axis = xaxis or yaxis or angle
            x = axis.group(1) if axis else (pie[0][1] if pie else None)
        charts.append({"library": "recharts", "type": ctype, "data": data.group(1) if data else None,
                       "x": x, "y": ys or ([pie[0][0]] if pie else [])})
        if re.search(r"<(?:Bar|Line|Area|Scatter|Radar)\b[^>]*dataKey=\{\s*(?![\s\"'])", inner):
            charts[-1]["dynamic_series"] = True  # dataKey={t}: the series are chosen in code
    if "react-chartjs-2" in src:
        for m in re.finditer(r"<(Line|Bar|Pie|Doughnut|Scatter|Radar|Bubble|PolarArea)\b[^>]*\bdata=\{([A-Za-z_$][\w$.]*)\}", src):
            charts.append({"library": "chart.js", "type": m.group(1).lower(), "data": m.group(2), "x": None, "y": []})
    for t in re.findall(r"type:\s*['\"](bar|line|pie|doughnut|scatter|area|radar)['\"]", src):
        charts.append({"library": "chart.js-or-similar", "type": t, "data": None, "x": None, "y": []})
    return charts


def js_literal_rows(literal: str) -> list[dict[str, Any]]:
    """Parse a simple JS array-of-objects literal into Python rows (strings/numbers/bools only)."""
    rows = []
    for obj in re.findall(r"\{([^{}]*)\}", literal, flags=re.S):
        row = {}
        for k, v in re.findall(r"([A-Za-z_$][\w$]*|\"[^\"]+\"|'[^']+')\s*:\s*(\"[^\"]*\"|'[^']*'|-?[\d.]+(?:e-?\d+)?|true|false|null)", obj):
            k = k.strip("\"'")
            if v[0] in "\"'":
                row[k] = v[1:-1]
            elif v in ("true", "false"):
                row[k] = v == "true"
            elif v == "null":
                row[k] = None
            else:
                row[k] = float(v) if any(c in v for c in ".e") else int(v)
        if row:
            rows.append(row)
    return rows


def _cell(text: str) -> Any:
    t = re.sub(r"<[^>]+>", "", text).strip()
    try:
        return int(t) if re.fullmatch(r"-?\d+", t) else float(t) if re.fullmatch(r"-?\d*\.\d+", t) else t
    except ValueError:
        return t


def html_tables(src: str) -> list[tuple[str, list[dict[str, Any]]]]:
    """Static rows in plain HTML <table>s: (name, rows). Name is the table's id or table_<n>."""
    out = []
    for i, m in enumerate(re.finditer(r"<table\b([^>]*)>(.*?)</table>", src, flags=re.S | re.I), 1):
        attrs, body = m.group(1), m.group(2)
        heads = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<th\b[^>]*>(.*?)</th>", body, flags=re.S | re.I)]
        rows = []
        for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, flags=re.S | re.I):
            cells = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, flags=re.S | re.I)
            if cells and not any("{" in c for c in cells):  # {expr} cells are rendered, not static data
                keys = heads if len(heads) == len(cells) else [f"col_{j}" for j in range(1, len(cells) + 1)]
                rows.append({k: _cell(c) for k, c in zip(keys, cells)})
        if rows:
            tid = re.search(r"\bid=[\"']([^\"']+)", attrs)
            out.append((tid.group(1) if tid else f"table_{i}", rows))
    return out


def extract_datasets(src: str) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for i, d in enumerate(find_hardcoded_datasets(src), 1):
        start, end = d["span"]
        out[d["name"] or f"dataset_{i}"] = js_literal_rows(src[start:end])
    for d in csv_text_datasets(src):
        out.setdefault(d["name"], d["data"])
    for name, rows in html_tables(src):
        out.setdefault(name, rows)
    return out


def strip_hardcoded_data(src: str, keep_rows: int = 3) -> tuple[str, int]:
    """Truncate big embedded arrays to `keep_rows` sample objects. Returns (new_src, arrays_changed)."""
    changed = 0
    for d in reversed(csv_text_datasets(src)):
        keep = d["header_lines"] + keep_rows
        if len(d["lines"]) > keep:
            src = src[:d["span"][0]] + "\n" + "\n".join(d["lines"][:keep]) + "\n" + src[d["span"][1]:]
            changed += 1
    spans = [tuple(d["span"]) for d in find_hardcoded_datasets(src)]  # data only, never other arrays
    for start, end in reversed(spans):
        literal = src[start:end]
        objs = _split_top_objects(literal)
        if len(objs) <= keep_rows:
            continue
        sample = ",\n  ".join(objs[:keep_rows])
        note = f"/* sample only: {len(objs) - keep_rows} more rows removed — bind to the mapped warehouse table */"
        src = src[:start] + "[\n  " + sample + "\n  " + note + "\n]" + src[end:]
        changed += 1
    return src, changed


def _split_top_objects(literal: str) -> list[str]:
    objs, depth, cur, in_str, quote = [], 0, [], False, ""
    i = 1  # skip opening [
    while i < len(literal) - 1:
        c = literal[i]
        if in_str:
            cur.append(c)
            if c == "\\" and i + 1 < len(literal):
                cur.append(literal[i + 1])
                i += 2
                continue
            if c == quote:
                in_str = False
        else:
            if c in "\"'`":
                in_str, quote = True, c
            if c in "{[":
                depth += 1
            if depth >= 1:
                cur.append(c)
            if c in "}]":
                depth -= 1
                if depth == 0:
                    objs.append("".join(cur).strip())
                    cur = []
        i += 1
    return objs


# --------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------

@dataclass
class Asset:
    name: str
    type: str                     # agent | skill | knowledge | artifact-dashboard | artifact-app | tool | workflow | interop
    platform: str                 # chatgpt-enterprise | claude | microsoft-copilot | google-gemini | agent-skills | unknown
    kind: str                     # custom-gpt | skill | plugin-skill | declarative-agent | copilot-studio-agent | gem-skill | ...
    path: str
    instructions: str = ""
    description: str = ""
    conversation_starters: list[str] = field(default_factory=list)
    knowledge: list[dict[str, Any]] = field(default_factory=list)
    tools: list[dict[str, Any]] = field(default_factory=list)
    artifact: dict[str, Any] | None = None
    owner: str | None = None
    shared_with: list[str] = field(default_factory=list)
    source_id: str | None = None
    notes: list[str] = field(default_factory=list)
    skill_md_path: str | None = None
    sensitive: list[dict[str, Any]] = field(default_factory=list)
    extra_gaps: list[str] = field(default_factory=list)
    origin: str | None = None      # archive the asset was unpacked from, if any
    id_key: str | None = None      # "<archive>!<member path>" for unpacked assets, so ids don't follow --workdir

    def __post_init__(self):
        # Export configs are untrusted: a name or instructions may be a number, list or null.
        self.name = as_text(self.name) or "asset"
        self.instructions = as_text(self.instructions)
        self.description = as_text(self.description)
        self.owner = as_text(self.owner) or None
        self.source_id = as_text(self.source_id) or None

    def to_manifest(self) -> dict[str, Any]:
        text = "\n".join([self.instructions, self.description])
        intents = extract_tool_intents(text) if self.type in ("agent", "skill") else []
        target, fidelity, gaps = assess_target(self, intents)
        aid = slug(f"{self.platform}-{self.name}")
        digest = hashlib.sha1((self.id_key or self.path).encode()).hexdigest()[:6]
        return {
            "aam_version": AAM_VERSION,
            "asset": {
                "id": f"{aid}-{digest}",
                "name": self.name,
                "type": self.type,
                "source": {
                    "platform": self.platform,
                    "kind": self.kind,
                    "id": self.source_id,
                    "path": self.path,
                    "exported_at": date.today().isoformat(),
                    "owner": self.owner,
                    "archive": self.origin,
                },
            },
            "description": self.description,
            "instructions": {
                "text": self.instructions,
                "skill_md": self.skill_md_path,
                "chars": len(self.instructions),
                "tool_intents": intents,
                "vendor_references": vendor_references(self.instructions),
            },
            "conversation_starters": self.conversation_starters,
            "knowledge": self.knowledge,
            "tools": self.tools,
            "artifact": self.artifact,
            "data_dependencies": [],
            "governance": {
                "owner": self.owner,
                "shared_with": self.shared_with,
                "sensitive_findings": self.sensitive,
            },
            "targets": {
                "sigma": {
                    "kind": target,
                    "fidelity": fidelity,
                    "gaps": gaps,
                    "workbook_id": None,
                    "workbook_url": None,
                    "app_package": None,
                    "status": "planned",
                }
            },
            "validation": {"golden_prompts": [{"prompt": s, "expected": None} for s in self.conversation_starters],
                           "last_run": None, "result": None},
            "notes": self.notes,
        }


def assess_target(a: Asset, intents: list[dict[str, str]]) -> tuple[str, str, list[str]]:
    gaps: list[str] = []
    if a.type in ("agent", "skill"):
        target = "sigma-agent"
        fidelity = "direct"
        if not a.instructions.strip():
            fidelity = "manual"
            gaps.append("No instructions were found in the export; capture them manually.")
        for t in a.tools:
            if t.get("status") == "gap":
                gaps.append(f"Tool '{t.get('name')}' ({t.get('protocol')}) does not migrate: {t.get('reason', 'rebuild required')}.")
                fidelity = "partial"
            elif t.get("protocol") == "mcp":
                gaps.append(f"MCP server '{t.get('name')}' must be registered as a Sigma MCP connector by an admin, then attached to the agent.")
                fidelity = "partial" if fidelity == "direct" else fidelity  # needs a connector first
            elif t.get("status") == "review":
                gaps.append(f"Tool '{t.get('name')}' needs mapping: {t.get('reason') or 'choose a Sigma equivalent'}.")
                fidelity = "partial" if fidelity == "direct" else fidelity  # tool remapping
        for g in a.extra_gaps:
            gaps.append(g)
            fidelity = "partial" if fidelity == "direct" else fidelity
        tool_names = " ".join(str(t.get("name", "")) for t in a.tools).lower()
        # a built-in tool with its own gap line already says this; don't repeat it for the instructions
        covered = {{"web_browsing": "web_search", "websearch": "web_search", "graphicart": "image_generation"}
                   .get(str(t.get("name")).lower(), str(t.get("name")).lower())
                   for t in a.tools if t.get("status") == "gap" and t.get("protocol") == "builtin"}
        for i in intents:
            if i.get("negated") or i["intent"] in covered:
                continue
            if i["intent"].startswith("connector:"):
                svc = i["intent"].split(":", 1)[1]
                if svc not in tool_names:  # an attached MCP tool already has its own gap line
                    gaps.append(f"Instructions use {svc.title()}, which no tool in the export provides: attach a Sigma "
                                "MCP connector for it, or rewrite the instructions without it.")
                    fidelity = "partial" if fidelity == "direct" else fidelity
            elif i["status"] == "gap":
                gaps.append(f"Instruction relies on '{i['intent']}', which Sigma agents do not have ({i['sigma_target']}).")
                fidelity = "partial" if fidelity == "direct" else fidelity
        for k in a.knowledge:
            if k["class"] == "structured":
                gaps.append(f"Knowledge file '{k['file']}' is tabular: load it into the warehouse, then add it as an agent data source.")
                fidelity = "partial" if fidelity == "direct" else fidelity
            elif k["class"] == "unstructured" and k["target"] != "inline":
                gaps.append(f"Knowledge file '{k['file']}' needs a search service (or an MCP doc-store connector) to be retrievable.")
                fidelity = "partial" if fidelity == "direct" else fidelity
            elif k["class"] == "code":
                gaps.append(f"Script '{k['file']}' cannot run inside a Sigma agent; re-express as formulas, an action, or a warehouse agent.")
                fidelity = "partial" if fidelity == "direct" else fidelity
            elif k["class"] == "unknown":
                gaps.append(f"File '{k['file']}' is of a type this reader doesn't classify; decide whether the agent needs it.")
                fidelity = "partial" if fidelity == "direct" else fidelity
        return target, fidelity, gaps
    if a.type == "artifact-dashboard":
        ds = (a.artifact or {}).get("hardcoded_datasets", [])
        if ds:
            gaps.append(f"{len(ds)} hardcoded dataset(s) found; map each to a warehouse table or label the chart as a snapshot.")
        art = a.artifact or {}
        dyn = [str(c.get("data")) for c in art.get("charts", []) if c.get("dynamic_series")]
        if dyn:
            gaps.append(f"{len(dyn)} chart(s) build their series in code (data: {', '.join(dyn)}); a chart inside a loop "
                        "may also be drawn several times. Read the source and declare them in the mapping's \"charts\".")
        if art.get("html_tables") and not any(str(d.get("name", "")).startswith("table_") for d in ds):
            gaps.append(f"{art['html_tables']} table(s) filled by code; declare them in the mapping's \"tables\".")
        if art.get("controls"):
            gaps.append(f"The viewer can change {', '.join(art['controls'])}; add a Sigma control for each filter or toggle "
                        "that matters.")
        if art.get("charts") or ds:
            gaps.append("KPI tiles and text computed in code are not listed here; check the source for them.")
        return "sigma-workbook", "partial", gaps
    if a.type == "artifact-app":
        gaps.append("App UI code does not translate; package source + data mapping + prompt for the app builder (or rebuild as a Sigma data app).")
        if (a.artifact or {}).get("network_calls"):
            gaps.append("App makes network/model calls; those integrations must be re-created as Sigma actions or MCP connectors.")
        return "app-package", "assisted", gaps
    if a.type == "tool":
        t = a.tools[0] if a.tools else {}
        if t.get("status") == "gap":
            gaps.append(f"MCP server '{t.get('name')}' does not migrate as-is: {t.get('reason') or 'rebuild required'}.")
            return "sigma-mcp-connector", "manual", gaps
        return "sigma-mcp-connector", "direct" if t.get("protocol") == "mcp" else "manual", gaps
    if a.type == "workflow":
        gaps.append("Workflow logic maps only partly to Sigma automated actions (schedule + call agent).")
        return "sigma-automated-action", "manual", gaps
    if a.type == "interop":
        gaps.append("A2A card describes an endpoint, not the agent's logic; interoperate rather than migrate.")
        return "none", "n/a", gaps
    if a.type == "knowledge":
        return "warehouse-or-search-service", "partial", gaps
    return "review", "manual", ["Unrecognized asset; review manually."]


# --------------------------------------------------------------------------
# Readers
# --------------------------------------------------------------------------

def _real_file(p: Path) -> bool:
    """A regular file that is not a symlink (links can point outside the export)."""
    return p.is_file() and not p.is_symlink()


def _knowledge_from_dir(root: Path, exclude: set[Path]) -> list[dict[str, Any]]:
    items = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink() and p not in exclude and not p.name.startswith(".") \
                and "__MACOSX" not in p.parts:
            items.append(classify_knowledge(p, str(p.relative_to(root))))
    return items


def read_skill_dir(d: Path, platform: str = "agent-skills", kind: str = "skill", owner: str | None = None) -> Asset:
    skill_md = d / "SKILL.md"
    text = "" if skill_md.is_symlink() else read_text(skill_md)
    meta, body = parse_frontmatter(text)
    name = meta.get("name") or d.name
    a = Asset(name=name, type="skill", platform=platform, kind=kind, path=str(d),
              instructions=body.strip(), description=meta.get("description", ""), owner=owner,
              skill_md_path=str(skill_md))
    a.knowledge = _knowledge_from_dir(d, {skill_md})
    a.sensitive = scan_sensitive(text)
    if not meta:
        a.notes.append("SKILL.md has no frontmatter; name taken from folder.")
    if meta.get("allowed-tools"):
        a.notes.append(f"Frontmatter allowed-tools: {meta['allowed-tools']} (pre-approved tools have no Sigma equivalent; "
                       "the agent only queries its data sources and attached tools).")
    if meta.get("compatibility"):
        a.notes.append(f"Frontmatter compatibility: {meta['compatibility']}")
    return a


def _mcp_tools(plugin_dir: Path) -> list[dict[str, Any]]:
    tools = []
    for cand in [plugin_dir / ".mcp.json", plugin_dir / "mcp.json"]:
        if _real_file(cand):
            try:
                data = json.loads(read_text(cand))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            servers = data.get("mcpServers", data)
            if isinstance(servers, dict):
                for name, cfg in servers.items():
                    if not isinstance(cfg, dict):
                        continue
                    url = cfg.get("url")
                    tools.append({
                        "name": name, "protocol": "mcp",
                        "url": url,
                        "transport": cfg.get("type") or ("stdio" if cfg.get("command") else "http"),
                        "auth": "oauth-or-headers (never exported)",
                        "status": "gap" if cfg.get("command") and not url else "review",
                        "reason": "local stdio server; Sigma connectors need a remote MCP URL" if cfg.get("command") and not url else None,
                        "sigma_target": "Sigma MCP connector",
                    })
    return tools


def read_plugin_dir(d: Path) -> list[Asset]:
    manifest = None
    platform = "agent-skills"
    for rel, plat in [(".claude-plugin/plugin.json", "claude"), (".codex-plugin/plugin.json", "chatgpt-enterprise"),
                      ("plugin.json", "agent-skills")]:
        if _real_file(d / rel):
            try:
                manifest = json.loads(read_text(d / rel))
            except Exception:
                manifest = {}
            if not isinstance(manifest, dict):
                manifest = {}
            platform = plat
            break
    tools = _mcp_tools(d)
    extras = []  # plugin parts that are not skills: named, so they're not silently dropped
    for sub, what in (("commands", "slash command"), ("agents", "subagent")):
        names = sorted(p.stem for p in (d / sub).glob("*.md")) if (d / sub).is_dir() else []
        if names:
            extras.append(f"Plugin {what}(s) not migrated (no Sigma equivalent): {', '.join(names)}.")
    if (d / "hooks").is_dir() or (d / "hooks.json").exists():
        extras.append("Plugin hooks not migrated (no Sigma equivalent).")
    assets = []
    for skill_md in sorted(d.rglob("SKILL.md")):
        a = read_skill_dir(skill_md.parent, platform=platform, kind="plugin-skill",
                           owner=((manifest or {}).get("author") or {}).get("name") if isinstance((manifest or {}).get("author"), dict) else None)
        a.tools = list(tools)
        a.notes.append(f"From plugin '{(manifest or {}).get('name', d.name)}'.")
        a.notes.extend(extras)
        assets.append(a)
    if tools and not assets:
        for t in tools:
            assets.append(Asset(name=t["name"], type="tool", platform=platform, kind="mcp-server", path=str(d), tools=[t]))
    return assets


def _first(d: dict, *keys, default=None):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


def read_custom_gpt(data: dict, path: Path, bundle_dir: Path | None) -> Asset:
    """Custom GPT config (Compliance API GPT object, builder export, or hand capture).

    Field names vary by export path, so lookups are tolerant. The Compliance API
    nests the editable config; we search a few known containers.
    """
    cfg = data
    for k in ("gizmo", "config", "latest_config", "configuration"):
        if isinstance(data.get(k), dict):
            cfg = {**data, **data[k]}
    name = _first(cfg, "name", "display_name", "title", default=path.stem)
    instr = _first(cfg, "instructions", "prompt", "system_prompt", default="")
    starters = _first(cfg, "conversation_starters", "prompt_starters", "starters", default=[]) or []
    starters = [s if isinstance(s, str) else as_text(s.get("text") or s.get("title")) for s in
                (starters if isinstance(starters, list) else []) if isinstance(s, (str, dict))]
    a = Asset(name=name, type="agent", platform="chatgpt-enterprise", kind="custom-gpt", path=str(path),
              instructions=instr, description=_first(cfg, "description", default=""),
              conversation_starters=[s for s in starters if s],
              owner=_first(cfg, "owner", "owner_email", "author", default=None),
              source_id=_first(cfg, "id", "gizmo_id", default=None))
    shared = _first(cfg, "shared_with", "recipients", "sharing", default=[])
    if isinstance(shared, list):
        a.shared_with = [s if isinstance(s, str) else as_text(s.get("email") or s.get("name") or s)
                         for s in shared if isinstance(s, str) or (isinstance(s, dict) and s)]
    elif isinstance(shared, str) and shared:
        a.shared_with = [shared]  # a scope such as "workspace" or "link"
    for f in _first(cfg, "files", "knowledge_files", default=[]) or []:
        if not isinstance(f, (str, dict)):
            continue
        fname = f if isinstance(f, str) else as_text(f.get("name") or f.get("filename") or f.get("id"))
        if not fname:
            continue
        p = (bundle_dir / fname) if bundle_dir and fname else Path(str(fname))
        item = classify_knowledge(p, str(fname))
        if not p.exists():
            item["note"] = "listed in config; file content not in export — download it separately"
        a.knowledge.append(item)
    for t in _first(cfg, "tools", "capabilities", default=[]) or []:
        if not isinstance(t, (str, dict)):
            continue
        tname = t if isinstance(t, str) else (t.get("type") or t.get("name"))
        if not tname:
            continue
        low = str(tname).lower()
        if low in ("browser", "web_browsing", "web", "web_search"):
            a.tools.append({"name": "web_browsing", "protocol": "builtin", "status": "gap",
                            "reason": "no built-in web search in Sigma agents"})
        elif low in ("python", "code_interpreter", "data_analysis"):
            a.tools.append({"name": "code_interpreter", "protocol": "builtin", "status": "review",
                            "reason": "use Sigma formulas, Python elements, or a warehouse agent"})
        elif low in ("dalle", "image_gen", "image_generation"):
            a.tools.append({"name": "image_generation", "protocol": "builtin", "status": "gap",
                            "reason": "no image generation in Sigma agents"})
    spec_files = set()
    for act in _first(cfg, "actions", "custom_actions", default=[]) or []:
        if not isinstance(act, (str, dict)):
            continue
        aname = act if isinstance(act, str) else as_text(act.get("name") or act.get("title") or act.get("domain") or "action")
        tool = {"name": aname, "protocol": "openapi", "status": "gap",
                "reason": "GPT custom actions do not transfer; rebuild as an MCP connector or Sigma API action",
                "sigma_target": "MCP connector / Call API action"}
        if isinstance(act, dict):
            auth = act.get("authentication") or act.get("auth")
            if isinstance(auth, dict):
                tool["auth"] = auth.get("type") or "unknown"
                if auth.get("scope"):
                    tool["auth_scopes"] = auth["scope"]
            elif isinstance(auth, str):
                tool["auth"] = auth
            spec = act.get("openapi_spec") or act.get("schema_file") or act.get("openapi")
            if isinstance(spec, str) and "\n" not in spec:
                tool["openapi_spec"] = spec
                spec_files.add(spec)
            if act.get("domain"):
                tool["domain"] = act["domain"]
        a.tools.append(tool)
    if bundle_dir:
        listed = {k["file"] for k in a.knowledge} | spec_files
        for extra in _knowledge_from_dir(bundle_dir, {path}):
            if extra["file"] not in listed:
                a.knowledge.append(extra)
    a.sensitive = scan_sensitive(a.instructions)
    return a


def _exists(p: Path) -> bool:
    try:
        return p.exists()
    except (OSError, ValueError):
        return False


def _inside(base: Path, rel: str) -> Path | None:
    """The file rel under base, or None if it escapes base, is a link, or isn't a file."""
    try:
        p = base / rel
        r = p.resolve()
        b = base.resolve()
        if p.is_symlink() or not r.is_file() or b not in r.parents:
            return None
    except (OSError, ValueError):  # name too long, NUL in name, ...
        return None
    return r


def read_declarative_agent(data: dict, path: Path, bundle_dir: Path | None) -> Asset:
    starters = [as_text(s.get("text") or s.get("title")) for s in (data.get("conversation_starters") or [])
                if isinstance(s, dict)]
    a = Asset(name=data.get("name", path.stem), type="agent", platform="microsoft-copilot", kind="declarative-agent",
              path=str(path), instructions=data.get("instructions", "") or "",
              description=data.get("description", ""), conversation_starters=[s for s in starters if s])
    if isinstance(a.instructions, str) and a.instructions.startswith("$[file("):
        ref = re.search(r"\$\[file\(['\"]?([^'\")]+)", a.instructions)
        target = _inside(bundle_dir, ref.group(1)) if ref and bundle_dir else None
        if target is not None:
            a.instructions = read_text(target)
            a.notes.append(f"Instructions loaded from {ref.group(1)}.")
        elif ref and bundle_dir and _exists(bundle_dir / ref.group(1)):
            a.instructions = ""
            a.notes.append("Instructions reference a file outside the export (or a link); not read.")
        else:
            a.instructions = ""
            a.notes.append("Instructions reference an external file that is not in the export.")
    for cap in data.get("capabilities", []) or []:
        nm = cap.get("name") if isinstance(cap, dict) else str(cap)
        scope = {k: v for k, v in cap.items() if k != "name"} if isinstance(cap, dict) else {}
        if nm == "EmbeddedKnowledge":
            files = scope.get("files") or []
            for f in (files if isinstance(files, list) else [files]):
                fname = as_text(f.get("file") if isinstance(f, dict) else f)
                if fname:
                    p = _inside(bundle_dir, fname) if bundle_dir else None
                    item = classify_knowledge(p or Path(fname), fname)
                    if p is None:
                        item["note"] = "embedded knowledge file listed in the manifest; not in the export"
                    a.knowledge.append(item)
            t = {"name": nm, "protocol": "m365-knowledge", "status": "review",
                 "reason": "embedded files are listed under knowledge; load or index them for Sigma"}
        elif nm in ("WebSearch",):
            t = {"name": nm, "protocol": "builtin", "status": "gap", "reason": "no built-in web search in Sigma agents"}
        elif nm in ("OneDriveAndSharePoint", "GraphConnectors", "Email", "TeamsMessages", "Meetings", "People", "Dataverse"):
            t = {"name": nm, "protocol": "m365-knowledge", "status": "review",
                 "reason": "knowledge is a pointer to M365 content; route through an M365/SharePoint MCP connector",
                 "sigma_target": "MCP connector"}
        elif nm in ("CodeInterpreter",):
            t = {"name": nm, "protocol": "builtin", "status": "review", "reason": "use Sigma formulas or a warehouse agent"}
        elif nm in ("GraphicArt",):
            t = {"name": nm, "protocol": "builtin", "status": "gap", "reason": "no image generation in Sigma agents"}
        elif nm in ("EmailActions", "MeetingActions"):
            t = {"name": nm, "protocol": "builtin", "status": "gap",
                 "reason": "acts in the user's M365 mailbox or calendar; rebuild as an MCP connector or Sigma action"}
        elif nm in ("ScenarioModels",):
            t = {"name": nm, "protocol": "builtin", "status": "review",
                 "reason": "custom task-specific models; Sigma agents use the org's configured model, so check "
                           "whether the answers depended on it"}
        elif nm in ("Fabric",):
            t = {"name": nm, "protocol": "builtin", "status": "review",
                 "reason": "Fabric data agents; point a Sigma agent at the same warehouse tables"}
        elif nm:
            t = {"name": nm, "protocol": "builtin", "status": "review",
                 "reason": "capability not recognized by this reader; check what it does and pick a Sigma equivalent"}
        else:
            continue
        if scope:
            t["scope"] = scope  # sites, items_by_url, connection_id, folders, tables: what to route
        a.tools.append(t)
    for key in ("behavior_overrides", "disclaimer", "editorial_answers", "worker_agents", "user_overrides",
                "sensitivity_label"):
        if data.get(key):
            a.notes.append(f"Agent setting '{key}' does not migrate: {json.dumps(data[key], sort_keys=True)[:300]}")
    for act in data.get("actions", []) or []:
        if isinstance(act, str):
            act = {"id": act}
        if not isinstance(act, dict):
            continue
        a.tools.append({"name": as_text(act.get("id", "action")), "protocol": "openapi-plugin", "status": "gap",
                        "reason": "Copilot API plugin; rebuild as an MCP connector or Sigma API action",
                        "file": act.get("file")})
    for sk in data.get("agent_skills", []) or []:
        a.notes.append(f"References Agent Skill folder: {sk if isinstance(sk, str) else sk.get('path') or sk}")
    a.sensitive = scan_sensitive(a.instructions)
    return a


STUDIO_AGENT_FILES = ("agent.mcs.yaml", "agent.mcs.yml")


def _yaml_files(d: Path) -> list[Path]:
    return sorted(list(d.glob("*.yaml")) + list(d.glob("*.yml"))) if d.is_dir() else []


def _settings_instructions(text: str) -> str:
    """Instructions held in settings.mcs.yml: configuration.agentSettings.instructions.segments[].value."""
    seg = text.find("segments:")
    if seg == -1:
        return ""
    parts = []
    for m in re.finditer(r"^(\s*)(?:- )?(?:kind: \w+\s*\n\s*)?value:\s*[|>][-+]?\s*\n((?:\1\s+.*\n?|\s*\n)+)",
                         text[seg:], flags=re.M):
        parts.append(re.sub(r"^[ \t]+", "", m.group(2), flags=re.M).strip())
    return "\n\n".join(p for p in parts if p)


def read_copilot_studio(path: Path) -> Asset:
    """A Copilot Studio agent cloned with the VS Code extension: agent.mcs.yaml/.yml, or only
    settings.mcs.yml when the instructions live in configuration.agentSettings."""
    text = read_text(path)
    y = load_yaml_loose(text)
    instr = y.get("instructions") or ""
    if not isinstance(instr, str):
        instr = ""
    if not instr:
        m = re.search(r"^\s*instructions:\s*[|>][-+]?\s*\n((?:\s{2,}.*\n?)+)", text, flags=re.M)
        instr = re.sub(r"^[ \t]+", "", m.group(1), flags=re.M) if m else ""
    if not instr and path.name.startswith("settings."):
        instr = _settings_instructions(text)
    root = path.parent
    a = Asset(name=y.get("displayName") or y.get("name") or root.name, type="agent", platform="microsoft-copilot",
              kind="copilot-studio-agent", path=str(path), instructions=instr,
              description=y.get("description", "") if isinstance(y.get("description", ""), str) else "")
    topics = _yaml_files(root / "topics")
    actions = [p for p in (root / "actions").glob("*") if p.is_file()] if (root / "actions").exists() else []
    if topics:
        a.extra_gaps.append(f"{len(topics)} topic(s) are Copilot-specific dialog logic; redesign manually (not migrated).")
    for act in actions:
        a.tools.append({"name": act.name.split(".")[0], "protocol": "power-platform", "status": "gap",
                        "reason": "connector/flow action; auth and connection references must be rebuilt"})
    kdirs = [d for d in (root / "knowledge", root / "capabilities" / "knowledge") if d.exists()]
    for kdir in kdirs:
        for item in _knowledge_from_dir(kdir, set()):
            kp = kdir / item["file"]
            if kp.name.endswith((".mcs.yml", ".mcs.yaml")):
                ktext = read_text(kp)
                src = re.search(r"^\s*kind:\s*(\w+Source)\b", ktext, flags=re.M)
                comp = re.search(r"componentName:\s*(.+)", ktext)
                kname = (comp.group(1).strip() if comp else kp.name.split(".")[0])
                kind = src.group(1) if src else "KnowledgeSource"
                if "SharePoint" in kind or "OneDrive" in kind:
                    a.tools.append({"name": kname, "protocol": "m365-knowledge", "status": "review",
                                    "reason": f"{kind}: knowledge is a pointer to SharePoint content; route through an "
                                              "M365/SharePoint MCP connector", "sigma_target": "MCP connector"})
                elif "Website" in kind or "PublicSite" in kind:
                    a.tools.append({"name": kname, "protocol": "builtin", "status": "gap",
                                    "reason": f"{kind}: no built-in web search in Sigma agents"})
                else:
                    a.tools.append({"name": kname, "protocol": "m365-knowledge", "status": "review",
                                    "reason": f"{kind}: knowledge source pointer; find a Sigma equivalent"})
            else:
                a.knowledge.append(item)
    if not kdirs:
        a.notes.append("No knowledge/ folder in export; Copilot Studio knowledge export is unreliable — fetch files separately.")
    a.sensitive = scan_sensitive(a.instructions)
    return a


def read_solution_export(root: Path) -> list[Asset]:
    """A Power Platform solution export: botcomponents/<bot>.gpt.default/data holds the agent's
    instructions (YAML); <bot>.topic.* are topics and <bot>.action.* are actions."""
    comps = root / "botcomponents"
    assets = []
    for gpt in sorted(comps.glob("*.gpt.default")):
        bot = gpt.name[: -len(".gpt.default")]
        text = read_text(gpt / "data") if _real_file(gpt / "data") else ""
        y = load_yaml_loose(text)
        xml = read_text(gpt / "botcomponent.xml")
        xname = re.search(r"<name>([^<]+)</name>", xml)
        xdesc = re.search(r"<description>([^<]+)</description>", xml)
        instr = y.get("instructions") if isinstance(y.get("instructions"), str) else ""
        a = Asset(name=y.get("displayName") or (xname.group(1) if xname else bot), type="agent",
                  platform="microsoft-copilot", kind="copilot-studio-agent", path=str(gpt / "data"),
                  instructions=(instr or "").strip(), description=xdesc.group(1) if xdesc else "")
        topics = sorted(comps.glob(bot + ".topic.*"))
        if topics:
            a.extra_gaps.append(f"{len(topics)} topic(s) are Copilot-specific dialog logic; redesign manually (not migrated).")
        for act in sorted(comps.glob(bot + ".action.*")):
            an = re.search(r"<name>([^<]+)</name>", read_text(act / "botcomponent.xml"))
            a.tools.append({"name": an.group(1) if an else act.name.split(".action.", 1)[-1], "protocol": "power-platform",
                            "status": "gap", "reason": "connector/flow action; auth and connection references must be rebuilt"})
        a.notes.append("Read from a Power Platform solution export (botcomponents/).")
        a.sensitive = scan_sensitive(a.instructions)
        assets.append(a)
    return assets


def _snake_keys(obj: Any) -> Any:
    """camelCase keys -> snake_case, recursively (the REST JSON form of a data agent)."""
    if isinstance(obj, dict):
        return {re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", k).lower() if isinstance(k, str) else k: _snake_keys(v)
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_snake_keys(v) for v in obj]
    return obj


def read_gemini_data_agent(data: dict, path: Path) -> Asset:
    data = _snake_keys(data)
    daa = data.get("data_analytics_agent")
    ctx = data.get("published_context") or (daa.get("published_context") if isinstance(daa, dict) else None) or data
    if not isinstance(ctx, dict):
        ctx = {}
    instr = ctx.get("system_instruction") or ""
    refs = ctx.get("datasource_references") if isinstance(ctx.get("datasource_references"), dict) else {}
    tables = []
    bq = refs.get("bq") if isinstance(refs.get("bq"), dict) else {}
    for src in bq.get("table_references", []) or []:
        if not isinstance(src, dict):
            continue
        tables.append(".".join(x for x in [src.get("project_id"), src.get("dataset_id"), src.get("table_id")] if x))
    a = Asset(name=as_text(data.get("display_name") or data.get("name") or path.stem).split("/")[-1], type="agent",
              platform="google-gemini", kind="bigquery-data-agent", path=str(path), instructions=instr,
              description=data.get("description", ""))
    if tables:
        a.notes.append("BigQuery tables referenced: " + ", ".join(tables))
    for kind, label in (("looker", "Looker explore"), ("studio", "Looker Studio data source")):
        if refs.get(kind):
            a.extra_gaps.append(f"{label} source(s) {json.dumps(refs[kind], sort_keys=True)[:300]}: Sigma can't query "
                                "them; point the agent at the warehouse tables behind them.")
    other = sorted(k for k in refs if k not in ("bq", "looker", "studio"))
    if other:
        a.extra_gaps.append(f"Data source type(s) {', '.join(other)} not recognized; map them to warehouse tables.")
    opts = ctx.get("options") if isinstance(ctx.get("options"), dict) else {}
    analysis = opts.get("analysis") if isinstance(opts.get("analysis"), dict) else {}
    if isinstance(analysis.get("python"), dict) and analysis["python"].get("enabled"):
        a.tools.append({"name": "python_analysis", "protocol": "builtin", "status": "review",
                        "reason": "advanced Python analysis; use Sigma formulas, Python elements or a warehouse agent"})
    a.sensitive = scan_sensitive(a.instructions)
    return a


def detect_json(data: Any, path: Path) -> str:
    if not isinstance(data, dict):
        return "unknown"
    schema = str(data.get("$schema", "")).lower()
    if "declarative-agent" in schema or ("capabilities" in data and "instructions" in data and "conversation_starters" in data and "gizmo" not in data):
        return "declarative-agent"
    # Required fields only (Agents Toolkit template, schema reference example): version "v1.x".
    if re.match(r"^v1\.\d+$", str(data.get("version", ""))) and "instructions" in data and "gizmo" not in data:
        return "declarative-agent"
    if "gizmo" in data or "prompt_starters" in data or str(data.get("id", "")).startswith("g-") or \
            ("instructions" in data and any(k in data for k in ("conversation_starters", "files", "actions", "custom_actions"))):
        return "custom-gpt"
    if any(k in data for k in ("published_context", "data_analytics_agent", "publishedContext", "dataAnalyticsAgent")):
        return "gemini-data-agent"
    if "skills" in data and ("url" in data) and ("protocolVersion" in data or "capabilities" in data):
        return "a2a-card"
    if "instructions" in data:
        return "custom-gpt"
    return "unknown"


ARTIFACT_EXT = {".jsx", ".tsx", ".html", ".htm", ".js", ".svg", ".vue", ".mmd", ".mermaid"}


ZIP_MAX_BYTES = 200 * 1024 * 1024
CONFIG_MAX_BYTES = 20 * 1024 * 1024  # agent config JSON; read_text's default 2 MB cut off long instructions
ZIP_MAX_MEMBERS = 5000
ZIP_MAX_DEPTH = 3


def _unreadable(path: Path, why: str) -> list[Asset]:
    return [Asset(name=path.stem, type="knowledge", platform="unknown", kind="file", path=str(path),
                  notes=[f"Not read: {why}"])]


def read_any(path: Path, workdir: Path, _depth: int = 0, _budget: dict | None = None) -> list[Asset]:
    """Read one file or folder and return every asset found in it.

    _budget counts bytes and members unpacked by one top-level archive and every archive nested
    in it, so nesting can't multiply the zip limits. Sibling archives in an export each get
    their own budget."""
    budget = _budget if (_budget is not None and _depth > 0) else {"bytes": 0, "members": 0}
    path = path.resolve()
    if path.is_file() and path.suffix.lower() == ".zip":
        if _depth >= ZIP_MAX_DEPTH:
            return []
        dest = workdir / ("unzipped-" + slug(path.stem) + "-" + hashlib.sha1(str(path).encode()).hexdigest()[:8])
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        dest_r = dest.resolve()
        skipped: list[str] = []
        try:
            with zipfile.ZipFile(path) as zf:
                members = zf.infolist()
                size = sum(m.file_size for m in members)
                if len(members) > ZIP_MAX_MEMBERS or size > ZIP_MAX_BYTES:
                    raise SystemExit(f"{path.name}: more than {ZIP_MAX_MEMBERS} files or "
                                     f"{ZIP_MAX_BYTES // (1024 * 1024)} MB unpacked; not reading it.")
                if budget["members"] + len(members) > ZIP_MAX_MEMBERS or budget["bytes"] + size > ZIP_MAX_BYTES:
                    raise SystemExit(f"{path.name}: nested archives would unpack more than {ZIP_MAX_MEMBERS} files or "
                                     f"{ZIP_MAX_BYTES // (1024 * 1024)} MB in total; not reading it.")
                budget["members"] += len(members)
                budget["bytes"] += size
                for m in members:
                    try:
                        target = (dest / m.filename).resolve()
                        if dest_r not in target.parents:
                            continue  # zip-slip guard
                        if m.is_dir():
                            target.mkdir(parents=True, exist_ok=True)
                        else:
                            target.parent.mkdir(parents=True, exist_ok=True)
                            with zf.open(m) as src, open(target, "wb") as out:
                                shutil.copyfileobj(src, out)
                    except (zipfile.BadZipFile, zlib.error, RuntimeError, OSError, EOFError, ValueError) as e:
                        skipped.append(f"{m.filename[:80]} ({type(e).__name__})")
        except (zipfile.BadZipFile, zlib.error, OSError, EOFError, ValueError) as e:
            return _unreadable(path, f"not a readable zip archive ({type(e).__name__}).")
        found = read_any(dest, workdir, _depth + 1, budget)
        prefix = str(dest_r) + os.sep
        for a in found:
            inner = a.id_key or a.path
            if inner.startswith(prefix):  # name the asset by archive + member, not the scratch folder
                a.id_key = str(path) + "!" + inner[len(prefix):].replace(os.sep, "/")
            a.notes.append(f"Unpacked from {path.name}.")
            if skipped:
                a.notes.append(f"{len(skipped)} archive member(s) could not be unpacked: {'; '.join(skipped[:5])}.")
            a.origin = str(path)  # the outermost archive: the file the user actually has
        if skipped and not found:
            return _unreadable(path, f"{len(skipped)} archive member(s) could not be unpacked: {'; '.join(skipped[:5])}.")
        return found

    if path.is_dir():
        if any(_real_file(path / p) for p in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".mcp.json")):
            return read_plugin_dir(path)
        if (path / "SKILL.md").exists():
            return [read_skill_dir(path)]
        if _real_file(path / "solution.xml") and any((path / "botcomponents").glob("*.gpt.default")):
            return read_solution_export(path)
        for agent_file in STUDIO_AGENT_FILES:
            if _real_file(path / agent_file):
                return [read_copilot_studio(path / agent_file)]
        if _real_file(path / "settings.mcs.yml") and "agentSettings" in read_text(path / "settings.mcs.yml"):
            return [read_copilot_studio(path / "settings.mcs.yml")]
        # A folder with exactly one agent JSON = a bundle (config + knowledge files)
        jsons = [p for p in sorted(path.glob("*.json")) if _real_file(p)]
        agent_jsons = []
        for j in jsons:
            try:
                kind = detect_json(json.loads(read_text(j, CONFIG_MAX_BYTES)), j)
            except Exception:
                kind = "unknown"
            if kind in ("custom-gpt", "declarative-agent"):
                agent_jsons.append((j, kind))
        if len(agent_jsons) == 1 and not any(p.is_dir() and (p / "SKILL.md").exists() for p in path.iterdir()):
            j, kind = agent_jsons[0]
            data = json.loads(read_text(j, CONFIG_MAX_BYTES))
            if kind == "custom-gpt":
                return [read_custom_gpt(data, j, path)]
            a = read_declarative_agent(data, j, path)
            return [a]
        out: list[Asset] = []
        for child in sorted(path.iterdir()):
            if child.name.startswith(".") or child.name == "__MACOSX" or child.is_symlink():
                continue
            out.extend(read_any(child, workdir, _depth, budget))
        return out

    if not path.is_file():
        return []
    ext = path.suffix.lower()
    if path.name == "SKILL.md":
        return [read_skill_dir(path.parent)]
    if path.name in STUDIO_AGENT_FILES:
        return [read_copilot_studio(path)]
    if ext == ".json":
        try:
            data = json.loads(read_text(path, CONFIG_MAX_BYTES))
        except Exception:
            a = Asset(name=path.stem, type="knowledge", platform="unknown", kind="file", path=str(path),
                      knowledge=[classify_knowledge(path, path.name)])
            if path.stat().st_size >= CONFIG_MAX_BYTES:
                a.notes.append(f"Larger than {CONFIG_MAX_BYTES // (1024 * 1024)} MB; not read as an agent config. "
                               "If it is one, check it by hand.")
            return [a]
        kind = detect_json(data, path)
        if kind == "custom-gpt":
            return [read_custom_gpt(data, path, None)]
        if kind == "declarative-agent":
            return [read_declarative_agent(data, path, None)]
        if kind == "gemini-data-agent":
            return [read_gemini_data_agent(data, path)]
        if kind == "a2a-card":
            return [Asset(name=data.get("name", path.stem), type="interop", platform="google-gemini", kind="a2a-agent-card",
                          path=str(path), description=data.get("description", ""))]
        return [Asset(name=path.stem, type="knowledge", platform="unknown", kind="file", path=str(path),
                      knowledge=[classify_knowledge(path, path.name)])]
    if ext in ARTIFACT_EXT:
        info = analyze_artifact(path)
        a = Asset(name=path.stem, type=info["kind"], platform="unknown", kind="chat-artifact",
                  path=str(path), artifact=info)
        a.sensitive = scan_sensitive(read_text(path))
        return [a]
    return [Asset(name=path.stem, type="knowledge", platform="unknown", kind="file", path=str(path),
                  knowledge=[classify_knowledge(path, path.name)])]


def _guess_artifact_platform(path: Path) -> str:
    parts = " ".join(path.parts[-3:]).lower()  # only nearby folder names, never the home path
    for key, plat in (("claude", "claude"), ("chatgpt", "chatgpt-enterprise"), ("openai", "chatgpt-enterprise"),
                      ("copilot", "microsoft-copilot"), ("gemini", "google-gemini")):
        if key in parts:
            return plat
    return "unknown"


def read_paths(paths: list[str], workdir: str | None = None) -> list[dict[str, Any]]:
    wd = Path(workdir or tempfile.mkdtemp(prefix="aam-"))
    wd.mkdir(parents=True, exist_ok=True)
    manifests = []
    seen: dict[tuple[str, str, str], int] = {}
    for p in paths:
        root = Path(p).resolve()
        for a in read_any(root, wd):
            if a.platform in ("agent-skills", "unknown"):
                a.platform = _platform_from_path(Path(a.origin or a.path), root)
            elif a.kind == "custom-gpt":
                # The custom-GPT reader is also the fallback for hand-built configs
                # (refs/sources/gemini.md); a folder that names another platform wins.
                here = _platform_from_path(Path(a.origin or a.path), root)
                if here not in ("agent-skills", "unknown"):
                    a.platform = here
            # Ids hash the path inside the export (from the export folder's own name down), so
            # moving an export keeps its ids. Same path twice in one run: number the repeats.
            key = _relative_key(a, root)
            seen[(a.platform, a.name, key)] = n = seen.get((a.platform, a.name, key), 0) + 1
            a.id_key = key if n == 1 else f"{key}#{n}"
            manifests.append(a.to_manifest())
    return manifests


def _relative_key(a: Asset, root: Path) -> str:
    key = a.id_key or a.path
    base = str(root.parent).rstrip(os.sep) + os.sep
    return (key[len(base):] if key.startswith(base) else key).replace(os.sep, "/")


PLATFORM_KEYS = (("chatgpt", "chatgpt-enterprise"), ("openai", "chatgpt-enterprise"), ("copilot", "microsoft-copilot"),
                 ("gemini", "google-gemini"), ("claude", "claude"))


def _platform_from_path(asset_path: Path, root: Path) -> str:
    """Use folder names *below the export root* (never the user's home path) to name the platform."""
    try:
        rel_parts = asset_path.resolve().relative_to(root).parts
    except ValueError:
        rel_parts = ()
    words = [x.lower() for x in (root.name,) + tuple(rel_parts)]
    # unzipped archives live in the workdir; fall back to the archive name recorded in notes
    for w in words:
        for key, plat in PLATFORM_KEYS:
            if key in w:
                return plat
    return "agent-skills" if (asset_path / "SKILL.md").exists() or asset_path.name == "SKILL.md" else "unknown"
