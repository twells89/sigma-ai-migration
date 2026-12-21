"""Workstream D: instruction rewrite corpus.

Run: python3 -m unittest tests.test_instruction_rewrite   (from the skill folder)

Each fixtures/instructions-corpus/<nn>-<slug>/ holds source.md (vendor instructions),
traps.json (every trap: kind, exact phrase, what the rewrite must do) and rewrite.md
(the rewrite a model produces by following refs/instruction-rewrite.md).

Two layers are checked:
  1. Detection: the plugin's code (aam.vendor_references / extract_tool_intents /
     scan_sensitive) flags each trap it is supposed to flag.
  2. Rewrite lint + build: the rewrite removes or remaps every trap, keeps rules and format,
     anchors relative dates, adds the "no next steps" line when the source promised an
     exact shape, and survives build-agent-spec.py / build-agent-program.py intact.

Traps with "detect": "none" are ones the refs ask the model to handle but that no code
detects (see fixtures/instructions-corpus/README.md, doc gaps). Traps with
"detect": "bug:<name>" are covered by the matching test_bug_<name>.
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402

CORPUS = SKILL / "fixtures" / "instructions-corpus"
SPEC = SKILL / "scripts" / "build-agent-spec.py"
PROGRAM = SKILL / "scripts" / "build-agent-program.py"

NEXT_LINE = "Do not add next steps, suggestions, follow-up questions or offers to dig deeper"
VENDOR_RE = re.compile(aam.VENDOR_TERMS, re.I)
LINK_RE = re.compile(r"https?://|sandbox:|/mnt/|\b[\w-]+\.(pdf|docx|xlsx|csv)\b", re.I)
RELATIVE_RE = re.compile(
    r"\b(today|yesterday|tomorrow|this (week|month|quarter|year)|last (week|month|quarter|year)|"
    r"month-to-date|year-to-date|last \d+ days)\b", re.I)
# intents that are fine in a rewrite: charting maps to workbook charts
OK_INTENTS = {"charting"}


def load_cases():
    cases = []
    for d in sorted(CORPUS.iterdir()):
        if not (d / "traps.json").exists():
            continue
        meta = json.loads((d / "traps.json").read_text())
        cases.append({"slug": d.name, "meta": meta,
                      "source": (d / "source.md").read_text(),
                      "rewrite": (d / "rewrite.md").read_text(),
                      "rewrite_path": d / "rewrite.md"})
    return cases


CASES = load_cases()


def flagged(text):
    """What the plugin's detection code says about a piece of text."""
    return {"vendor": aam.vendor_references(text),
            "intents": [i["intent"] for i in aam.extract_tool_intents(text)],
            "sensitive": [f["kind"] for f in aam.scan_sensitive(text)]}


def is_flagged(text):
    f = flagged(text)
    return bool(f["vendor"] or f["intents"])


def program_instructions(program_text):
    for line in program_text.splitlines():
        if line.startswith("chat.set_instructions("):
            val, _ = json.JSONDecoder().raw_decode(line[len("chat.set_instructions("):])
            return val
    raise AssertionError("no set_instructions line in program")


class CorpusShape(unittest.TestCase):
    def test_fifteen_cases_with_all_files(self):
        self.assertEqual(len(CASES), 15)
        for c in CASES:
            with self.subTest(case=c["slug"]):
                self.assertTrue(c["source"].strip())
                self.assertTrue(c["rewrite"].strip())
                self.assertTrue(c["meta"]["traps"])

    def test_every_trap_phrase_is_in_the_source(self):
        for c in CASES:
            for t in c["meta"]["traps"]:
                with self.subTest(case=c["slug"], phrase=t["phrase"]):
                    self.assertIn(t["phrase"], c["source"])
                    self.assertIn(t["action"], ("remove", "remap", "keep-verbatim"))
                    if t["action"] == "remap":
                        self.assertTrue(t.get("remap_to"))

    def test_trap_kinds_cover_the_plan(self):
        kinds = {t["kind"] for c in CASES for t in c["meta"]["traps"]}
        for k in ("web-search", "code-execution", "canvas", "artifact", "self-reference", "relative-date",
                  "format", "refusal", "file-link", "connector", "model-name", "memory", "image-generation"):
            self.assertIn(k, kinds)

    def test_sources_use_no_real_identifiers(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                for text in (c["source"], c["rewrite"]):
                    self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}")
                    for m in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text):
                        self.assertTrue(m.endswith("@example.com"), m)


