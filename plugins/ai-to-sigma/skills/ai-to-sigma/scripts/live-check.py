#!/usr/bin/env python3
"""Repeatable, budgeted live checks against a Sigma test org, cheapest first.

Usage:
  python3 scripts/live-check.py --config ./ai-migration/live-check.json --out ./ai-migration/live-check \
      [--tiers dry-run,dashboards,agents] [--apply] [--max-exports 60] [--max-agent-calls 40]

Tiers:
  dry-run     POST each spec with dryRun: true. Creates nothing.
  dashboards  Optionally update a standing workbook in place (needs --apply), then export each
              chart and its expected-values element in the same run and compare them.
  agents      Ask each prompt once and grade it in code; re-ask only failures, twice, to tell a
              flaky prompt from a broken one. Agent calls use the org's AI credits.

It never creates or deletes a workbook. --apply only updates a workbook whose name starts with
"ai-to-sigma test". A budget that runs out stops that work and lists what was skipped.

Config (it holds workbook IDs: keep it in the gitignored ai-migration/ folder or a CI secret):
  {
    "specs": ["ai-migration/specs/*.json"],
    "dashboards": [{
      "name": "smoke", "workbookId": "…", "spec": "optional: spec whose contents replace the workbook's",
      "checks": [{"name": "revenue by region", "element": "c1", "expected": "e1",
                  "key": ["region"], "values": {"revenue": 0, "margin": 0.005}}]}],
    "agents": [{
      "name": "Sales Analyst", "workbookId": "…", "agentId": "…",
      "prompts": [{"prompt": "Which region sells most?", "expect": {
          "contains": ["West"], "matches": "regex", "not_matches": "regex",
          "values": [{"element": "e2", "where": {"K": "revenue"}, "max": "N", "column": "A"},
                     {"element": "e2", "where": {"K": "revenue", "A": "West"}, "column": "N",
                      "scale": 1e-6, "tolerance": 0.05}]}}]}]
  }
In "checks", key and values name columns as exported (the same in both elements); the number is a
relative tolerance (0 = exact). In "expect", every condition must hold. A "values" entry looks up
one cell of an exported element ("max"/"min" picks the row with the largest/smallest value of that
column); a number must appear in the answer within the absolute tolerance after scaling, text must
appear as text. For a refusal, match the idea loosely ("not|n't … marketing") and put what would
be made up in "not_matches": a pattern copied from one answer fails the next correct one.

Needs SIGMA_BASE_URL and either SIGMA_API_TOKEN or SIGMA_CLIENT_ID + SIGMA_CLIENT_SECRET.
Prints names and pass/fail only (safe for public CI logs). Details go to <out>/results.json.
Exit code: 0 all passed, 1 something failed, 2 setup error, 3 passed but a budget skipped work.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import glob
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import aam  # noqa: E402
import tools as toolslib  # noqa: E402

TEST_PREFIX = "ai-to-sigma test"
TIERS = ("dry-run", "dashboards", "agents")
POLL_SECONDS = 2.0
WORKERS = 3


class CallError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}")
        self.detail = detail


class BudgetSpent(Exception):
    pass


class Budget:
    def __init__(self, **limits: int):
        self.limits, self.used, self._lock = limits, {k: 0 for k in limits}, threading.Lock()

    def take(self, kind: str) -> None:
        with self._lock:
            if self.used[kind] >= self.limits[kind]:
                raise BudgetSpent(kind)
            self.used[kind] += 1


class Client:
    def __init__(self, base: str, token: str, budget: Budget):
        self.base, self.token, self.budget = base, token, budget
        self._exports: dict[tuple[str, str], concurrent.futures.Future] = {}
        self._lock = threading.Lock()

    def call(self, method: str, path: str, body: Any = None, timeout: int = 120, raw: bool = False) -> Any:
        for attempt in range(5):
            req = urllib.request.Request(
                self.base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                         "Accept": "application/json"})
            try:
                with toolslib.urlopen(req, timeout=timeout) as r:
                    text = r.read().decode()
                return text if raw else json.loads(text or "{}")
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 4:
                    time.sleep(POLL_SECONDS * (attempt + 1))
                    continue
                raise CallError(e.code, e.read().decode(errors="replace")[:2000])
        raise CallError(429, "rate limited")

    def export(self, workbook: str, element: str) -> list[dict[str, Any]]:
        """Rows of one element. Each element is exported once per run, however many checks use it."""
        with self._lock:
            fut = self._exports.get((workbook, element))
            mine = fut is None
            if mine:
                fut = self._exports[(workbook, element)] = concurrent.futures.Future()
        if mine:
            try:
                fut.set_result(self._export(workbook, element))
            except BaseException as e:  # noqa: BLE001  (hand the error to every waiter)
                fut.set_exception(e)
        return fut.result()

    def _export(self, workbook: str, element: str) -> list[dict[str, Any]]:
        self.budget.take("exports")
        q = self.call("POST", f"/v2/workbooks/{workbook}/export",
                      {"elementId": element, "format": {"type": "json"}, "rowLimit": 100000})["queryId"]
        for _ in range(90):
            text = self.call("GET", f"/v2/query/{toolslib.checked_id(q, 'queryId')}/download", raw=True)
            if text.strip():
                rows = json.loads(text)
                return rows if isinstance(rows, list) else rows.get("rows", [])
            time.sleep(POLL_SECONDS)
        raise CallError(504, "export was not ready in time")


def get_token(base: str) -> str:
    tok = os.environ.get("SIGMA_API_TOKEN", "")
    if tok:
        return tok
    cid, sec = os.environ.get("SIGMA_CLIENT_ID", ""), os.environ.get("SIGMA_CLIENT_SECRET", "")
    if not (cid and sec):
        raise SystemExit("Set SIGMA_API_TOKEN, or SIGMA_CLIENT_ID and SIGMA_CLIENT_SECRET.")
    data = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid, "client_secret": sec}).encode()
    req = urllib.request.Request(base + "/v2/auth/token", data=data,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with toolslib.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())["access_token"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Sigma refused the client credentials (HTTP {e.code}).")


# ---- comparing -------------------------------------------------------------

def number(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(str(v).strip().replace(",", "").replace("$", "").rstrip("%"))
    except ValueError:
        return None


def same(a: Any, b: Any, tol: float) -> bool:
    x, y = number(a), number(b)
    if x is not None and y is not None:
        return abs(x - y) <= max(tol * abs(x), 1e-6)
    empty = ("", "none", "null")
    s, t = str(a).strip().casefold(), str(b).strip().casefold()
    return s == t or (s in empty and t in empty)


def compare_rows(expected: list, actual: list, key: list, values: dict) -> list[str]:
    """Differences between two row lists; empty means they match row for row."""
    if not expected:
        return ["the expected-values element returned no rows"]
    for name, rows in (("expected", expected), ("chart", actual)):
        cols = {c for r in rows for c in r}
        lost = [c for c in [*key, *values] if rows and c not in cols]
        if lost:
            return [f"{name} element has no column(s) {', '.join(lost)}"]
    k = lambda r: " | ".join(str(r.get(c)).strip().casefold() for c in key)  # noqa: E731
    out, seen = [], {}
    for r in actual:
        if k(r) in seen:
            out.append(f"{k(r)}: repeated in the chart")
        seen[k(r)] = r
    want = {k(r): r for r in expected}
    if len(want) != len(expected):
        return ["the key does not identify rows in the expected-values element: add a key column"]
    out += [f"{x}: missing from the chart" for x in want if x not in seen]
    out += [f"{x}: only in the chart" for x in seen if x not in want]
    for x, r in want.items():
        if x in seen:
            out += [f"{x}: {c} expected {r.get(c)}, chart has {seen[x].get(c)}" for c, tol in values.items()
                    if not same(r.get(c), seen[x].get(c), float(tol))]
    return out


def numbers_in(text: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]


def lookup(rows: list, want: dict) -> Any:
    hits = [r for r in rows if all(str(r.get(c)).strip() == str(v) for c, v in (want.get("where") or {}).items())]
    for how, pick in (("max", max), ("min", min)):
        if want.get(how):
            hits = [r for r in hits if number(r.get(want[how])) is not None]
            hits = [pick(hits, key=lambda r: number(r[want[how]]))] if hits else []
    if len(hits) != 1 or want["column"] not in hits[0]:
        raise LookupError(f"expected value for {want.get('where')} matches {len(hits)} rows")
    return hits[0][want["column"]]


def grade(answer: str, expect: dict, rows_of: Any) -> list[str]:
    """Why the answer fails; empty means it passes. Code only: no model judges an answer."""
    low, why = answer.casefold(), []
    if not answer.strip():
        return ["empty answer"]
    why += [f"missing {t!r}" for t in expect.get("contains", []) if t.casefold() not in low]
    if expect.get("matches") and not re.search(expect["matches"], answer, re.I):
        why.append("does not match the expected pattern")
    if expect.get("not_matches") and re.search(expect["not_matches"], answer, re.I):
        why.append("matches a pattern it must not")
    for want in expect.get("values", []):
        v = lookup(rows_of(want["element"]), want)
        n = number(v)
        if n is None:
            if str(v).casefold() not in low:
                why.append(f"missing {v!r}")
            continue
        n = abs(n * float(want.get("scale", 1)))
        if not any(abs(x - n) <= float(want.get("tolerance", 0)) + 1e-9 for x in numbers_in(answer)):
            why.append(f"no number within tolerance of {n:.6g}")
    return why


def answer_text(resp: dict) -> str:
    msgs = [m.get("content") for m in resp.get("output", []) if isinstance(m, dict) and m.get("role") == "assistant"]
    msgs = [m for m in msgs if isinstance(m, str)]
    return msgs[-1] if msgs else ""


# ---- config ----------------------------------------------------------------

def check_config(cfg: Any) -> None:
    def need(ok: bool, what: str) -> None:
        if not ok:
            raise SystemExit(f"Config: {what}")
    need(isinstance(cfg, dict), "must be a JSON object")
    for d in cfg.get("dashboards", []):
        toolslib.checked_id(d.get("workbookId", ""), "dashboards[].workbookId")
        need(bool(d.get("checks")), f"dashboard {d.get('name')!r} has no checks")
        for c in d["checks"]:
            need(all(c.get(k) for k in ("name", "element", "expected", "key", "values")),
                 f"check {c.get('name')!r} needs name, element, expected, key and values")
            need(c["element"] != c["expected"], f"check {c['name']!r} compares an element with itself")
    for a in cfg.get("agents", []):
        toolslib.checked_id(a.get("workbookId", ""), "agents[].workbookId")
        toolslib.checked_id(a.get("agentId", ""), "agents[].agentId")
        need(bool(a.get("prompts")), f"agent {a.get('name')!r} has no prompts")
        for p in a["prompts"]:
            exp = p.get("expect") or {}
            need(bool(p.get("prompt")), f"agent {a.get('name')!r} has an empty prompt")
            # without this a prompt with no expectation would always pass
            need(any(exp.get(k) for k in ("contains", "matches", "values")) or bool(exp.get("not_matches")),
                 f"prompt {p['prompt'][:50]!r} has no expectation")
            for want in exp.get("values", []):
                need(bool(want.get("element") and want.get("column")), "every expect.values entry needs element and column")
            for k in ("matches", "not_matches"):
                try:
                    re.compile(exp.get(k) or "")
                except re.error as e:
                    raise SystemExit(f"Config: {k} for {p['prompt'][:50]!r} is not a valid pattern: {e}")


# ---- tiers -----------------------------------------------------------------

def result(tier: str, name: str, status: str, why: Any = None, **extra: Any) -> dict:
    return {"tier": tier, "name": name, "status": status, "why": why or [], **extra}


def guarded(tier: str, name: str, fn: Any) -> dict:
    """Run one check; a spent budget is a skip and an API error is a failure, never a crash."""
    try:
        return fn()
    except BudgetSpent as e:
        return result(tier, name, "skipped", [f"{e} budget spent"])
    except CallError as e:
        return result(tier, name, "fail", [str(e)], detail=e.detail)
    except (LookupError, ValueError, KeyError, OSError) as e:
        return result(tier, name, "fail", [f"{type(e).__name__}: {e}"])


def run_dry(cfg: dict, cl: Client) -> list[dict]:
    paths = sorted({p for g in cfg.get("specs", []) for p in glob.glob(g)})
    if cfg.get("specs") and not paths:
        return [result("dry-run", "specs", "fail", ["no spec file matches the config's patterns"])]

    def one(p: str) -> dict:
        name = Path(p).name
        body = aam.load_json_file(p, "spec")
        resp = cl.call("POST", "/v2/workbooks", {**body, "dryRun": True})
        if resp.get("workbookId"):
            return result("dry-run", name, "fail", ["a dry run returned a workbook id"])
        warns = toolslib.read_warnings(resp)
        return result("dry-run", name, "pass", None, warnings=warns)
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
        return list(ex.map(lambda p: guarded("dry-run", Path(p).name, lambda: one(p)), paths))


def update_workbook(cl: Client, wid: str, spec_path: str, out: Path) -> None:
    cur = cl.call("GET", f"/v2/workbooks/{wid}?includeContents=true")
    if not str(cur.get("name", "")).startswith(TEST_PREFIX):
        raise ValueError(f"refusing to update a workbook whose name doesn't start with {TEST_PREFIX!r}")
    (out / f"before-{wid}.v{cur.get('documentVersion')}.json").write_text(json.dumps(cur, indent=2))
    spec = aam.load_json_file(spec_path, "spec")
    body = {"contents": spec.get("contents", spec)}
    if cur.get("documentVersion") is not None:
        body["documentVersion"] = cur["documentVersion"]
    cl.call("PUT", f"/v2/workbooks/{wid}/contents", body)


def run_dashboards(cfg: dict, cl: Client, apply: bool, out: Path) -> list[dict]:
    res, jobs = [], []
    for d in cfg.get("dashboards", []):
        name = d.get("name") or "dashboard"
        if d.get("spec") and apply:
            r = guarded("dashboards", f"{name}: update", lambda: update_workbook(cl, d["workbookId"], d["spec"], out)
                        or result("dashboards", f"{name}: update", "pass"))
            res.append(r)
            if r["status"] != "pass":
                continue  # checking the old contents would say nothing about this spec
        jobs += [(d, c, f"{name}: {c['name']}") for c in d["checks"]]

    def one(d: dict, c: dict, label: str) -> dict:
        diffs = compare_rows(cl.export(d["workbookId"], c["expected"]), cl.export(d["workbookId"], c["element"]),
                             c["key"], c["values"])
        return result("dashboards", label, "fail" if diffs else "pass",
                      [f"{len(diffs)} difference(s)"] if diffs else None, differences=diffs[:50])
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
        res += list(ex.map(lambda j: guarded("dashboards", j[2], lambda: one(*j)), jobs))
    return res


def run_agents(cfg: dict, cl: Client) -> list[dict]:
    jobs = [(a, p, f"{a.get('name')}: {p['prompt'][:60]}") for a in cfg.get("agents", []) for p in a["prompts"]]

    def ask(a: dict, p: dict) -> dict:
        cl.budget.take("agent_calls")
        resp = cl.call("POST", f"/v2/workbooks/{a['workbookId']}/agents/{a['agentId']}",
                       {"messages": [{"role": "user", "content": p["prompt"]}]}, timeout=400)
        ans = answer_text(resp)
        why = grade(ans, p["expect"], lambda el: cl.export(a["workbookId"], el))
        return {"pass": not why, "why": why, "answer": ans}

    def one(a: dict, p: dict, label: str) -> dict:
        runs = [ask(a, p)]
        note = []
        if not runs[0]["pass"]:
            for _ in range(2):
                try:
                    runs.append(ask(a, p))
                except BudgetSpent:
                    note = ["agent_calls budget spent before both re-asks"]
                    break
        good = sum(r["pass"] for r in runs)
        status = "pass" if good == len(runs) else "flaky" if good else "fail"
        why = [f"{good}/{len(runs)} runs passed"] + note if status != "pass" else None
        return result("agents", label, status, why, runs=runs)
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
        return list(ex.map(lambda j: guarded("agents", j[2], lambda: one(*j)), jobs))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="./ai-migration/live-check")
    ap.add_argument("--tiers", default=",".join(TIERS))
    ap.add_argument("--apply", action="store_true", help="update dashboards that name a spec (default: read-only)")
    ap.add_argument("--max-exports", type=int, default=60)
    ap.add_argument("--max-agent-calls", type=int, default=40)
    a = ap.parse_args()

    tiers = [t.strip() for t in a.tiers.split(",") if t.strip()]
    if not tiers or any(t not in TIERS for t in tiers):
        raise SystemExit(f"--tiers takes {', '.join(TIERS)}")
    cfg = aam.load_json_file(a.config, "config")
    check_config(cfg)
    base = toolslib.checked_base_url(os.environ.get("SIGMA_BASE_URL", ""))
    if not base:
        raise SystemExit("Set SIGMA_BASE_URL.")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    budget = Budget(exports=a.max_exports, agent_calls=a.max_agent_calls)
    cl = Client(base, get_token(base), budget)

    res = []
    if "dry-run" in tiers:
        res += run_dry(cfg, cl)
    if "dashboards" in tiers:
        res += run_dashboards(cfg, cl, a.apply, out)
    if "agents" in tiers:
        res += run_agents(cfg, cl)
    (out / "results.json").write_text(json.dumps({"budget": {"used": budget.used, "limits": budget.limits},
                                                  "results": res}, indent=2) + "\n")
    if not res:
        raise SystemExit("Nothing to check: the config has no entries for these tiers.")
    for r in res:
        if r["status"] != "pass":
            print(f"{r['status'].upper():<8} {r['tier']:<11} {r['name']}  ({'; '.join(r['why'])})")
    for t in tiers:
        rs = [r["status"] for r in res if r["tier"] == t]
        if rs:
            print(f"{t}: {rs.count('pass')}/{len(rs)} passed"
                  + "".join(f", {rs.count(s)} {s}" for s in ("flaky", "fail", "skipped") if s in rs))
    print("Used: " + ", ".join(f"{k} {v}/{budget.limits[k]}" for k, v in budget.used.items())
          + f". Details: {out / 'results.json'}")
    states = {r["status"] for r in res}
    return 1 if states & {"fail", "flaky"} else 3 if "skipped" in states else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            sys.exit(2)
        raise
