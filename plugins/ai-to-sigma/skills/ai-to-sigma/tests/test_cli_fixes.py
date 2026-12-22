"""Regression tests for fixes the orchestrator applied to shared scripts in testing round 1."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402


def run(script, *args, cwd=None):
    return subprocess.run([sys.executable, str(SKILL / "scripts" / script), *map(str, args)],
                          capture_output=True, text=True, cwd=cwd)


class Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.d = Path(self._td.name)
        self.addCleanup(self._td.cleanup)

    def read(self, *paths):
        return aam.read_paths([str(p) for p in paths], str(self.d / "work"))


class ValidateManifestHelp(unittest.TestCase):
    def test_help_prints_usage_not_file_error(self):
        for flag in ("--help", "-h"):
            r = subprocess.run([sys.executable, str(SKILL / "scripts" / "validate-manifest.py"), flag],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("Usage", r.stdout)
            self.assertNotIn("unreadable JSON", r.stdout)



class ZipBudget(Tmp):
    def test_limits_are_per_top_level_archive_not_per_export(self):
        """Two sibling skill zips of 2601 members each: each is under the 5000-member limit and must be read."""
        ex = self.d / "exports"
        ex.mkdir()
        for z in ("a", "b"):
            with zipfile.ZipFile(ex / f"{z}.zip", "w") as zf:
                zf.writestr(f"{z}/SKILL.md", f"---\nname: {z}-skill\n---\nDo {z}.")
                for i in range(2600):
                    zf.writestr(f"{z}/references/r{i}.txt", "x")
        names = sorted(m["asset"]["name"] for m in self.read(ex))
        self.assertEqual(names, ["a-skill", "b-skill"])

    def test_nested_archives_share_one_budget(self):
        inner = self.d / "inner.zip"
        with zipfile.ZipFile(inner, "w") as zf:
            for i in range(3000):
                zf.writestr(f"s/r{i}.txt", "x")
        outer = self.d / "outer.zip"
        with zipfile.ZipFile(outer, "w") as zf:
            zf.write(inner, "one.zip")
            zf.write(inner, "two.zip")
        with self.assertRaises(SystemExit):
            self.read(outer)

    def test_unreadable_members_are_noted(self):
        z = self.d / "s.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("s/SKILL.md", "---\nname: s\n---\nb")
            zf.writestr("s/" + "a" * 300 + ".txt", "x")  # name too long for the filesystem
        m = self.read(z)[0]
        self.assertTrue(any("could not be unpacked" in n for n in m["notes"]), m["notes"])

    def test_not_a_zip_is_a_note(self):
        z = self.d / "fake.zip"
        z.write_bytes(b"not a zip")
        m = self.read(z)[0]
        self.assertTrue(any(n.startswith("Not read:") for n in m["notes"]), m["notes"])


class SymlinkedPluginFiles(Tmp):
    def test_symlinked_plugin_json_and_mcp_json_are_not_read(self):
        outside = self.d / "outside"
        outside.mkdir()
        (outside / "plugin.json").write_text(json.dumps({"name": "SECRET-PLUGIN", "author": {"name": "SECRET"}}))
        (outside / "mcp.json").write_text(json.dumps({"mcpServers": {"SECRET-SERVER": {"url": "https://x.invalid"}}}))
        plug = self.d / "exports" / "claude" / "plug"
        (plug / ".claude-plugin").mkdir(parents=True)
        (plug / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "real"}))
        (plug / "skills" / "s").mkdir(parents=True)
        (plug / "skills" / "s" / "SKILL.md").write_text("---\nname: s\n---\nb")
        os.symlink(outside / "mcp.json", plug / ".mcp.json")
        blob = json.dumps(self.read(plug))
        self.assertNotIn("SECRET-SERVER", blob)
        os.remove(plug / ".claude-plugin" / "plugin.json")
        os.symlink(outside / "plugin.json", plug / ".claude-plugin" / "plugin.json")
        blob = json.dumps(self.read(plug))
        self.assertNotIn("SECRET", blob)


class HtmlTableDatasets(unittest.TestCase):
    def test_extract_datasets_returns_static_table_rows(self):
        src = ("<table id='arr'><tr><th>Account</th><th>ARR</th></tr>"
               "<tr><td>Alpha</td><td>100</td></tr><tr><td>Beta</td><td>2.5</td></tr></table>")
        self.assertEqual(aam.extract_datasets(src), {"arr": [{"Account": "Alpha", "ARR": 100},
                                                             {"Account": "Beta", "ARR": 2.5}]})

    def test_jsx_rendered_rows_are_not_data(self):
        self.assertEqual(aam.extract_datasets("<table><tr><td>{r.name}</td></tr></table>"), {})


class DeclarativeAgentEdges(Tmp):
    def test_missing_file_instructions_leave_no_placeholder(self):
        d = self.d / "da"
        d.mkdir()
        (d / "declarativeAgent.json").write_text(json.dumps(
            {"version": "v1.5", "name": "n", "instructions": "$[file('gone.txt')]"}))
        m = self.read(d)[0]
        self.assertEqual(m["instructions"]["text"], "")
        self.assertEqual(m["targets"]["sigma"]["fidelity"], "manual")

    def test_capability_branches_have_reasons(self):
        caps = ["EmailActions", "MeetingActions", "ScenarioModels", "Fabric", "Dataverse"]
        f = self.d / "declarativeAgent.json"
        f.write_text(json.dumps({"version": "v1.6", "name": "n", "instructions": "i",
                                 "capabilities": [{"name": c} for c in caps]}))
        tools = {t["name"]: t for t in self.read(f)[0]["tools"]}
        self.assertEqual(tools["EmailActions"]["status"], "gap")
        self.assertEqual(tools["MeetingActions"]["status"], "gap")
        self.assertEqual(tools["Dataverse"]["protocol"], "m365-knowledge")
        for c in caps:
            self.assertTrue(tools[c].get("reason"), c)
            self.assertNotIn("not recognized", tools[c]["reason"], c)

    def test_embedded_knowledge_odd_entries_do_not_crash(self):
        f = self.d / "declarativeAgent.json"
        f.write_text(json.dumps({"version": "v1.6", "name": "n", "instructions": "i",
                                 "capabilities": [{"name": "EmbeddedKnowledge", "files": [{"file": 5}, None, "a.csv"]},
                                                  {"name": "EmbeddedKnowledge", "files": "abc.docx"}]}))
        files = sorted(k["file"] for k in self.read(f)[0]["knowledge"])
        self.assertEqual(files, ["5", "a.csv", "abc.docx"])


class CopilotStudioEdges(Tmp):
    def test_agent_mcs_yml_passed_directly(self):
        d = self.d / "agent"
        d.mkdir()
        f = d / "agent.mcs.yml"
        f.write_text("kind: GptComponentMetadata\ndisplayName: Direct\ninstructions: |+\n  Line one.\n\n  Line two.\n")
        m = self.read(f)[0]
        self.assertEqual(m["asset"]["name"], "Direct")
        self.assertIn("Line one.", m["instructions"]["text"])
        self.assertIn("Line two.", m["instructions"]["text"])

    def test_settings_segments_keep_paragraphs(self):
        d = self.d / "clone"
        d.mkdir()
        (d / "settings.mcs.yml").write_text(
            "displayName: S\nconfiguration:\n  agentSettings:\n    instructions:\n      segments:\n"
            "        - kind: StaticSegment\n          value: |\n            First paragraph.\n\n"
            "            Second paragraph.\n")
        m = self.read(d)[0]
        self.assertEqual(m["instructions"]["text"], "First paragraph.\n\nSecond paragraph.")

    def test_website_knowledge_source_is_a_gap(self):
        d = self.d / "agent"
        (d / "knowledge").mkdir(parents=True)
        (d / "agent.mcs.yaml").write_text("displayName: W\ninstructions: |-\n  Help.\n")
        (d / "knowledge" / "site.mcs.yml").write_text(
            "mcs.metadata:\n  componentName: Docs site\nkind: KnowledgeSourceConfiguration\nsource:\n"
            "  kind: PublicSiteSearchSource\n")
        tools = {t["name"]: t for t in self.read(d)[0]["tools"]}
        self.assertEqual(tools["Docs site"]["status"], "gap")


class ConfigSize(Tmp):
    def test_oversized_json_is_noted_not_silent(self):
        f = self.d / "huge.json"
        with open(f, "wb") as fh:
            fh.write(b'{"instructions": "')
            fh.truncate(aam.CONFIG_MAX_BYTES + 10)
        m = self.read(f)[0]
        self.assertEqual(m["asset"]["type"], "knowledge")
        self.assertTrue(any("not read as an agent config" in n for n in m["notes"]), m["notes"])

    def test_bundle_config_over_2mb_is_read(self):
        d = self.d / "gpt"
        d.mkdir()
        (d / "gpt.json").write_text(json.dumps({"name": "Big", "instructions": "x " * 1_200_000 + "TAIL",
                                                "conversation_starters": ["hi"]}))
        m = self.read(d)[0]
        self.assertEqual(m["asset"]["type"], "agent")
        self.assertTrue(m["instructions"]["text"].endswith("TAIL"))


class GptActionAuth(Tmp):
    def test_oauth_scopes_recorded(self):
        f = self.d / "gpt.json"
        f.write_text(json.dumps({"name": "g", "instructions": "i", "actions": [
            {"name": "cal", "authentication": {"type": "oauth", "scope": "cal.read"}}]}))
        t = self.read(f)[0]["tools"][0]
        self.assertEqual((t["auth"], t["auth_scopes"]), ("oauth", "cal.read"))


class CompareValuesRepeatedKeys(Tmp):
    def test_repeated_key_is_printed_and_recorded(self):
        art = self.d / "exports" / "claude" / "d.jsx"
        art.parent.mkdir(parents=True)
        art.write_text("const rows = [{region: 'West', v: 1}, {region: 'East', v: 2}, {region: 'North', v: 3}];")
        r = run("read-exports.py", self.d / "exports", "--out", self.d / "m", "--workdir", self.d / "w", cwd=self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        man = next((self.d / "m").glob("*.aam.json"))
        actual = self.d / "a.csv"
        actual.write_text("REGION,V\nWest,1\nWest,1\nEast,2\nNorth,3\n")
        r = run("compare-values.py", "--manifest", man, "--dataset", "rows", "--actual", actual,
                "--key", "region=REGION", "--map", "v=V", cwd=self.d)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("Keys repeated in Sigma", r.stdout)
        check = json.loads(man.read_text())["validation"]["value_checks"][-1]
        self.assertEqual(check["keys_repeated_in_sigma"], ["west"])


class BuilderInputErrors(Tmp):
    def setUp(self):
        super().setUp()
        f = self.d / "gpt.json"
        f.write_text(json.dumps({"name": "g", "instructions": "i", "description": 12345,
                                 "conversation_starters": ["hi"]}))
        self.read(f)
        r = run("read-exports.py", f, "--out", self.d / "m", "--workdir", self.d / "w", cwd=self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.man = next((self.d / "m").glob("*.aam.json"))

    def test_unreadable_instructions_and_bad_tools_file_are_clean_errors(self):
        bad = self.d / "tools.json"
        bad.write_text("{not json")
        for script, extra in (("build-agent-program.py", ["--source", "table:a:T", "--out", self.d / "p.py"]),
                              ("build-agent-spec.py", ["--table", "c:D.S.T", "--columns", "A", "--folder-id", "f",
                                                       "--out", self.d / "s.json"])):
            r = run(script, "--manifest", self.man, "--instructions-file", self.d / "missing.md", *extra, cwd=self.d)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)
            self.assertIn("missing.md", r.stderr)
            r = run(script, "--manifest", self.man, "--tools-file", bad, *extra, cwd=self.d)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)
            self.assertIn("not valid JSON", r.stderr)

    def test_non_string_description_in_manifest(self):
        m = json.loads(self.man.read_text())
        m["description"] = 12345
        self.man.write_text(json.dumps(m))
        r = run("build-agent-program.py", "--manifest", self.man, "--source", "table:a:T", "--out", self.d / "p.py",
                cwd=self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('set_agent_description("12345")', (self.d / "p.py").read_text())
        r = run("build-agent-spec.py", "--manifest", self.man, "--table", "c:D.S.T", "--columns", "A",
                "--folder-id", "f", "--out", self.d / "s.json", cwd=self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('"description": "12345"', (self.d / "s.json").read_text())



class LiveRoundFindings(Tmp):
    """Found by the live agent run (workstream I)."""

    def test_connector_inside_snake_case_tool_name(self):
        intents = [i["intent"] for i in aam.extract_tool_intents("Create a ticket with the create_jira_issue tool.")]
        self.assertIn("connector:jira", intents)

    def test_connector_mentioned_only_in_instructions_is_a_gap(self):
        d = self.d / "exports" / "claude" / "s"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("---\nname: s\n---\nPull the ticket history from the Zendesk connector.")
        m = self.read(d)[0]
        self.assertNotEqual(m["targets"]["sigma"]["fidelity"], "direct")
        self.assertTrue(any("zendesk" in g.lower() for g in m["targets"]["sigma"]["gaps"]), m["targets"]["sigma"]["gaps"])



class LiveDashboardFindings(Tmp):
    """Found by the live dashboard run (workstream C2)."""

    def manifest_for(self, js):
        art = self.d / "exports" / "claude" / "d.jsx"
        art.parent.mkdir(parents=True, exist_ok=True)
        art.write_text(js)
        r = run("read-exports.py", self.d / "exports", "--out", self.d / "m", "--workdir", self.d / "w", cwd=self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        return next((self.d / "m").glob("*.aam.json"))

    def compare(self, man, csv_text, *args):
        actual = self.d / "a.csv"
        actual.write_text(csv_text)
        return run("compare-values.py", "--manifest", man, "--dataset", "rows", "--actual", actual, *args, cwd=self.d)

    def test_text_fields_compare_as_text(self):
        man = self.manifest_for("const rows = [{rank: 1, brand: 'Samsung'}, {rank: 2, brand: 'LG'}, {rank: 3, brand: 'Sony'}];")
        r = self.compare(man, "RANK,BRAND\n1,Samsung\n2,LG\n3,Sony\n", "--key", "rank=RANK", "--map", "brand=BRAND")
        self.assertEqual(r.returncode, 0, r.stdout)
        r = self.compare(man, "RANK,BRAND\n1,Samsung\n2,LG\n3,Bose\n", "--key", "rank=RANK", "--map", "brand=BRAND")
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_composite_key(self):
        man = self.manifest_for("const rows = [{region: 'West', brand: 'LG', v: 1}, {region: 'West', brand: 'Sony', v: 2},"
                                " {region: 'East', brand: 'LG', v: 3}];")
        csv_ok = "REGION,BRAND,V\nWest,LG,1\nWest,Sony,2\nEast,LG,3\n"
        for key_args in (["--key", "region=REGION", "--key", "brand=BRAND"], ["--key", "region=REGION,brand=BRAND"]):
            r = self.compare(man, csv_ok, *key_args, "--map", "v=V")
            self.assertEqual(r.returncode, 0, r.stdout)
        r = self.compare(man, "REGION,BRAND,V\nWest,LG,1\nWest,Sony,9\nEast,LG,3\n",
                         "--key", "region=REGION", "--key", "brand=BRAND", "--map", "v=V")
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_readback_ignores_server_formatting(self):
        import tools
        sent = {"layout": "<page/>", "elements": [{"id": "t1", "kind": "table", "columns": []}]}
        got = {"layout": "<page/>\n", "elements": [{"id": "t1", "kind": "table", "columns": [], "order": 0}]}
        self.assertEqual(tools.compare_readback(sent, got), [])
        got["elements"][0]["kind"] = "chart"
        self.assertTrue(tools.compare_readback(sent, got))
        self.assertTrue(tools.compare_readback({"layout": "<a/>"}, {"layout": "<b/>"}))


if __name__ == "__main__":
    unittest.main()