class Detection(unittest.TestCase):
    """Layer 1: code flags what refs/instruction-rewrite.md says must be handled."""

    def test_every_trap_the_refs_cover_is_flagged(self):
        for c in CASES:
            for t in c["meta"]["traps"]:
                if t["detect"] not in ("code", "sensitive") or t["action"] == "keep-verbatim":
                    continue
                with self.subTest(case=c["slug"], phrase=t["phrase"]):
                    if t["detect"] == "sensitive":
                        self.assertTrue(flagged(t["phrase"])["sensitive"])
                    else:
                        self.assertTrue(is_flagged(t["phrase"]), flagged(t["phrase"]))

    def test_whole_source_has_a_flag_when_it_has_vendor_wording(self):
        for c in CASES:
            kinds = {t["kind"] for t in c["meta"]["traps"]}
            if kinds & {"self-reference", "web-search", "code-execution", "canvas", "artifact", "model-name"}:
                with self.subTest(case=c["slug"]):
                    f = flagged(c["source"])
                    self.assertTrue(f["vendor"] or f["intents"], f)

    def test_manifest_carries_the_detection_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            for c in CASES:
                with self.subTest(case=c["slug"]):
                    m = build_manifest(Path(tmp), c)
                    self.assertEqual(m["instructions"]["text"], c["source"].strip())
                    self.assertEqual(m["instructions"]["vendor_references"], aam.vendor_references(c["source"].strip()))
                    got = {i["intent"] for i in m["instructions"]["tool_intents"]}
                    self.assertEqual(got, {i["intent"] for i in aam.extract_tool_intents(c["source"].strip())})

    def test_sensitive_email_surfaces_in_manifest(self):
        c = next(x for x in CASES if x["slug"].startswith("07-"))
        with tempfile.TemporaryDirectory() as tmp:
            m = build_manifest(Path(tmp), c)
        kinds = {f["kind"] for f in m["governance"]["sensitive_findings"]}
        self.assertIn("email_address", kinds)


def build_manifest(tmp, c):
    d = tmp / c["slug"] / c["slug"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\nname: {c['meta']['name']}\ndescription: test case {c['slug']}\n---\n"
                                + c["source"])
    ms = aam.read_paths([str(d)], str(tmp / c["slug"] / "work"))
    assert len(ms) == 1, ms
    return ms[0]


