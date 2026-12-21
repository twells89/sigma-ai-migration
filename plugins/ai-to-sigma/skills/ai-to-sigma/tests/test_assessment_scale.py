"""Workstream E: ai-assessment at scale on a synthetic estate of ~250 assets.

Run: python3 -m unittest tests.test_assessment_scale   (from the ai-to-sigma skill folder)

Expected waves come from the rules in ai-assessment/SKILL.md and refs/readout.md (see
estate_generator.py), not from assess.py. Tests named test_bug_* document known doc/code
disagreements and are expected to fail until the code or the docs are fixed.
"""
import difflib
import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import aam  # noqa: E402
import estate_generator as eg  # noqa: E402

ASSESS = SKILL.parent / "ai-assessment" / "scripts" / "assess.py"
SEED = 7


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def jaccard(a, b):
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def seq_ratio(a, b):
    if jaccard(a, b) < 0.4:  # cheap prefilter; keeps the pairwise pass fast
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.real_quick_ratio() < 0.5 or sm.quick_ratio() < 0.5:
        return 0.0
    return sm.ratio()


def near_duplicate_pairs(manifests, threshold, sim):
    """The 'simple check': identical data dependencies (knowledge file names + tool names)
    and instruction similarity above `threshold`. Returns a set of frozenset({name, name})."""
    items = []
    for m in manifests:
        if m["asset"]["type"] not in ("agent", "skill"):
            continue
        deps = frozenset([k["file"].split("/")[-1] for k in m["knowledge"]] + [t["name"] for t in m["tools"]])
        items.append((m["asset"]["name"], deps, m["instructions"]["text"]))
    by_deps = {}
    for it in items:
        by_deps.setdefault(it[1], []).append(it)
    found = set()
    for group in by_deps.values():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                if sim(group[i][2], group[j][2]) >= threshold:
                    found.add(frozenset((group[i][0], group[j][0])))
    return found


class EstateGeneratorTests(unittest.TestCase):
    def test_deterministic_for_a_seed(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as c:
            eg.generate_estate(a, seed=SEED)
            eg.generate_estate(b, seed=SEED)
            eg.generate_estate(c, seed=SEED + 1)
            self.assertEqual(eg.tree_digest(a), eg.tree_digest(b))
            self.assertNotEqual(eg.tree_digest(a), eg.tree_digest(c))

    def test_import_has_no_side_effects(self):
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import estate_generator"
                            % str(Path(__file__).resolve().parent)], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


