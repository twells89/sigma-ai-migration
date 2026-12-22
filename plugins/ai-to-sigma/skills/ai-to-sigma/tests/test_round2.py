"""Round 2: detection precision, stable asset ids, and compare-values options."""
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


def intents(text):
    return {i["intent"]: i for i in aam.extract_tool_intents(text)}


class Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.d = Path(self._td.name)
        self.addCleanup(self._td.cleanup)

    def skill(self, body, name="s", root=None):
        d = (root or self.d / "exports") / "claude" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n{body}")
        return d

    def one(self, body):
        return aam.read_paths([str(self.skill(body))], str(self.d / "work"))[0]


class ConnectorPrecision(Tmp):
    ORDINARY = ["Help the sales teams hit target.", "Teams should review this weekly.", "Fit a linear trend.",
                "Linear trends are fine.", "Give the revenue outlook.", "Outlook: revenue grows next quarter.",
                "Put it in a text box.", "The notion of churn.", "Slack in the schedule is fine.",
                "Built with Teams Toolkit.", "- Teams with low attainment come first."]
    PRODUCT = {"Post to Slack.": "slack", "Search Teams for the thread.": "teams", "Use Microsoft Teams.": "teams",
               "Pull from the box connector.": "box", "Call create_linear_issue.": "linear",
               "Read my Outlook calendar.": "outlook", "Look it up in Notion.": "notion",
               "send a slack message": "slack", "Check salesforce for the account.": "salesforce",
               "Slack the owner when a store misses target.": "slack"}

    def test_ordinary_words_are_not_connectors(self):
        for t in self.ORDINARY:
            with self.subTest(t):
                self.assertEqual([i for i in intents(t) if i.startswith("connector:")], [])

    def test_product_mentions_are_connectors(self):
        for t, name in self.PRODUCT.items():
            with self.subTest(t):
                self.assertIn(f"connector:{name}", intents(t))

    def test_ordinary_word_does_not_demote_an_agent(self):
        m = self.one("Help the sales teams read a linear trend.")
        self.assertEqual((m["targets"]["sigma"]["fidelity"], m["targets"]["sigma"]["gaps"]), ("direct", []))

    def test_tool_reference_ids_are_ignored(self):
        self.assertEqual(intents('File it with @tool("jira-issues") using @dataSource("salesforce-1").'), {})


class Negation(Tmp):
    def test_negated_tool_is_flagged_but_not_a_gap(self):
        for t in ("Never search the web.", "Do not use web search for this.", "You can't browse the web."):
            with self.subTest(t):
                self.assertTrue(intents(t)["web_search"].get("negated"))
        m = self.one("Never search the web. Don't post to Slack.")
        self.assertEqual((m["targets"]["sigma"]["fidelity"], m["targets"]["sigma"]["gaps"]), ("direct", []))

    def test_one_positive_use_still_counts(self):
        for t in ("Search the web. Never search the web for prices.",
                  "Do not guess; search the web instead.", "Don't guess, search the web."):
            with self.subTest(t):
                self.assertFalse(intents(t)["web_search"].get("negated"))


class RepeatedGaps(Tmp):
    def test_builtin_tool_and_instruction_give_one_gap(self):
        f = self.d / "gpt.json"
        f.write_text(json.dumps({"name": "g", "instructions": "Search the web for news.", "tools": ["browser"],
                                 "conversation_starters": ["hi"]}))
        gaps = aam.read_paths([str(f)], str(self.d / "w"))[0]["targets"]["sigma"]["gaps"]
        self.assertEqual(len([g for g in gaps if "web" in g.lower()]), 1, gaps)

    def test_instruction_only_use_keeps_its_gap(self):
        gaps = self.one("Search the web for news.")["targets"]["sigma"]["gaps"]
        self.assertEqual(len(gaps), 1, gaps)


class DatasetColumns(unittest.TestCase):
    def test_keys_inside_strings_are_not_columns(self):
        src = """const ts = [
          {ts: "2026-03-01T00:00:00Z", note: 'ratio: 3, x: 4', revenue: 5},
          {ts: "2026-03-02T00:00:00Z", note: "it's: 9", revenue: 6},
          {"quoted key": 1, ts: "b", revenue: -7.5}];"""
        d = aam.find_hardcoded_datasets(src)[0]
        self.assertEqual(d["columns"], ["ts", "note", "revenue"])
        self.assertEqual(d["numeric_columns"], ["revenue"])
        rows = aam.extract_datasets(src)["ts"]
        self.assertEqual(rows[0], {"ts": "2026-03-01T00:00:00Z", "note": "ratio: 3, x: 4", "revenue": 5})
        self.assertEqual(rows[2], {"quoted key": 1, "ts": "b", "revenue": -7.5})


