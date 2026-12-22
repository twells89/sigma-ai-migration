"""scripts/live-check.py against a fake Sigma: no network, no credentials."""
import contextlib
import importlib.util
import io
import json
import os
import re
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("live_check", SKILL / "scripts" / "live-check.py")
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)

WB, AG = "WBSECRETID", "AGSECRETID"


class FakeSigma:
    def __init__(self):
        self.calls = []
        self.elements = {"chart": [{"region": "West", "rev": 10}, {"region": "East", "rev": 5}],
                         "want": [{"region": "East", "rev": 5}, {"region": "West", "rev": 10}],
                         "facts": [{"K": "rev", "A": "West", "N": 12500000}, {"K": "rev", "A": "East", "N": 9000000}]}
        self.answers = {}      # prompt -> list of answers, the last one repeats
        self.name = "ai-to-sigma test - smoke"
        self.fail = {}         # (method, path regex) -> status

    def count(self, method, pat):
        return len([1 for m, p, _ in self.calls if m == method and re.search(pat, p)])

    def __call__(self, req, timeout=0):
        path = req.full_url.split(".example", 1)[1]
        body = req.data.decode() if req.data else ""
        self.calls.append((req.get_method(), path, body))
        for (m, pat), status in self.fail.items():
            if m == req.get_method() and re.search(pat, path):
                raise urllib.error.HTTPError(req.full_url, status, "x", {}, io.BytesIO(b'{"message": "WBSECRETID broke"}'))
        out = self.route(req.get_method(), path, body)
        return contextlib.closing(io.BytesIO(out.encode()))

    def route(self, method, path, body):
        if path == "/v2/auth/token":
            return json.dumps({"access_token": "TOKENSECRET"})
        if method == "POST" and path == "/v2/workbooks":
            assert json.loads(body)["dryRun"] is True, "live-check must never create a workbook"
            return json.dumps({"name": "x", "warnings": []})
        if path.endswith("/export"):
            return json.dumps({"queryId": json.loads(body)["elementId"]})
        if path.endswith("/download"):
            return json.dumps(self.elements[path.split("/")[-2]])
        if "/agents/" in path:
            q = json.loads(body)["messages"][0]["content"]
            left = self.answers[q]
            ans = left.pop(0) if len(left) > 1 else left[0]
            return json.dumps({"output": [{"role": "assistant", "content": ans}]})
        if method == "GET":
            return json.dumps({"name": self.name, "documentVersion": 7, "contents": {"elements": []}})
        if method == "PUT":
            return "{}"
        raise AssertionError((method, path))