class AssessmentAtScale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.gt = eg.generate_estate(base / "estate", seed=SEED)
        cls.assets = cls.gt["assets"]
        t0 = time.time()
        cls.proc = subprocess.run(
            [sys.executable, str(ASSESS), str(base / "estate" / "exports"), "--usage", str(base / "estate" / "usage.csv"),
             "--out", str(base / "out"), "--workdir", str(base / "work")],
            capture_output=True, text=True)
        cls.elapsed = time.time() - t0
        out = base / "out"
        cls.json_text = (out / "assessment.json").read_text() if (out / "assessment.json").exists() else "[]"
        cls.md = (out / "assessment.md").read_text() if (out / "assessment.md").exists() else ""
        cls.rows = json.loads(cls.json_text)
        cls.by_name = {r["name"]: r for r in cls.rows}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # --- size and speed -----------------------------------------------------
    def test_estate_is_200_to_300_assets_on_four_platforms(self):
        self.assertGreaterEqual(len(self.assets), 200)
        self.assertLessEqual(len(self.assets), 300)
        self.assertEqual(len({a["platform"] for a in self.assets.values()}), 4)
        self.assertGreaterEqual(len(self.gt["pairs"]), 20)

    def test_runs_cleanly_in_under_a_minute(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)
        self.assertLess(self.elapsed, 60, f"took {self.elapsed:.1f}s")

    # --- inventory ----------------------------------------------------------
    def test_every_generated_asset_is_inventoried_once(self):
        names = [r["name"] for r in self.rows]
        self.assertEqual(len(names), len(set(names)), "duplicate names in output")
        self.assertEqual(sorted(names), sorted(self.assets))

    def test_platforms_match_folder_layout(self):
        wrong = {n: (r["platform"], self.assets[n]["platform"]) for n, r in self.by_name.items()
                 if r["platform"] != self.assets[n]["platform"]}
        self.assertEqual(wrong, {})
        counts = Counter(a["platform"] for a in self.assets.values())
        for plat, n in counts.items():
            self.assertIn(f"{plat}: {n}", self.md)

    # --- waves and retire flags --------------------------------------------
    def test_waves_match_ground_truth(self):
        bad = {n: {"expected": a["wave"], "got": self.by_name[n]["wave"], "cat": a["category"]}
               for n, a in self.assets.items()
               if not a["code_wave_may_differ"] and n in self.by_name and self.by_name[n]["wave"] != a["wave"]}
        self.assertEqual(bad, {})

    def test_retire_flags_match_ground_truth(self):
        bad = {n: {"expected_retire": a["retire"], "wave": self.by_name[n]["wave"], "cat": a["category"]}
               for n, a in self.assets.items()
               if n in self.by_name and (self.by_name[n]["wave"] == 9) != a["retire"]}
        self.assertEqual(bad, {})

    def test_a2a_cards_retire_even_when_used(self):
        used_cards = [n for n, a in self.assets.items() if a["category"] == "gem_a2a" and a["uses"] > 0]
        self.assertTrue(used_cards)
        for n in used_cards:
            self.assertEqual(self.by_name[n]["wave"], 9, n)

    def test_usage_rows_for_unknown_assets_are_ignored(self):
        self.assertNotIn("Retired Pilot Helper", self.by_name)
        self.assertNotIn("Old Prototype Bot", self.by_name)

    def test_used_assets_rank_ahead_within_a_wave(self):
        for w in (1, 2, 3):
            uses = [r["uses"] or 0 for r in self.rows if r["wave"] == w]
            self.assertEqual(uses, sorted(uses, reverse=True), f"wave {w} not ordered by use")

    # --- readout ------------------------------------------------------------
    def test_readout_leads_with_counts_per_wave(self):
        lines = self.md.splitlines()
        self.assertTrue(lines[0].startswith("# "))
        first_section = next(i for i, l in enumerate(lines) if l.startswith("## "))
        head = "\n".join(lines[:first_section])
        self.assertIn("| Wave | Assets |", head)
        self.assertIn(f"{len(self.assets)} assets", head)
        table = {}
        for l in lines[:first_section]:
            m = re.match(r"\| (Wave \d|Retire)[^|]*\| (\d+) \|", l)
            if m:
                table[m.group(1)] = int(m.group(2))
        got = Counter(r["wave"] for r in self.rows)
        self.assertEqual(table, {"Wave 1": got[1], "Wave 2": got[2], "Wave 3": got[3], "Retire": got[9]})

    def test_each_asset_has_one_row_in_the_readout(self):
        for n in self.assets:
            rows = [l for l in self.md.splitlines() if l.startswith(f"| {n} |") or l.startswith(f"| {n} ⚠")]
            self.assertEqual(len(rows), 1, n)

    # --- sensitive content --------------------------------------------------
    def test_sensitive_flagged_by_asset_exactly(self):
        planted = {n for n, a in self.assets.items() if a["sensitive"]}
        self.assertGreaterEqual(len(planted), 15)
        self.assertEqual({r["name"] for r in self.rows if r["sensitive"]}, planted)
        flagged_in_md = set()
        for l in self.md.splitlines():
            if "⚠ sensitive content" in l:
                flagged_in_md.add(l[2:].split(" ⚠")[0])
        self.assertEqual(flagged_in_md, planted)

    def test_sensitive_values_never_appear_in_outputs(self):
        values = [v for vs in self.gt["sensitive_values"].values() for v in vs]
        self.assertGreaterEqual(len(values), 15)
        for v in values:
            self.assertNotIn(v, self.md, "value leaked into assessment.md")
            self.assertNotIn(v, self.json_text, "value leaked into assessment.json")
        self.assertNotIn("@example.com", self.md + self.json_text)

    # --- documented behaviour that assess.py currently misses ---------------
    def _wave_failures(self, category):
        names = [n for n, a in self.assets.items() if a["category"] == category]
        self.assertTrue(names)
        return {n: (self.by_name[n]["wave"], self.assets[n]["wave"]) for n in names
                if self.by_name[n]["wave"] != self.assets[n]["wave"]}

    def test_bug_remote_mcp_connector_is_wave_1(self):
        """assess.py/aam.assess_target: 'MCP server must be registered' is only a gap note, fidelity stays
        'direct' so a skill needing a connector lands in Wave 1; SKILL.md says connector work is Wave 2."""
        self.assertEqual(self._wave_failures("plugin_http"), {})

    def test_bug_code_interpreter_tool_is_wave_1(self):
        """aam.assess_target: tools with status 'review' (GPT python, Copilot CodeInterpreter) add a gap but never
        downgrade fidelity from 'direct', so they land in Wave 1; SKILL.md says tool remapping is Wave 2."""
        bad = {**self._wave_failures("gpt_python"), **self._wave_failures("decl_code")}
        self.assertEqual(bad, {})

    def test_bug_copilot_topics_are_wave_2(self):
        """aam.read_copilot_studio adds extra_gaps for topics, which assess_target turns into fidelity 'partial'
        (Wave 2); SKILL.md lists Copilot topics under Wave 3."""
        self.assertEqual(self._wave_failures("studio_topics"), {})

    # --- near-duplicate number (report only) -------------------------------
    def test_near_duplicate_simple_check_report(self):
        base = Path(self.tmp.name)
        ms = aam.read_paths([str(base / "estate" / "exports")], str(base / "work2"))
        planted = {frozenset((p["a"], p["b"])): p["tier"] for p in self.gt["pairs"]}
        self.assertGreaterEqual(len(planted), 20)
        lines = []
        for label, sim in (("token-jaccard", jaccard), ("sequence-matcher", seq_ratio)):
            for th in (0.6, 0.8, 0.9):
                found = near_duplicate_pairs(ms, th, sim)
                caught = [p for p in found if p in planted]
                fp = len(found) - len(caught)
                by_tier = Counter(planted[p] for p in caught)
                tot = Counter(planted.values())
                tiers = ", ".join(f"{t} {by_tier[t]}/{tot[t]}" for t in sorted(tot))
                lines.append(f"NEAR-DUPLICATES {label} >= {th}: caught {len(caught)}/{len(planted)} planted, "
                             f"{fp} false positives ({tiers})")
                self.assertLessEqual(len(caught), len(planted))
        print("\n" + "\n".join(lines))
        # sanity: a lightly reworded clone with identical dependencies must be caught at 0.6
        found = near_duplicate_pairs(ms, 0.6, jaccard)
        light = [p for p, t in planted.items() if t == "light"]
        self.assertTrue(any(p in found for p in light))


if __name__ == "__main__":
    unittest.main()
