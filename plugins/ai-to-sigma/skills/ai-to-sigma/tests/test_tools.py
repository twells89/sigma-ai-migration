"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402
import cli_auth  # noqa: E402
import tools  # noqa: E402

GOOD = [
    {"toolId": "servicenow", "kind": "mcp-connector", "name": "ServiceNow", "connectorId": "abc123"},
    {"toolId": "playbook", "kind": "search-service", "connectionId": "c1", "path": ["DB", "S", "SVC"]},
    {"toolId": "log", "kind": "action", "name": "Log", "description": "Log a note",
     "steps": [{"kind": "effect", "effect": "insert-rows", "tableElementId": "t",
                "values": {"n": {"type": "agent-input", "inputName": "note"}}}]},
]


class Validate(unittest.TestCase):
    def test_good_tools_and_write_approval(self):
        out, errs, warns = tools.validate_tools(GOOD)
        self.assertEqual(errs, [])
        self.assertTrue(out[2]["requiresApproval"])
        self.assertTrue(tools.needs_code_rep(out))
        self.assertFalse(tools.needs_code_rep([out[2]]))

    def test_rejects(self):
        bad = [{"toolId": "x", "kind": "mcp-connector", "name": "X", "connectorId": "<fill me>"},
               {"toolId": "x", "kind": "warehouse-agent", "connectionId": "c", "path": "DB.S.A"},
               {"toolId": "y", "kind": "web-search"},
               {"toolId": "z", "kind": "action", "name": "Z", "description": "d", "requiresApproval": False,
                "steps": [{"kind": "effect", "effect": "delete-rows"}]}]
        _, errs, _ = tools.validate_tools(bad)
        joined = " ".join(errs)
        for needle in ["placeholder", "used twice", "path must be a list", "web-search", "requiresApproval: false"]:
            self.assertIn(needle, joined)


class Merge(unittest.TestCase):
    def test_merge_adds_tools_and_section_only(self):
        resp = json.loads((SKILL / "fixtures" / "workbook-get-response.json").read_text())
        out, errs, _ = tools.validate_tools(GOOD[:2])
        new, summary = tools.merge_agent_tools(resp["contents"], "Plugs Store Ops Coach", out)
        self.assertEqual(summary["added"], ["servicenow", "playbook"])
        agent = new["agents"][0]
        self.assertEqual([t["toolId"] for t in agent["tools"]], ["servicenow", "playbook"])
        self.assertIn('@tool("servicenow")', agent["instructions"])
        self.assertIn('@dataSource("u0l0oBNsZ6")', agent["instructions"])
        self.assertEqual(new["elements"], resp["contents"]["elements"])  # nothing else changed
        # idempotent: merging again replaces, and keeps one tools section
        again, s2 = tools.merge_agent_tools(new, "wtE9x0i9vE", out)
        self.assertEqual(s2["replaced"], ["servicenow", "playbook"])
        self.assertEqual(again["agents"][0]["instructions"].count("## Tools available"), 1)

    def test_unknown_agent(self):
        resp = json.loads((SKILL / "fixtures" / "workbook-get-response.json").read_text())
        with self.assertRaises(ValueError):
            tools.merge_agent_tools(resp["contents"], "nope", GOOD[:1])