class StableIds(Tmp):
    def ids(self, *paths):
        return [m["asset"]["id"] for m in aam.read_paths([str(p) for p in paths], str(self.d / "work"))]

    def test_ids_survive_moving_the_export(self):
        a, b = self.d / "one" / "exports", self.d / "two" / "deeper" / "exports"
        self.skill("x", "s1", a), self.skill("y", "s2", a)
        shutil.copytree(a, b)
        self.assertEqual(self.ids(a), self.ids(b))

    def test_same_name_in_one_run_never_collides(self):
        paths = []
        for sub in ("a", "b", "c"):
            p = self.d / sub / "gpt.json"
            p.parent.mkdir()
            p.write_text(json.dumps({"name": "Same", "instructions": sub, "conversation_starters": ["h"]}))
            paths.append(p)
        ids = self.ids(*paths)
        self.assertEqual(len(set(ids)), 3, ids)
        self.assertEqual(ids, self.ids(*paths))


class CompareValues(Tmp):
    SRC = ("const rows = [{b: 'A', r: 100, m: 20.8}, {b: 'B', r: 300, m: 10.1}, {b: 'C', r: 200, m: 5.5},"
           " {b: 'D', r: 50, m: 1.2}];\nconst topTwo = [...rows].sort((x, y) => y.r - x.r).slice(0, 2);")

    def cmp(self, csv_text, *args, dataset="rows"):
        art = self.d / "exports" / "claude" / "d.jsx"
        art.parent.mkdir(parents=True, exist_ok=True)
        art.write_text(self.SRC)
        man = self.d / "m.json"
        man.write_text(json.dumps(aam.read_paths([str(art)], str(self.d / "w"))[0]))
        (self.d / "a.csv").write_text(csv_text)
        return subprocess.run([sys.executable, str(SKILL / "scripts" / "compare-values.py"), "--manifest", str(man),
                               "--dataset", dataset, "--actual", str(self.d / "a.csv"), "--key", "b=B", *args],
                              capture_output=True, text=True)

    def test_tolerance_per_field(self):
        rows = "B,R,M\nA,100,20.83\nB,300,10.1\nC,200,5.5\nD,50,1.2\n"
        self.assertEqual(self.cmp(rows, "--map", "r=R", "--map", "m=M").returncode, 1)
        self.assertEqual(self.cmp(rows, "--map", "r=R", "--map", "m=M~0.005").returncode, 0)
        off = rows.replace("A,100,", "A,100.3,")  # inside 0.005, but r must stay exact
        self.assertEqual(self.cmp(off, "--map", "r=R", "--map", "m=M~0.005").returncode, 1)
        r = self.cmp(rows, "--map", "m=M~abc")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)

    def test_derived_top_n(self):
        opts = ["--map", "r=R", "--sort", "r:desc", "--limit", "2"]
        self.assertEqual(self.cmp("B,R\nB,300\nC,200\n", *opts).returncode, 0)
        self.assertEqual(self.cmp("B,R\nB,300\nA,100\n", *opts).returncode, 1)

    def test_derived_filter(self):
        self.assertEqual(self.cmp("B,R\nB,300\n", "--map", "r=R", "--where", "b=B").returncode, 0)
        r = self.cmp("B,R\nB,300\n", "--map", "r=R", "--where", "b=ZZZ")
        self.assertNotEqual(r.returncode, 0, "an empty selection must not pass")

    def test_unknown_field_in_options_is_an_error(self):
        for opt in (["--sort", "nope:desc"], ["--where", "nope=1"]):
            r = self.cmp("B,R\nB,300\n", "--map", "r=R", *opt)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("nope", r.stderr)

    def test_derived_dataset_name_gives_a_hint(self):
        r = self.cmp("B,R\nB,300\n", "--map", "r=R", dataset="topTwo")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--sort", r.stderr)


if __name__ == "__main__":
    unittest.main()