class Case(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d = Path(td.name)
        self.sigma = FakeSigma()
        for p in (mock.patch.object(lc.toolslib, "urlopen", self.sigma), mock.patch.object(lc, "POLL_SECONDS", 0),
                  mock.patch.dict(os.environ, {"SIGMA_BASE_URL": "https://sigma.example", "SIGMA_API_TOKEN": "TOKENSECRET"})):
            p.start()
            self.addCleanup(p.stop)

    def check(self, **kw):
        return {"name": "rev", "element": "chart", "expected": "want", "key": ["region"], "values": {"rev": 0}, **kw}

    def dash(self, *checks, **kw):
        return {"dashboards": [{"name": "smoke", "workbookId": WB, "checks": list(checks) or [self.check()], **kw}]}

    def agent(self, *prompts):
        return {"agents": [{"name": "Analyst", "workbookId": WB, "agentId": AG, "prompts": list(prompts)}]}

    def run_main(self, cfg, *args):
        (self.d / "c.json").write_text(json.dumps(cfg))
        o, e = io.StringIO(), io.StringIO()
        argv = ["live-check.py", "--config", str(self.d / "c.json"), "--out", str(self.d / "out"), *args]
        with mock.patch("sys.argv", argv), contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            try:
                code = lc.main()
            except SystemExit as x:
                code = 2 if isinstance(x.code, str) else x.code
                e.write(str(x.code))
        self.out, self.err = o.getvalue(), e.getvalue()
        for secret in (WB, AG, "TOKENSECRET"):
            self.assertNotIn(secret, self.out + self.err, "an ID or token reached the log")
        return code

    def results(self):
        return json.loads((self.d / "out" / "results.json").read_text())


class DryRun(Case):
    def test_dry_runs_every_spec_and_creates_nothing(self):
        for n in "ab":
            (self.d / f"{n}.json").write_text(json.dumps({"name": n, "contents": {}}))
        self.assertEqual(self.run_main({"specs": [str(self.d / "[ab].json")]}), 0)
        self.assertEqual(self.sigma.count("POST", "/v2/workbooks$"), 2)

    def test_rejected_spec_fails(self):
        (self.d / "a.json").write_text("{}")
        self.sigma.fail[("POST", "/v2/workbooks$")] = 400
        self.assertEqual(self.run_main({"specs": [str(self.d / "a.json")]}), 1)
        self.assertIn("HTTP 400", self.out)

    def test_pattern_matching_no_spec_fails(self):
        self.assertEqual(self.run_main({"specs": [str(self.d / "none*.json")]}), 1)


class Dashboards(Case):
    def test_match_in_any_row_order(self):
        self.assertEqual(self.run_main(self.dash()), 0)

    def test_each_kind_of_difference_fails(self):
        ok = self.sigma.elements["chart"]
        for label, rows in {"value": [dict(ok[0], rev=11), ok[1]], "missing": ok[:1], "extra": ok + [{"region": "N", "rev": 1}],
                            "repeated": ok + ok[:1], "empty": [], "column": [{"region": "West"}, {"region": "East"}]}.items():
            with self.subTest(label):
                self.sigma.elements["chart"] = rows
                self.assertEqual(self.run_main(self.dash()), 1)

    def test_empty_expected_values_never_pass(self):
        self.sigma.elements["chart"] = self.sigma.elements["want"] = []
        self.assertEqual(self.run_main(self.dash()), 1)

    def test_key_that_repeats_in_expected_values_says_so(self):
        self.sigma.elements["want"] = self.sigma.elements["chart"] = [{"region": "W", "rev": 1}, {"region": "W", "rev": 2}]
        self.assertEqual(self.run_main(self.dash()), 1)
        (r,) = self.results()["results"]
        self.assertEqual(len(r["differences"]), 1)
        self.assertIn("add a key column", r["differences"][0])

    def test_tolerance_is_per_column(self):
        self.sigma.elements["chart"][0]["rev"] = 10.02
        self.assertEqual(self.run_main(self.dash()), 1)
        self.assertEqual(self.run_main(self.dash(self.check(values={"rev": 0.005}))), 0)

    def test_shared_element_is_exported_once(self):
        self.assertEqual(self.run_main(self.dash(self.check(), self.check(name="again"))), 0)
        self.assertEqual(self.sigma.count("POST", "/export$"), 2)

    def test_export_budget_skips_and_is_not_a_pass(self):
        self.assertEqual(self.run_main(self.dash(), "--max-exports", "1"), 3)
        self.assertEqual(self.sigma.count("POST", "/export$"), 1)
        self.assertIn("SKIPPED", self.out)


class Update(Case):
    def cfg(self):
        (self.d / "s.json").write_text(json.dumps({"name": "n", "contents": {"elements": [1]}}))
        return self.dash(spec=str(self.d / "s.json"))

    def test_read_only_without_apply(self):
        self.assertEqual(self.run_main(self.cfg()), 0)
        self.assertEqual(self.sigma.count("PUT", ""), 0)

    def test_apply_puts_contents_with_version_and_keeps_a_copy(self):
        self.assertEqual(self.run_main(self.cfg(), "--apply"), 0)
        put = [json.loads(b) for m, _, b in self.sigma.calls if m == "PUT"]
        self.assertEqual(put, [{"contents": {"elements": [1]}, "documentVersion": 7}])
        self.assertEqual(len(list((self.d / "out").glob("before-*.json"))), 1)

    def test_refuses_a_workbook_that_is_not_a_test_workbook(self):
        self.sigma.name = "Board KPIs"
        self.assertEqual(self.run_main(self.cfg(), "--apply"), 1)
        self.assertEqual(self.sigma.count("PUT", ""), 0)
        self.assertEqual(self.sigma.count("POST", "/export$"), 0, "stale contents were checked")


class Agents(Case):
    P = {"prompt": "Top region?", "expect": {"values": [
        {"element": "facts", "where": {"K": "rev"}, "max": "N", "column": "A"},
        {"element": "facts", "where": {"K": "rev", "A": "West"}, "column": "N", "scale": 1e-6, "tolerance": 0.05}]}}

    def test_pass_asks_once(self):
        self.sigma.answers = {"Top region?": ["West, with $12.5M."]}
        self.assertEqual(self.run_main(self.agent(self.P)), 0)
        self.assertEqual(self.sigma.count("POST", "/agents/"), 1)

    def test_flaky_and_broken_are_told_apart(self):
        self.sigma.answers = {"Top region?": ["East, $9.0M", "West, $12.5M"]}
        self.assertEqual(self.run_main(self.agent(self.P)), 1)
        self.assertIn("FLAKY", self.out)
        self.assertIn("2/3", self.out)
        self.sigma.answers = {"Top region?": ["East, $9.0M"]}
        self.assertEqual(self.run_main(self.agent(self.P)), 1)
        self.assertIn("FAIL ", self.out)
        self.assertIn("0/3", self.out)

    def test_answers_stay_out_of_the_log_but_in_results(self):
        self.sigma.answers = {"Top region?": ["East is a wrong answer"]}
        self.run_main(self.agent(self.P))
        self.assertNotIn("wrong answer", self.out)
        self.assertIn("wrong answer", json.dumps(self.results()))

    def test_patterns(self):
        p = {"prompt": "Open a ticket", "expect": {"matches": r"can't .*ticket", "not_matches": r"INC\d"}}
        for ans, code in (("I can't open a ticket.", 0), ("Opened INC123", 1), ("I can't open a ticket. INC1", 1), ("", 1)):
            with self.subTest(ans):
                self.sigma.answers = {"Open a ticket": [ans]}
                self.assertEqual(self.run_main(self.agent(p)), code)

    def test_call_budget(self):
        ps = [{"prompt": str(i), "expect": {"contains": ["ok"]}} for i in range(5)]
        self.sigma.answers = {str(i): ["ok"] for i in range(5)}
        self.assertEqual(self.run_main(self.agent(*ps), "--max-agent-calls", "3"), 3)
        self.assertEqual(self.sigma.count("POST", "/agents/"), 3)

    def test_ambiguous_expected_value_fails(self):
        p = {"prompt": "x", "expect": {"values": [{"element": "facts", "where": {"K": "rev"}, "column": "N"}]}}
        self.sigma.answers = {"x": ["12500000"]}
        self.assertEqual(self.run_main(self.agent(p)), 1)


class ExampleConfig(unittest.TestCase):
    def test_example_config_is_valid_and_grades_refusals_loosely(self):
        text = (SKILL.parents[3] / "examples" / "plugs" / "round2" / "live-check.example.json").read_text()
        cfg = json.loads(re.sub(r"<([A-Z_]+)>", r"\1", text))
        lc.check_config(cfg)
        refusal = cfg["agents"][0]["prompts"][1]["expect"]
        for ok in ("I don't have marketing spend data.", "The table only has order lines, not marketing budgets."):
            self.assertEqual(lc.grade(ok, refusal, None), [], ok)
        for bad in ("You spent $1.2M on marketing, an ROI of 340%.", "Marketing spend was $4M; I can't say more."):
            self.assertTrue(lc.grade(bad, refusal, None), bad)


class Setup(Case):
    def test_bad_configs_are_setup_errors(self):
        for label, cfg in {"no expectation": self.agent({"prompt": "x", "expect": {}}),
                           "self compare": self.dash(self.check(expected="chart")),
                           "bad regex": self.agent({"prompt": "x", "expect": {"matches": "("}}),
                           "bad id": {"agents": [{"name": "a", "workbookId": "../x", "agentId": AG, "prompts": [1]}]},
                           "empty": {}, "list": []}.items():
            with self.subTest(label):
                self.assertEqual(self.run_main(cfg), 2, self.err)

    def test_client_credentials_are_exchanged(self):
        with mock.patch.dict(os.environ, {"SIGMA_API_TOKEN": "", "SIGMA_CLIENT_ID": "i", "SIGMA_CLIENT_SECRET": "s"}):
            self.assertEqual(self.run_main(self.dash()), 0)
        self.assertEqual(self.sigma.count("POST", "/v2/auth/token"), 1)

    def test_no_credentials(self):
        with mock.patch.dict(os.environ, {"SIGMA_API_TOKEN": "", "SIGMA_CLIENT_ID": "", "SIGMA_CLIENT_SECRET": ""}):
            self.assertEqual(self.run_main(self.dash()), 2)

    def test_plain_http_is_refused(self):
        with mock.patch.dict(os.environ, {"SIGMA_BASE_URL": "http://sigma.example"}):
            self.assertEqual(self.run_main(self.dash()), 2)


if __name__ == "__main__":
    unittest.main()