class RewriteLint(unittest.TestCase):
    """Layer 2a: the rewrites obey refs/instruction-rewrite.md."""

    def test_traps_removed_remapped_or_kept(self):
        for c in CASES:
            rw = c["rewrite"]
            for t in c["meta"]["traps"]:
                with self.subTest(case=c["slug"], kind=t["kind"], phrase=t["phrase"]):
                    if t["action"] == "keep-verbatim":
                        self.assertIn(t["phrase"], rw)
                    else:
                        self.assertNotIn(t["phrase"].lower(), rw.lower())
                    if t["action"] == "remap":
                        self.assertRegex(rw, t["remap_to"])

    def test_no_vendor_term_or_tool_intent_left(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                rw = c["rewrite"]
                self.assertEqual(VENDOR_RE.findall(rw), [])
                self.assertEqual(aam.vendor_references(rw), [])
                left = {i["intent"] for i in aam.extract_tool_intents(rw)} - OK_INTENTS - set(c["meta"]["allowed_intents"])
                self.assertEqual(left, set())
                self.assertEqual(aam.scan_sensitive(rw), [])

    def test_no_links_or_file_names_to_files_that_wont_exist(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                self.assertIsNone(LINK_RE.search(c["rewrite"]), LINK_RE.search(c["rewrite"]))

    def test_self_reference_becomes_sigma_agent(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                self.assertRegex(c["rewrite"], r"agent in this Sigma workbook")

    def test_role_name_is_kept(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                short = " ".join(c["meta"]["name"].split()[:2])
                self.assertRegex(c["rewrite"], r"You are (the )?" + re.escape(short))

    def test_source_headings_are_kept(self):
        for c in CASES:
            for h in re.findall(r"(?m)^#{1,6} .+$", c["source"]):
                with self.subTest(case=c["slug"], heading=h):
                    self.assertIn(h, c["rewrite"])

    def test_exact_shape_sources_get_the_no_next_steps_line(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                if c["meta"]["exact_shape"]:
                    self.assertIn(NEXT_LINE, c["rewrite"])
                    self.assertIn("nothing else", c["rewrite"].lower())
                else:
                    self.assertNotIn(NEXT_LINE, c["rewrite"])

    def test_relative_dates_are_anchored_to_the_data(self):
        for c in CASES:
            rw = c["rewrite"]
            with self.subTest(case=c["slug"]):
                if c["meta"]["relative_dates"]:
                    self.assertIn("latest date in the data", rw)
                    self.assertRegex(rw, r"(?i)full days?")
                self.assertIsNone(RELATIVE_RE.search(rw), RELATIVE_RE.search(rw))
                self.assertNotRegex(rw, r"(?i)\bdata ends yesterday\b")

    def test_rewrite_is_not_a_noop_and_stays_small(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                self.assertNotEqual(c["rewrite"].strip(), c["source"].strip())
                self.assertLess(len(c["rewrite"]), 8000)
                self.assertNotIn("{{", c["rewrite"])


class BuildScripts(unittest.TestCase):
    """Layer 2b: rewrites go through build-agent-spec.py and build-agent-program.py."""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)
        cls.manifests = {}
        for c in CASES:
            m = build_manifest(cls.tmp, c)
            p = cls.tmp / f"{c['slug']}.aam.json"
            p.write_text(json.dumps(m))
            cls.manifests[c["slug"]] = p

    @classmethod
    def tearDownClass(cls):
        cls.tmpdir.cleanup()

    def run_script(self, script, args):
        return subprocess.run([sys.executable, str(script)] + args, capture_output=True, text=True)

    def spec_for(self, c, use_rewrite=True):
        out = self.tmp / f"{c['slug']}.spec.json"
        args = ["--manifest", str(self.manifests[c["slug"]]), "--table", "conn-x:DB.SCH.ORDERS",
                "--columns", "ORDER_ID,AMOUNT", "--folder-id", "folder-x", "--out", str(out)]
        if use_rewrite:
            args += ["--instructions-file", str(c["rewrite_path"])]
        r = self.run_script(SPEC, args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(out.read_text())["contents"]["agents"][0]["instructions"], r

    def program_for(self, c, use_rewrite=True):
        out = self.tmp / f"{c['slug']}.py"
        args = ["--manifest", str(self.manifests[c["slug"]]), "--source", "table:inode-x:Orders", "--out", str(out)]
        if use_rewrite:
            args += ["--instructions-file", str(c["rewrite_path"])]
        r = self.run_script(PROGRAM, args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return program_instructions(out.read_text()), r

    def check_output(self, c, out):
        lines = [l.strip() for l in out.splitlines()]
        self.assertEqual(VENDOR_RE.findall(out), [])
        self.assertNotIn("\n\n", out)
        self.assertNotRegex(out, r"\n[ \t]+\n")
        self.assertIn("## Data available in Sigma", out)
        self.assertLess(len(out), 8000)
        for l in c["rewrite"].strip().splitlines():
            if l.strip():
                self.assertIn(l.strip(), lines, f"line lost or merged: {l!r}")
        left = {i["intent"] for i in aam.extract_tool_intents(out)} - OK_INTENTS - set(c["meta"]["allowed_intents"])
        self.assertEqual(left, set())
        if c["meta"]["exact_shape"]:
            self.assertIn(NEXT_LINE, out)

    def test_spec_keeps_format_and_adds_data_section(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                out, r = self.spec_for(c)
                self.check_output(c, out)
                self.assertIn('@dataSource("src-1")', out)
                self.assertNotIn("WARNING", r.stderr)

    def test_program_keeps_format_and_adds_data_section(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                out, r = self.program_for(c)
                self.check_output(c, out)
                self.assertIn("{{orders}}", out)
                self.assertNotIn("WARNING", r.stderr)

    def test_spec_and_program_instructions_agree(self):
        for c in CASES:
            with self.subTest(case=c["slug"]):
                s, _ = self.spec_for(c)
                p, _ = self.program_for(c)
                body = lambda x: x.split("## Data available in Sigma")[0]
                self.assertEqual(body(s), body(p))

    def test_no_rewrite_warns_and_passes_source_through(self):
        """Without --instructions-file both scripts only warn: they never scrub vendor terms."""
        c = CASES[0]
        s, r1 = self.spec_for(c, use_rewrite=False)
        p, r2 = self.program_for(c, use_rewrite=False)
        self.assertIn("WARNING", r1.stderr)
        self.assertIn("WARNING", r2.stderr)
        self.assertIn("custom GPT", s)
        self.assertIn("custom GPT", p)

    def test_instruction_file_with_blank_lines_and_nesting_collapses_cleanly(self):
        c = next(x for x in CASES if x["slug"].startswith("15-"))
        out, _ = self.spec_for(c)
        self.assertIn("   - Logins per week", out)
        self.assertIn("| Signal | Weight | Red threshold |", out.splitlines())
        # table rows stay contiguous and in order
        i = out.splitlines().index("| Signal | Weight | Red threshold |")
        self.assertEqual(out.splitlines()[i + 1], "|---|---|---|")


def bug_traps(name):
    return [(c["slug"], t) for c in CASES for t in c["meta"]["traps"] if t["detect"] == "bug:" + name]


class DetectionBugs(unittest.TestCase):
    """Each test fails today and states a one-line diagnosis. Do not skip or weaken."""

    def test_bug_file_phrasing(self):
        """aam.py:TOOL_INTENTS file_search needs 'uploaded files' / 'attached files' adjacent, so 'the uploaded sales files' and 'the pipeline CSV the user attached' are not flagged."""
        traps = bug_traps("file_phrasing")
        self.assertTrue(traps)
        for slug, t in traps:
            with self.subTest(case=slug, phrase=t["phrase"]):
                self.assertIn("file_search", flagged(t["phrase"])["intents"])

    def test_bug_deep_research(self):
        """aam.py:TOOL_INTENTS has no pattern for 'Deep Research' although refs/mapping.md lists it as a Gem tool that does not move."""
        traps = bug_traps("deep_research")
        self.assertTrue(traps)
        for slug, t in traps:
            with self.subTest(case=slug, phrase=t["phrase"]):
                self.assertTrue(is_flagged(t["phrase"]))

    def test_bug_script_runs(self):
        """aam.py:TOOL_INTENTS code_execution only matches 'run python|code', so 'Run scripts/x.py' and 'run `python scripts/x.py`' (mapping.md: scripts/ can't run in an agent) are not flagged."""
        traps = bug_traps("script_runs")
        self.assertTrue(traps)
        for slug, t in traps:
            with self.subTest(case=slug, phrase=t["phrase"]):
                self.assertIn("code_execution", flagged(t["phrase"])["intents"])

    def test_bug_chatgpt_builtin_tool_names(self):
        """aam.py:TOOL_INTENTS misses the built-in tool names 'web browsing', 'the browser tool', 'the python tool', 'DALL\u00b7E' (middle dot) and 'code execution tool'."""
        want = {
            "Use web browsing to check competitor prices.": "web_search",
            "Use the browser tool to open the page.": "web_search",
            "Use the python tool to compute the totals.": "code_execution",
            "Use the code execution tool for the maths.": "code_execution",
            "Use DALL\u00b7E to draw the logo.": "image_generation",
        }
        for text, intent in want.items():
            with self.subTest(text=text):
                self.assertIn(intent, flagged(text)["intents"])

    def test_bug_vendor_terms_case_sensitive(self):
        """aam.py:VENDOR_TERMS has no re.I flag in vendor_references, so 'chatgpt', 'CHATGPT' and 'gpt-4' are not flagged."""
        for text in ("You are a chatgpt assistant.", "POWERED BY CHATGPT.", "Runs on gpt-4 from openai."):
            with self.subTest(text=text):
                self.assertTrue(aam.vendor_references(text))


if __name__ == "__main__":
    unittest.main()