class LiveShapes(unittest.TestCase):
    """Shapes confirmed against a live org on 2026-12-09 (refs/tools.md › Confirmed live)."""

    def setUp(self):
        self.resp = json.loads((SKILL / "fixtures" / "workbook-get-with-tools.json").read_text())

    def test_tools_section_does_not_repeat_the_name(self):
        sec = tools.tools_section([{"toolId": "gh", "kind": "mcp-connector", "name": "GitHub", "connectorId": "c"},
                                   {"toolId": "wa", "kind": "warehouse-agent", "connectionId": "c",
                                    "path": ["D", "S", "A"], "description": "Cortex agent for overtime"}])
        self.assertIn('- @tool("gh")\n', sec + "\n")
        self.assertNotIn("GitHub: GitHub", sec)
        self.assertIn('- @tool("wa"): Cortex agent for overtime', sec)

    def test_linked_input_table_is_its_own_kind(self):
        self.assertEqual(tools.element_kind({"kind": "input-table", "source": {"kind": "linked", "from": "t"}}),
                         "input-table:linked")
        self.assertEqual(tools.element_kind({"kind": "input-table", "source": {"kind": "empty"}}), "input-table")

    def test_manifest_records_all_tools_on_agent(self):
        new, summary = tools.merge_agent_tools(self.resp["contents"], "ag-1",
                                               [{"toolId": "t4", "kind": "search-service", "connectionId": "c",
                                                 "path": ["D", "S", "SVC"]}])
        self.assertEqual([e["toolId"] for e in tools.manifest_tool_entries(new, summary["agent"])],
                         ["t1", "t2", "t3", "t4"])

    def test_data_source_added_once_and_checked(self):
        new, summary = tools.merge_agent_tools(self.resp["contents"], "ag-1", [], data_sources=["chat", "tbl"])
        self.assertEqual(summary["added_sources"], ["chat"])
        self.assertEqual([d["elementId"] for d in new["agents"][0]["dataSources"]], ["tbl", "chat"])
        with self.assertRaises(ValueError):
            tools.merge_agent_tools(self.resp["contents"], "ag-1", [], data_sources=["nope"])

    def test_existing_tools_skips_actions(self):
        found = tools.existing_tools(self.resp)
        self.assertEqual([f["tool"]["kind"] for f in found], ["mcp-connector", "warehouse-agent"])
        self.assertEqual(found[0]["agent"], "Ops agent")

    def test_live_shapes_validate(self):
        _, errs, warns = tools.validate_tools(self.resp["contents"]["agents"][0]["tools"])
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_find_agent_tools_offline(self):
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "find-agent-tools.py"), "--from-file",
                            str(SKILL / "fixtures" / "workbook-get-with-tools.json"), "--kind", "mcp-connector"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("conn-inode-1", r.stdout)
        self.assertNotIn("CORTEX_AGENT", r.stdout)


class Readback(unittest.TestCase):
    def test_match_with_display_name_rewrite(self):
        sent = {"agents": [{"id": "a", "tools": [{"toolId": "t", "kind": "action"}]}],
                "elements": [{"id": "e", "kind": "table", "columns": [{"id": "c", "formula": "[T/ORDER_NUMBER]"}]}],
                "pages": [{"id": "p"}]}
        got = json.loads(json.dumps(sent))
        got["elements"][0]["columns"][0]["formula"] = "[T/Order Number]"
        self.assertEqual(tools.compare_readback(sent, got), [])
        got["agents"][0]["tools"] = []
        got["elements"][0]["columns"][0]["formula"] = "[T/Other]"
        probs = " ".join(tools.compare_readback(sent, got))
        self.assertIn("'tools' differs", probs)
        self.assertIn("columns differ", probs)


class CliAuth(unittest.TestCase):
    STATUS = ("Profile:   work (1)\nSource:    -p flag\nAuth type: oauth\n"
              "Org URL:   https://staging.example.io/my-org/\nAPI host:  api.staging.example.io\n"
              "Client ID: 2aa6…e640\nAuth:      OK (token acquired)\n")

    def test_parse_status(self):
        st = cli_auth.parse_status(self.STATUS)
        self.assertEqual((st["profile"], st["org"], st["api_host"], st["ok"]),
                         ("work (1)", "my-org", "api.staging.example.io", True))

    def test_parse_failed_and_env_base_url(self):
        st = cli_auth.parse_status("Profile:   environment\nBase URL:  https://aws-api.example.com\n"
                                   "Auth:      FAILED (Refresh failed)\n")
        self.assertFalse(st["ok"])
        self.assertEqual(st["api_host"], "aws-api.example.com")
        self.assertEqual(st["org"], "")


