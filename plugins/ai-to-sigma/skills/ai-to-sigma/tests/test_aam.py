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

FX = SKILL / "fixtures"


def by_name(manifests):
    return {m["asset"]["name"]: m for m in manifests}


class Readers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.ms = by_name(aam.read_paths([str(FX)], cls.tmp))

    def test_all_sources_found(self):
        for n in ["renewal-risk-coach", "Account Health Analyst", "Support Escalation Helper", "Ops Daily Brief",
                  "qbr-prep", "pipeline-explainer", "revenue-dashboard", "forecast-app"]:
            self.assertIn(n, self.ms)

    def test_custom_gpt_actions_are_gaps(self):
        m = self.ms["Account Health Analyst"]
        self.assertEqual(m["targets"]["sigma"]["kind"], "sigma-agent")
        self.assertTrue(any("create_zendesk_ticket" in g for g in m["targets"]["sigma"]["gaps"]))
        classes = {k["file"]: k["class"] for k in m["knowledge"]}
        self.assertEqual(classes["usage_by_account.csv"], "structured")
        self.assertEqual(classes["churn_drivers.pdf"], "unstructured")
        self.assertEqual(len(m["conversation_starters"]), 3)

    def test_skill_scripts_flagged(self):
        m = self.ms["renewal-risk-coach"]
        self.assertTrue(any("score.py" in g for g in m["targets"]["sigma"]["gaps"]))
        self.assertIn("connector:salesforce", [i["intent"] for i in m["instructions"]["tool_intents"]])

    def test_plugin_mcp(self):
        tools = {t["name"]: t for t in self.ms["qbr-prep"]["tools"]}
        self.assertEqual(tools["gong"]["protocol"], "mcp")
        self.assertEqual(tools["local-notes"]["status"], "gap")

    def test_zip_skill(self):
        self.assertEqual(self.ms["pipeline-explainer"]["targets"]["sigma"]["fidelity"], "direct")

    def test_artifacts(self):
        d = self.ms["revenue-dashboard"]["artifact"]
        self.assertEqual(d["chart_libs"], ["recharts"])
        self.assertEqual([c["data"] for c in d["charts"]], ["revenueByRegion", "monthly"])
        app = self.ms["forecast-app"]
        self.assertEqual(app["asset"]["type"], "artifact-app")
        self.assertEqual(app["governance"]["sensitive_findings"][0]["kind"], "email_address")

    def test_no_platform_from_home_path(self):
        self.assertEqual(self.ms["revenue-dashboard"]["asset"]["source"]["platform"], "unknown")


class Data(unittest.TestCase):
    def test_extract_and_strip(self):
        src = (FX / "artifacts" / "revenue-dashboard.jsx").read_text()
        ds = aam.extract_datasets(src)
        self.assertEqual(ds["revenueByRegion"][0], {"region": "West", "revenue": 1240000, "orders": 3120})
        out, n = aam.strip_hardcoded_data(src, keep_rows=2)
        self.assertEqual(n, 2)
        self.assertNotIn("South", out)


class Spec(unittest.TestCase):
    def test_agent_spec_shape(self):
        tmp = Path(tempfile.mkdtemp())
        ms = aam.read_paths([str(FX / "chatgpt-gpt")], str(tmp))
        mp = tmp / "m.json"
        mp.write_text(json.dumps(ms[0]))
        out = tmp / "spec.json"
        subprocess.run([sys.executable, str(SKILL / "scripts" / "build-agent-spec.py"), "--manifest", str(mp),
                        "--table", "c1:DB.S.T", "--columns", "A,B", "--folder-id", "f1", "--out", str(out)],
                       check=True, capture_output=True)
        spec = json.loads(out.read_text())
        c = spec["contents"]
        self.assertEqual(set(spec), {"name", "folderId", "description", "contents"})
        self.assertEqual(c["agents"][0]["dataSources"], [{"kind": "table", "elementId": "src-1"}])
        self.assertNotIn("tools", c["agents"][0])  # read-only analyst omits tools entirely
        self.assertEqual(c["elements"][-1], {"id": "chat-1", "kind": "chat", "agentId": c["agents"][0]["id"]})
        self.assertEqual(c["elements"][0]["columns"][0]["formula"], "[T/A]")
        self.assertIsInstance(c["agents"][0]["greeting"], dict)


if __name__ == "__main__":
    unittest.main()