class Scripts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "tools.json").write_text(json.dumps(GOOD[:2]))

    def test_add_agent_tools_offline(self):
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "add-agent-tools.py"),
                            "--workbook-id", "wb1", "--agent", "Plugs Store Ops Coach",
                            "--tools-file", str(self.tmp / "tools.json"),
                            "--from-file", str(SKILL / "fixtures" / "workbook-get-response.json"),
                            "--out-dir", str(self.tmp / "updates")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        body = json.loads((self.tmp / "updates" / "wb1" / "after.json").read_text())
        self.assertEqual(set(body), {"contents", "documentVersion"})
        self.assertEqual(body["documentVersion"], 3)
        self.assertEqual(len(body["contents"]["agents"][0]["tools"]), 2)

    def test_versioned_rollback_copy_is_never_overwritten(self):
        out = self.tmp / "updates" / "wb1"
        out.mkdir(parents=True)
        (out / "before.v3.json").write_text("original")
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "add-agent-tools.py"),
                            "--workbook-id", "wb1", "--agent", "Plugs Store Ops Coach",
                            "--tools-file", str(self.tmp / "tools.json"),
                            "--from-file", str(SKILL / "fixtures" / "workbook-get-response.json"),
                            "--out-dir", str(self.tmp / "updates")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((out / "before.v3.json").read_text(), "original")
        self.assertTrue((out / "before.json").read_text().startswith("{"))

    def test_linked_input_table_warns_and_refuses(self):
        resp = json.loads((SKILL / "fixtures" / "workbook-get-response.json").read_text())
        resp["contents"]["elements"].append({"id": "lk", "kind": "input-table",
                                             "source": {"kind": "linked", "from": "x"}, "columns": []})
        got = self.tmp / "linked.json"
        got.write_text(json.dumps(resp))
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "add-agent-tools.py"),
                            "--workbook-id", "wb1", "--agent", "Plugs Store Ops Coach",
                            "--tools-file", str(self.tmp / "tools.json"), "--from-file", str(got),
                            "--out-dir", str(self.tmp / "updates"), "--apply"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("carried over from the parent", r.stdout)

    def test_get_warnings_block_apply(self):
        resp = json.loads((SKILL / "fixtures" / "workbook-get-response.json").read_text())
        self.assertEqual(tools.read_warnings(resp), [])
        resp["warnings"] = [{"summary": "Dropping series style on element `Lh-WlvLyYY`: not yet supported by the API."}]
        self.assertEqual(len(tools.read_warnings(resp)), 1)
        got = self.tmp / "get.json"
        got.write_text(json.dumps(resp))
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "add-agent-tools.py"),
                            "--workbook-id", "wb1", "--agent", "Plugs Store Ops Coach",
                            "--tools-file", str(self.tmp / "tools.json"), "--from-file", str(got),
                            "--out-dir", str(self.tmp / "updates"), "--apply"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("could not express", r.stderr)
        self.assertIn("Dropping series style", (self.tmp / "updates" / "wb1" / "summary.txt").read_text())

    def test_spec_workbook_name_separate_from_agent(self):
        ms = aam.read_paths([str(SKILL / "fixtures" / "chatgpt-gpt")], str(self.tmp / "w2"))
        mp = self.tmp / "m2.json"
        mp.write_text(json.dumps(ms[0]))
        out = self.tmp / "spec2.json"
        subprocess.run([sys.executable, str(SKILL / "scripts" / "build-agent-spec.py"), "--manifest", str(mp),
                        "--table", "c1:DB.S.T", "--columns", "A", "--folder-id", "f1", "--name", "Coach",
                        "--workbook-name", "Coach", "--out", str(out)], check=True, capture_output=True)
        spec = json.loads(out.read_text())
        self.assertEqual(spec["name"], "Coach")
        self.assertEqual(spec["contents"]["agents"][0]["name"], "Coach")

    def test_app_package_names_writeback_connection(self):
        ms = aam.read_paths([str(SKILL / "fixtures" / "artifacts")], str(self.tmp / "wa"))
        app = next(m for m in ms if m["asset"]["type"] == "artifact-app")
        mp = self.tmp / "app.json"
        mp.write_text(json.dumps(app))
        mapping = self.tmp / "map.json"
        mapping.write_text(json.dumps({"datasets": {}, "writeback": {"connectionId": "wb-conn", "schema": "DB.WRITE"}}))
        out = self.tmp / "eps"
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "app-package.py"), "--manifest", str(mp),
                            "--mapping", str(mapping), "--strip-data", "--allow-sensitive", "--out", str(out)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        prompt = (out / "prompt.md").read_text()
        self.assertIn("connection `wb-conn`, write-back schema `DB.WRITE`", prompt)
        inline = (out / "prompt-inline.md").read_text()
        self.assertIn("## Original source", inline)
        self.assertIn('"writeback"', inline)
        self.assertNotIn("attached source", inline)

    def test_mcp_formats(self):
        resp = json.loads((SKILL / "fixtures" / "workbook-get-response.json").read_text())
        mcp_get = self.tmp / "spec.json"
        mcp_get.write_text(json.dumps({"workbookId": "wb1", "document": resp["contents"]}))
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "add-agent-tools.py"), "--workbook-id", "wb1",
                            "--agent", "wtE9x0i9vE", "--tools-file", str(self.tmp / "tools.json"),
                            "--from-file", str(mcp_get), "--format", "mcp", "--out-dir", str(self.tmp / "u")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        body = json.loads((self.tmp / "u" / "wb1" / "after.json").read_text())
        self.assertEqual(set(body), {"workbookId", "document"})
        self.assertEqual(len(body["document"]["agents"][0]["tools"]), 2)
        ms = aam.read_paths([str(SKILL / "fixtures" / "chatgpt-gpt")], str(self.tmp / "w"))
        mp = self.tmp / "m.json"
        mp.write_text(json.dumps(ms[0]))
        out = self.tmp / "doc.json"
        subprocess.run([sys.executable, str(SKILL / "scripts" / "build-agent-spec.py"), "--manifest", str(mp),
                        "--table", "c1:DB.S.T", "--columns", "A", "--format", "mcp",
                        "--tools-file", str(self.tmp / "tools.json"), "--out", str(out)],
                       check=True, capture_output=True)
        doc = json.loads(out.read_text())
        self.assertEqual(set(doc), {"name", "description", "document"})
        self.assertEqual(len(doc["document"]["agents"][0]["tools"]), 2)

    def test_spec_with_tools(self):
        ms = aam.read_paths([str(SKILL / "fixtures" / "chatgpt-gpt")], str(self.tmp / "w"))
        mp = self.tmp / "m.json"
        mp.write_text(json.dumps(ms[0]))
        out = self.tmp / "spec.json"
        subprocess.run([sys.executable, str(SKILL / "scripts" / "build-agent-spec.py"), "--manifest", str(mp),
                        "--table", "c1:DB.S.T", "--columns", "A", "--folder-id", "f",
                        "--tools-file", str(self.tmp / "tools.json"), "--out", str(out)],
                       check=True, capture_output=True)
        agent = json.loads(out.read_text())["contents"]["agents"][0]
        self.assertEqual([t["kind"] for t in agent["tools"]], ["mcp-connector", "search-service"])
        self.assertIn('@tool("playbook")', agent["instructions"])
        self.assertNotIn("\n\n", agent["instructions"])

    def test_mcp_program_points_to_code_rep(self):
        ms = aam.read_paths([str(SKILL / "fixtures" / "chatgpt-gpt")], str(self.tmp / "w"))
        mp = self.tmp / "m.json"
        mp.write_text(json.dumps(ms[0]))
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "build-agent-program.py"), "--manifest", str(mp),
                            "--source", "table:inode1:Lines", "--tools-file", str(self.tmp / "tools.json"),
                            "--out", str(self.tmp / "p.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("add-agent-tools.py", r.stderr)
        self.assertNotIn("servicenow", (self.tmp / "p.py").read_text())

    def _compare_case(self, write_source=True):
        ex = self.tmp / "example"
        (ex / "exports").mkdir(parents=True)
        (ex / "results" / "manifests").mkdir(parents=True)
        if write_source:
            (ex / "exports" / "dash.jsx").write_text(
                'const regionSales = [\n  { region: "West", revenue: 10.5 },\n'
                '  { region: "East", revenue: 4.25 },\n  { region: "South", revenue: 7 },\n];\n')
        m = ex / "results" / "manifests" / "dash.aam.json"
        m.write_text(json.dumps({"asset": {"source": {"path": "exports/dash.jsx"}}}))
        (self.tmp / "actual.csv").write_text("REGION,REVENUE\nWest,10.5\nEast,4.25\nSouth,7\n")
        return subprocess.run([sys.executable, str(SKILL / "scripts" / "compare-values.py"),
                               "--manifest", str(m), "--dataset", "regionSales",
                               "--actual", str(self.tmp / "actual.csv"),
                               "--key", "region=REGION", "--map", "revenue=REVENUE"],
                              capture_output=True, text=True, cwd=str(self.tmp))

    def test_compare_values_finds_source_relative_to_manifest(self):
        r = self._compare_case()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Result: pass", r.stdout)

    def test_compare_values_says_when_source_is_missing(self):
        r = self._compare_case(write_source=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("exports/dash.jsx", r.stdout + r.stderr)
        self.assertIn("not found", r.stdout + r.stderr)


class Security(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_base_url_must_be_https(self):
        self.assertEqual(tools.checked_base_url("https://api.example.com/"), "https://api.example.com")
        self.assertEqual(tools.checked_base_url(""), "")
        for bad in ("http://api.example.com", "api.example.com", "https://user:pw@api.example.com"):
            with self.assertRaises(SystemExit):
                tools.checked_base_url(bad)

    def test_ids_and_profiles_checked(self):
        self.assertEqual(tools.checked_id("6d6338f3-4370"), "6d6338f3-4370")
        for bad in ("../x", "a/b", "", "id?x=1"):
            with self.assertRaises(SystemExit):
                tools.checked_id(bad)
        with self.assertRaises(ValueError):
            cli_auth.profile_token("--help")

    def test_declarative_agent_file_ref_stays_in_bundle(self):
        bundle = self.tmp / "bundle"
        bundle.mkdir()
        (bundle / "instr.txt").write_text("inside")
        (self.tmp / "secret.txt").write_text("outside")
        ok = aam.read_declarative_agent({"name": "A", "instructions": "$[file('instr.txt')]"},
                                        bundle / "a.json", bundle)
        self.assertEqual(ok.instructions, "inside")
        for ref in ("../secret.txt", str(self.tmp / "secret.txt")):
            a = aam.read_declarative_agent({"name": "A", "instructions": f"$[file('{ref}')]"},
                                           bundle / "a.json", bundle)
            self.assertNotIn("outside", a.instructions)

    def test_zip_slip_to_sibling_folder_is_skipped(self):
        import zipfile
        zp = self.tmp / "skill.zip"
        with zipfile.ZipFile(zp, "w") as zf:
            zf.writestr("s/SKILL.md", "---\nname: s\n---\nhi")
            zf.writestr("../evil.txt", "x")
        wd = self.tmp / "wd"
        wd.mkdir()
        aam.read_any(zp, wd)
        self.assertFalse((self.tmp / "evil.txt").exists())
        self.assertEqual([p.name for p in wd.iterdir() if p.is_file()], [])

    def test_app_package_refuses_unrelated_out_folder(self):
        ms = aam.read_paths([str(SKILL / "fixtures" / "artifacts")], str(self.tmp / "wa"))
        app = next(m for m in ms if m["asset"]["type"] == "artifact-app")
        mp = self.tmp / "app.json"
        mp.write_text(json.dumps(app))
        mapping = self.tmp / "map.json"
        mapping.write_text(json.dumps({"datasets": {}}))
        out = self.tmp / "keep"
        out.mkdir()
        (out / "important.txt").write_text("x")
        cmd = [sys.executable, str(SKILL / "scripts" / "app-package.py"), "--manifest", str(mp),
               "--mapping", str(mapping), "--allow-sensitive", "--out"]
        r = subprocess.run(cmd + [str(out)], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not an app package folder", r.stderr)
        self.assertTrue((out / "important.txt").exists())
        r = subprocess.run(cmd + [str(self.tmp / "pkg")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run(cmd + [str(self.tmp / "pkg")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)  # rerun over its own package is fine


if __name__ == "__main__":
    unittest.main()
