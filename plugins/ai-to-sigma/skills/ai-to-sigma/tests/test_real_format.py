"""Readers against vendor-format fixtures (workstream A).

Run: python3 -m unittest tests.test_real_format   (from the skill folder)

Fixtures live in fixtures/real-format/<platform>/ and are cited in SOURCES.md.
Tests named test_bug_* document reader bugs found by this round; they are expected
to fail until the reader is fixed (the docstring has the one-line diagnosis).
"""
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402

RF = SKILL / "fixtures" / "real-format"
PLATFORMS = ["chatgpt", "claude", "copilot", "gemini"]

_spec = importlib.util.spec_from_file_location("validate_manifest", SKILL / "scripts" / "validate-manifest.py")
validate_manifest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(validate_manifest)


class Loaded:
    """Read every platform folder once; index manifests by fixture path (relative to real-format)."""
    _done = False

    @classmethod
    def load(cls):
        if cls._done:
            return
        cls.tmp = tempfile.mkdtemp()
        cls.all = []
        cls.index = {}
        for plat in PLATFORMS:
            for m in aam.read_paths([str(RF / plat)], cls.tmp):
                src = m["asset"]["source"]
                loc = src.get("archive") or src["path"]
                try:
                    key = str(Path(loc).resolve().relative_to(RF.resolve()))
                except ValueError:
                    key = loc
                cls.index.setdefault(key, []).append(m)
                cls.all.append((key, m))
        cls._done = True

    @classmethod
    def get(cls, key, name=None):
        cls.load()
        found = cls.index.get(key, [])
        if name:
            found = [m for m in found if m["asset"]["name"] == name]
        if not found:
            raise AssertionError(f"no manifest for fixture {key!r}" + (f" named {name!r}" if name else ""))
        return found[0]

    @classmethod
    def under(cls, prefix):
        cls.load()
        return [m for k, m in cls.all if k.startswith(prefix)]


def tools_of(m):
    return {t["name"]: (t["protocol"], t["status"]) for t in m["tools"]}


def know_of(m):
    return {k["file"]: (k["class"], k["target"]) for k in m["knowledge"]}


def gaps_text(m):
    return "\n".join(m["targets"]["sigma"]["gaps"])


def anywhere(m, *needles):
    """True if every needle appears in the gaps, notes or tool entries (never silently dropped)."""
    blob = json.dumps([m["targets"]["sigma"]["gaps"], m["notes"], m["tools"], m["knowledge"]])
    return all(n in blob for n in needles)


# ---------------------------------------------------------------------------
# Table of expectations, one test per fixture.
# keys: type, platform, kind, name, instr (substring), starters (count), owner, shared (list),
#       tools {name: (protocol, status)}, know {file: (class, target)}, fidelity, gaps_contain [..], note_contain [..]
# Attributes that expose a reader bug are left out here and covered by a test_bug_* test below.
# ---------------------------------------------------------------------------
GPT = dict(type="agent", platform="chatgpt-enterprise", kind="custom-gpt")
CLAUDE_SKILL = dict(type="skill", platform="claude")
DA = dict(type="agent", platform="microsoft-copilot", kind="declarative-agent")
GEM_SKILL = dict(type="skill", platform="google-gemini")

EXPECT = {
    # ---- ChatGPT
    "chatgpt/github-review-gpt/gpt.json": dict(GPT, name="Pull Request Reviewer", instr="getPullRequestDiff", starters=2,
        owner="gpt-owner-example", tools={"git_host_api": ("openapi", "gap")}, fidelity="partial",
        gaps_contain=["git_host_api"]),
    "chatgpt/calendar-oauth-gpt.json": dict(GPT, name="Meeting Planner", instr="calendar action", starters=1,
        tools={"calendar_api": ("openapi", "gap")}, fidelity="partial"),
    "chatgpt/crm-apikey-gpt.json": dict(GPT, name="Pipeline Lookup", instr="opportunities action",
        tools={"opportunities_api": ("openapi", "gap"), "accounts_api": ("openapi", "gap")}, fidelity="partial",
        gaps_contain=["opportunities_api", "accounts_api"]),
    "chatgpt/mixed-knowledge-gpt/gpt.json": dict(GPT, name="Policy and Metrics Helper", instr="uploaded knowledge files",
        tools={"code_interpreter": ("builtin", "review")}, fidelity="partial",
        know={"handbook.pdf": ("unstructured", "search-service"), "policy.docx": ("unstructured", "search-service"),
              "quarterly_metrics.xlsx": ("structured", "warehouse"), "orders.csv": ("structured", "warehouse"),
              "events.json": ("structured", "warehouse"), "config.json": ("unstructured", "search-service"),
              "notes_small.md": ("unstructured", "inline"), "kb_large.md": ("unstructured", "search-service"),
              "deck.pptx": ("unstructured", "search-service"), "helper.py": ("code", "review"),
              "diagram.png": ("unknown", "review"), "missing_listed.txt": ("unstructured", "inline")},
        gaps_contain=["orders.csv", "quarterly_metrics.xlsx", "handbook.pdf", "helper.py"]),
    "chatgpt/capabilities-all-gpt.json": dict(GPT, name="Research Companion", instr="Browse for current facts", starters=3,
        tools={"web_browsing": ("builtin", "gap"), "code_interpreter": ("builtin", "review"),
               "image_generation": ("builtin", "gap")}, fidelity="partial",
        gaps_contain=["web_browsing", "image_generation"]),
    "chatgpt/no-capabilities-gpt.json": dict(GPT, name="Plain Tone Editor", instr="plain, direct tone", starters=0,
        tools={}, fidelity="direct", gaps_contain=[]),
    "chatgpt/workspace-shared-gpt.json": dict(GPT, name="Onboarding Buddy", instr="onboarding questions", owner="gpt-owner-example"),
    "chatgpt/recipients-shared-gpt.json": dict(GPT, name="Release Notes Writer", instr="release notes",
        owner="gpt-owner-example", shared=["reader.one@example.com", "reader.two@example.com"]),
    "chatgpt/gizmo-wrapper-gpt.json": dict(GPT, name="Support Triage", instr="Classify each ticket", starters=1,
        owner="gpt-owner-example", tools={"web_browsing": ("builtin", "gap")}),
    "chatgpt/empty-instructions-gpt.json": dict(GPT, name="Draft Shell", instr="", starters=1, fidelity="manual",
        gaps_contain=["No instructions"]),
    # ---- Claude skills
    "claude/skills/data-cleanup-skill": dict(CLAUDE_SKILL, name="data-cleanup-skill", kind="skill",
        instr="scripts/clean.py", fidelity="partial",
        know={"assets/logo.png": ("unknown", "review"), "assets/report-template.md": ("unstructured", "inline"),
              "references/deep/types.md": ("unstructured", "inline"), "references/lookup.csv": ("structured", "warehouse"),
              "references/rules.md": ("unstructured", "inline"), "scripts/clean.py": ("code", "review"),
              "scripts/lib/helpers.py": ("code", "review")},
        gaps_contain=["scripts/clean.py", "scripts/lib/helpers.py", "references/lookup.csv"]),
    "claude/skills/minimal-skill": dict(CLAUDE_SKILL, name="minimal-skill", kind="skill", instr="Answer in one sentence",
        fidelity="direct", gaps_contain=[], know={}, tools={}),
    "claude/skills/no-frontmatter-skill": dict(CLAUDE_SKILL, name="no-frontmatter-skill", kind="skill",
        instr="Wrap customer questions", note_contain=["no frontmatter"]),
    "claude/skills/folded-description-skill": dict(CLAUDE_SKILL, name="folded-description-skill", kind="skill",
        instr="list of decisions", description="Summarizes meeting transcripts into decisions and action items. Use when the user pastes a transcript."),
    "claude/skills/connector-heavy-skill": dict(CLAUDE_SKILL, name="connector-heavy-skill", kind="skill",
        instr="Pull the account record", intents=["web_search", "connector:salesforce", "connector:zendesk", "connector:gong"],
        sensitive=["email_address"], gaps_contain=["web_search"]),
    # ---- Claude plugins
    "claude/plugins/multi-skill-plugin/skills/triage-tickets": dict(CLAUDE_SKILL, name="triage-tickets", kind="plugin-skill",
        instr="Rank tickets", owner="Example Org",
        tools={"docs-search": ("mcp", "review"), "events-stream": ("mcp", "review"), "local-tool": ("mcp", "gap")},
        gaps_contain=["docs-search", "events-stream", "local-tool"], note_contain=["multi-skill-plugin"]),
    "claude/plugins/multi-skill-plugin/skills/weekly-digest": dict(CLAUDE_SKILL, name="weekly-digest", kind="plugin-skill",
        instr="digest of five bullets", owner="Example Org",
        tools={"docs-search": ("mcp", "review"), "events-stream": ("mcp", "review"), "local-tool": ("mcp", "gap")},
        know={"references/style.md": ("unstructured", "inline")}),
    "claude/plugins/flat-mcp-plugin/skills/example-skill": dict(CLAUDE_SKILL, name="example-skill", kind="plugin-skill",
        instr="structure of a plugin skill", tools={"example-server": ("mcp", "review")},
        gaps_contain=["example-server"], note_contain=["flat-mcp-plugin"]),
    "claude/plugins/skills-only-plugin/skills/glossary": dict(CLAUDE_SKILL, name="glossary", kind="plugin-skill",
        instr="glossary in", tools={}, fidelity="direct", know={"references/terms.md": ("unstructured", "inline")}),
    # ---- Claude artifacts
    "claude/artifacts/recharts-sales-dashboard.jsx": dict(type="artifact-dashboard", platform="claude", kind="chat-artifact",
        name="recharts-sales-dashboard", art=dict(framework="react", chart_libs=["recharts"], network_calls=0),
        datasets={"salesByRegion": 4, "monthly": 3}, charts=[("recharts", "bar", "salesByRegion", "region", ["revenue"]),
                                                              ("recharts", "line", "monthly", "month", ["revenue"])],
        fidelity="partial", gaps_contain=["2 hardcoded dataset"]),
    "claude/artifacts/chartjs-plain.html": dict(type="artifact-dashboard", platform="claude", kind="chat-artifact",
        name="chartjs-plain", art=dict(framework="html", chart_libs=["chart.js"]), datasets={"rows": 3},
        charts=[("chart.js-or-similar", "bar", None, None, [])]),
    "claude/artifacts/d3-bubbles.html": dict(type="artifact-dashboard", platform="claude", kind="chat-artifact",
        name="d3-bubbles", art=dict(framework="html", chart_libs=["d3"]), datasets={"nodes": 3}),
    "claude/artifacts/status-badge.svg": dict(type="artifact-dashboard", platform="claude", kind="chat-artifact",
        name="status-badge", art=dict(framework="svg", chart_libs=[]), datasets={}),
    "claude/artifacts/expense-form.jsx": dict(type="artifact-app", platform="claude", kind="chat-artifact",
        name="expense-form", art=dict(framework="react", network_calls=0), fidelity="assisted", gaps_contain=["App UI code"]),
    "claude/artifacts/model-call-widget.jsx": dict(type="artifact-app", platform="claude", kind="chat-artifact",
        name="model-call-widget", art=dict(framework="react", network_calls=1), fidelity="assisted",
        gaps_contain=["network/model calls"]),
    # ---- Copilot Studio (formats the reader supports)
    "copilot/copilot-studio/clone-mcs-yaml/field-ops-agent/agent.mcs.yaml": dict(type="agent", platform="microsoft-copilot",
        kind="copilot-studio-agent", name="Field Ops Agent", instr="field operations questions",
        tools={"CheckInventory": ("power-platform", "gap")}, fidelity="partial",
        know={"runbook.pdf": ("unstructured", "search-service"), "sites.csv": ("structured", "warehouse")},
        gaps_contain=["2 topic(s)", "CheckInventory", "sites.csv", "runbook.pdf"]),
    # ---- Copilot declarative agents with a schema (reader detects these)
    "copilot/declarative-agent/scoped-capabilities/declarativeAgent.json": dict(DA, name="Scoped Knowledge Agent",
        instr="scoped sources only", starters=1,
        tools={"WebSearch": ("builtin", "gap"), "OneDriveAndSharePoint": ("m365-knowledge", "review"),
               "GraphConnectors": ("m365-knowledge", "review"), "CodeInterpreter": ("builtin", "review"),
               "Email": ("m365-knowledge", "review"), "Meetings": ("m365-knowledge", "review"),
               "TeamsMessages": ("m365-knowledge", "review"), "People": ("m365-knowledge", "review"),
               "ScenarioModels": ("builtin", "review"), "FutureCapabilityExample": ("builtin", "review")},
        fidelity="partial"),
    # ---- Gemini skills (zips) and agents
    "gemini/skills/expense-checker-skill.zip": dict(GEM_SKILL, name="expense-checker-skill", kind="skill",
        instr="Compare each line", fidelity="partial",
        know={"references/limits.csv": ("structured", "warehouse"), "references/policy.md": ("unstructured", "inline"),
              "scripts/check.py": ("code", "review")}, gaps_contain=["scripts/check.py", "references/limits.csv"],
        note_contain=["Unpacked from expense-checker-skill.zip"]),
    "gemini/skills/tone-guide-skill.zip": dict(GEM_SKILL, name="tone-guide-skill", kind="skill", instr="warm, plain tone",
        fidelity="direct", know={}, gaps_contain=[]),
    "gemini/skills/nested-zip-skill.zip": dict(GEM_SKILL, name="nested-zip-skill", kind="skill", instr="Summarize the pasted text",
        know={"references/notes.md": ("unstructured", "inline")}),
    "gemini/agents/enterprise-agent-capture.json": dict(type="agent", kind="custom-gpt", name="HR Policy Agent",
        instr="HR policy questions", starters=1, owner="agent-owner-example", shared=["group:all-employees"],
        tools={"web_browsing": ("builtin", "gap")}),
    "gemini/data-agents/bq-snake-case.json": dict(type="agent", platform="google-gemini", kind="bigquery-data-agent",
        name="orders_agent", instr="Revenue is the sum of order amount",
        note_contain=["example-project.sales.orders", "example-project.sales.customers"]),
    "gemini/data-agents/bq-published-context-only.json": dict(type="agent", platform="google-gemini",
        kind="bigquery-data-agent", name="Inventory Agent", instr="inventory questions",
        note_contain=["example-project.ops.inventory"]),
    "gemini/data-agents/a2a-agent-card.json": dict(type="interop", platform="google-gemini", kind="a2a-agent-card",
        name="Pricing Agent", fidelity="n/a", gaps_contain=["A2A card"]),
}

# Plugin tool-only assets and the per-version declarative agents are tested below with their own helpers.


def _check(tc, key, e):
    m = Loaded.get(key, e.get("name"))
    a, s = m["asset"], m["targets"]["sigma"]
    tc.assertEqual(a["type"], e["type"])
    if "platform" in e:
        tc.assertEqual(a["source"]["platform"], e["platform"])
    if "kind" in e:
        tc.assertEqual(a["source"]["kind"], e["kind"])
    if "name" in e:
        tc.assertEqual(a["name"], e["name"])
    if "instr" in e:
        tc.assertIn(e["instr"], m["instructions"]["text"])
        if e["instr"] == "":
            tc.assertEqual(m["instructions"]["text"], "")
    if "description" in e:
        tc.assertEqual(m["description"], e["description"])
    if "starters" in e:
        tc.assertEqual(len(m["conversation_starters"]), e["starters"])
        tc.assertEqual(len(m["validation"]["golden_prompts"]), e["starters"])
    if "owner" in e:
        tc.assertEqual(m["governance"]["owner"], e["owner"])
    if "shared" in e:
        tc.assertEqual(m["governance"]["shared_with"], e["shared"])
    if "tools" in e:
        tc.assertEqual(tools_of(m), e["tools"])
    if "know" in e:
        tc.assertEqual(know_of(m), e["know"])
    if "fidelity" in e:
        tc.assertEqual(s["fidelity"], e["fidelity"])
    for g in e.get("gaps_contain", []):
        tc.assertIn(g, gaps_text(m))
    if "gaps_contain" in e and not e["gaps_contain"]:
        tc.assertEqual(s["gaps"], [])
    for n in e.get("note_contain", []):
        tc.assertTrue(any(n in x for x in m["notes"]) or n in gaps_text(m), f"{n!r} not in notes or gaps")
    if "intents" in e:
        tc.assertEqual([i["intent"] for i in m["instructions"]["tool_intents"] if i["intent"] in e["intents"]], e["intents"])
    if "sensitive" in e:
        tc.assertEqual([f["kind"] for f in m["governance"]["sensitive_findings"]], e["sensitive"])
        tc.assertNotIn("example.com", json.dumps(m["governance"]["sensitive_findings"]))  # counts only, never values
    if "art" in e:
        for k, v in e["art"].items():
            tc.assertEqual(m["artifact"][k], v, k)
    if "datasets" in e:
        tc.assertEqual({d["name"]: d["rows"] for d in m["artifact"]["hardcoded_datasets"]}, e["datasets"])
    if "charts" in e:
        tc.assertEqual([(c["library"], c["type"], c["data"], c["x"], c["y"]) for c in m["artifact"]["charts"]], e["charts"])
    tc.assertEqual(s["status"], "planned")


class PerFixture(unittest.TestCase):
    """One generated test per fixture: type, platform, instructions, tools, knowledge, sharing, gaps."""


def _make(key, e):
    def t(self):
        _check(self, key, e)
    return t


for _key, _e in EXPECT.items():
    _n = "test_fixture_" + re.sub(r"[^a-z0-9]+", "_", _key.lower()).strip("_")
    setattr(PerFixture, _n, _make(_key, _e))


class PluginToolAssets(unittest.TestCase):
    def test_mcp_only_plugin_makes_one_tool_asset_per_server(self):
        ms = Loaded.index["claude/plugins/mcp-only-plugin"]
        self.assertEqual(sorted(m["asset"]["name"] for m in ms), ["browser-driver", "tracker"])
        for m in ms:
            self.assertEqual(m["asset"]["type"], "tool")
            self.assertEqual(m["asset"]["source"]["platform"], "claude")
            self.assertEqual(m["asset"]["source"]["kind"], "mcp-server")
            self.assertEqual(m["targets"]["sigma"]["kind"], "sigma-mcp-connector")
        tr = Loaded.get("claude/plugins/mcp-only-plugin", "tracker")
        self.assertEqual(tr["tools"][0]["url"], "https://mcp.tracker.example.com/mcp")
        self.assertEqual(tr["tools"][0]["transport"], "http")
        bd = Loaded.get("claude/plugins/mcp-only-plugin", "browser-driver")
        self.assertEqual(bd["tools"][0]["status"], "gap")
        self.assertEqual(bd["tools"][0]["transport"], "stdio")

    def test_credentials_never_exported_for_connectors(self):
        m = Loaded.get("claude/plugins/multi-skill-plugin/skills/triage-tickets")
        self.assertNotIn("EXAMPLE_TOKEN", json.dumps(m))  # env values from .mcp.json are not copied
        local = [t for t in m["tools"] if t["name"] == "local-tool"][0]
        self.assertEqual(local["auth"], "oauth-or-headers (never exported)")

    def test_multi_skill_plugin_has_both_skills(self):
        names = sorted(m["asset"]["name"] for m in Loaded.under("claude/plugins/multi-skill-plugin"))
        self.assertEqual(names, ["triage-tickets", "weekly-digest"])


class DeclarativeVersions(unittest.TestCase):
    """The nine official sample manifests, schema v1.0 to v1.9 (there is no 1.1)."""
    VERSIONS = ["1.0", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9"]
    OFFICIAL = {"WebSearch": ("builtin", "gap"), "GraphicArt": ("builtin", "gap"),
                "CodeInterpreter": ("builtin", "review"),
                "OneDriveAndSharePoint": ("m365-knowledge", "review"), "GraphConnectors": ("m365-knowledge", "review"),
                "TeamsMessages": ("m365-knowledge", "review"), "Email": ("m365-knowledge", "review"),
                "People": ("m365-knowledge", "review"), "Meetings": ("m365-knowledge", "review")}


def _version_test(v):
    def t(self):
        key = f"copilot/declarative-agent/v{v}/declarativeAgent.json"
        m = Loaded.get(key)
        raw = json.loads((RF / key).read_text())
        self.assertEqual(raw["version"], f"v{v}")
        self.assertEqual(m["asset"]["type"], "agent")
        self.assertEqual(m["asset"]["source"]["platform"], "microsoft-copilot")
        self.assertEqual(m["asset"]["source"]["kind"], "declarative-agent")
        self.assertEqual(m["asset"]["name"], raw["name"])
        self.assertEqual(m["instructions"]["text"], raw["instructions"])
        self.assertEqual(len(m["conversation_starters"]), len(raw["conversation_starters"]))
        tools = tools_of(m)
        # every declared capability and action is present, never silently dropped
        for cap in raw.get("capabilities", []):
            self.assertIn(cap["name"], tools, f"capability {cap['name']} dropped in v{v}")
        for act in raw.get("actions", []):
            self.assertEqual(tools[act["id"]], ("openapi-plugin", "gap"))
        for name, expected in DeclarativeVersions.OFFICIAL.items():
            if name in tools:
                self.assertEqual(tools[name], expected, name)
        self.assertEqual(len(tools), len(raw.get("capabilities", [])) + len(raw.get("actions", [])))
        self.assertEqual(m["targets"]["sigma"]["fidelity"], "partial")
        self.assertIn("repairsPlugin", gaps_text(m))
        self.assertIn("WebSearch", gaps_text(m))
    return t


for _v in DeclarativeVersions.VERSIONS:
    setattr(DeclarativeVersions, "test_schema_v" + _v.replace(".", "_"), _version_test(_v))


class DeclarativeV19(unittest.TestCase):
    def test_agent_skills_reference_is_noted_with_folder(self):
        m = Loaded.get("copilot/declarative-agent/v1.9/declarativeAgent.json")
        self.assertTrue(anywhere(m, "./skills/repair-lookup", "./skills/ticket-analysis"))

    def test_fixture_folders_have_plugin_manifest_for_actions(self):
        for v in DeclarativeVersions.VERSIONS:
            self.assertTrue((RF / f"copilot/declarative-agent/v{v}/repairs-hub-api-plugin.json").exists())


class AcrossFixtures(unittest.TestCase):
    def test_at_least_thirty_fixtures_and_each_is_read(self):
        Loaded.load()
        entries = set()
        for plat in PLATFORMS:
            for p in (RF / plat).rglob("*"):
                if p.is_file():
                    entries.add(p)
        self.assertGreaterEqual(len(entries), 30)
        # fixture units: every key the readers returned
        self.assertGreaterEqual(len(Loaded.index), 30)

    def test_no_reader_crashes_and_manifests_serialize(self):
        Loaded.load()
        for key, m in Loaded.all:
            json.dumps(m)
            self.assertEqual(m["aam_version"], "0.1")

    def test_manifests_with_instructions_validate(self):
        Loaded.load()
        for key, m in Loaded.all:
            errs = validate_manifest.check(m)
            if "empty-instructions" in key or "file-instructions-missing" in key:
                continue
            if m["asset"]["type"] in ("agent", "skill") and not m["instructions"]["text"].strip():
                continue  # reported through the other tests
            self.assertEqual(errs, [], key)

    def test_sources_md_cites_every_fixture_family(self):
        sources = (RF / "SOURCES.md").read_text()
        self.assertIn("https://", sources)
        for plat in PLATFORMS:
            for child in sorted((RF / plat).iterdir()):
                for p in sorted(child.iterdir()) if child.is_dir() else [child]:
                    self.assertTrue(p.name in sources or p.stem in sources or child.name in sources,
                                    f"{p.relative_to(RF)} not mentioned in SOURCES.md")

    def test_fixtures_have_no_guid_like_ids_or_secrets(self):
        guid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
        for p in RF.rglob("*"):
            if p.is_file() and p.suffix != ".zip" and p.suffix != ".png":
                self.assertIsNone(guid.search(p.read_text(errors="replace")), p)

    def test_unknown_class_knowledge_is_still_listed(self):
        m = Loaded.get("chatgpt/mixed-knowledge-gpt/gpt.json")
        self.assertIn("diagram.png", know_of(m))

    def test_listed_but_missing_knowledge_file_is_flagged(self):
        m = Loaded.get("chatgpt/mixed-knowledge-gpt/gpt.json")
        item = [k for k in m["knowledge"] if k["file"] == "missing_listed.txt"][0]
        self.assertIn("not in export", item["note"])

    def test_large_markdown_goes_to_search_not_inline(self):
        m = Loaded.get("chatgpt/mixed-knowledge-gpt/gpt.json")
        k = {x["file"]: x for x in m["knowledge"]}
        self.assertGreater(k["kb_large.md"]["bytes"], aam.INLINE_MAX_BYTES)
        self.assertEqual(k["kb_large.md"]["target"], "search-service")
        self.assertEqual(k["notes_small.md"]["target"], "inline")

    def test_zip_noise_is_not_read_as_knowledge(self):
        m = Loaded.get("gemini/skills/nested-zip-skill.zip")
        self.assertFalse([k for k in m["knowledge"] if "MACOSX" in k["file"] or k["file"].startswith(".")])

    def test_ids_are_unique_per_asset(self):
        Loaded.load()
        ids = [m["asset"]["id"] for _, m in Loaded.all]
        self.assertEqual(len(ids), len(set(ids)))

    def test_plugin_skill_instructions_are_verbatim_body(self):
        m = Loaded.get("claude/plugins/flat-mcp-plugin/skills/example-skill")
        body = (RF / "claude/plugins/flat-mcp-plugin/skills/example-skill/SKILL.md").read_text().split("---", 2)[2].strip()
        self.assertEqual(m["instructions"]["text"], body)
        self.assertEqual(m["instructions"]["skill_md"].split("real-format/")[-1],
                         "claude/plugins/flat-mcp-plugin/skills/example-skill/SKILL.md")

    def test_html_chart_artifacts_have_no_dashboard_gap_for_svg(self):
        m = Loaded.get("claude/artifacts/status-badge.svg")
        self.assertEqual(m["targets"]["sigma"]["kind"], "sigma-workbook")


# ---------------------------------------------------------------------------
# Bugs found by this round. These fail today; each docstring has the diagnosis.
# ---------------------------------------------------------------------------
class ReaderBugs(unittest.TestCase):
    # ---- Copilot
    def test_bug_declarative_agent_without_schema_detected_as_custom_gpt(self):
        """aam.py:detect_json: a declarative agent with only the required fields (no $schema/capabilities, as in the
        v1.9 reference example and the Agents Toolkit template) falls through to the 'custom-gpt' branch, so the platform
        is reported as chatgpt-enterprise."""
        for key in ("copilot/declarative-agent/minimal-required-fields/declarativeAgent.json",
                    "copilot/declarative-agent/app-package-file-instructions/declarativeAgent.json"):
            m = Loaded.get(key)
            self.assertEqual(m["asset"]["source"]["platform"], "microsoft-copilot", key)
            self.assertEqual(m["asset"]["source"]["kind"], "declarative-agent", key)

    def test_bug_file_instructions_not_resolved_for_app_package(self):
        """aam.py:detect_json + read_declarative_agent: because the agent is misdetected, `$[file('instruction.txt')]`
        is never resolved and the placeholder is stored as the instructions text."""
        m = Loaded.get("copilot/declarative-agent/app-package-file-instructions/declarativeAgent.json")
        self.assertIn("You tidy field notes", m["instructions"]["text"])

    def test_bug_missing_file_instructions_get_no_gap(self):
        """aam.py:read_declarative_agent/assess_target: when the `$[file()]` target is absent the placeholder string stays as
        the instructions text, so the asset is 'direct' with a non-empty instruction and no gap (only a note, and only on the
        declarative path); it should be 'manual' with a gap like an empty instruction."""
        m = Loaded.get("copilot/declarative-agent/file-instructions-missing/declarativeAgent.json")
        self.assertNotEqual(m["instructions"]["text"], "$[file('instruction.txt')]")
        self.assertNotEqual(m["targets"]["sigma"]["fidelity"], "direct")

    def test_bug_copilot_studio_mcs_yml_clone_not_read(self):
        """aam.py:read_any/read_copilot_studio: the extension clone writes `agent.mcs.yml` (and topics/*.mcs.yml);
        only `agent.mcs.yaml` is recognised, so each file becomes a junk 'knowledge' asset and no agent is found."""
        ms = Loaded.under("copilot/copilot-studio/clone-mcs-yml")
        agents = [m for m in ms if m["asset"]["type"] == "agent"]
        self.assertEqual([a["asset"]["name"] for a in agents], ["Campus Advisor"])
        a = agents[0]
        self.assertIn("Help students find courses", a["instructions"]["text"])
        self.assertIn("CreatePlannerTask", tools_of(a))
        self.assertIn("3 topic(s)", gaps_text(a))

    def test_bug_copilot_studio_sharepoint_knowledge_pointer_not_a_gap(self):
        """aam.py:read_copilot_studio: knowledge/*.mcs.yml SharePointSearchSource pointers are never read; refs say SharePoint
        knowledge must become a 'route through an M365 MCP connector' gap."""
        a = [m for m in Loaded.under("copilot/copilot-studio/clone-mcs-yml") if m["asset"]["type"] == "agent"]
        self.assertTrue(a)
        self.assertIn("SharePoint", gaps_text(a[0]))

    def test_bug_copilot_studio_settings_only_instructions_not_read(self):
        """aam.py:read_any: a clone whose instructions sit in settings.mcs.yml (configuration.agentSettings.instructions
        .segments) has no agent.mcs.yaml, so no agent asset is produced at all."""
        ms = Loaded.under("copilot/copilot-studio/clone-settings-instructions")
        agents = [m for m in ms if m["asset"]["type"] == "agent"]
        self.assertEqual(len(agents), 1)
        self.assertIn("friendly cooking assistant", agents[0]["instructions"]["text"])

    def test_bug_copilot_studio_solution_export_not_read(self):
        """aam.py:read_any: a Power Platform solution export (bots/, botcomponents/*.gpt.default/data) is not understood;
        every XML/data file becomes a junk 'knowledge' asset and the agent's instructions are lost."""
        for prefix in ("copilot/copilot-studio/solution-export/LookupSolution/",
                       "copilot/copilot-studio/solution-export/LookupSolutionZip.zip"):
            agents = [m for m in Loaded.under(prefix) if m["asset"]["type"] == "agent"]
            self.assertEqual(len(agents), 1, prefix)
            self.assertIn("Look up accounts and contacts", agents[0]["instructions"]["text"])
            self.assertIn("Find Contact", json.dumps(agents[0]["tools"]))
            self.assertIn("topic(s)", gaps_text(agents[0]))

    def test_bug_embedded_knowledge_files_dropped(self):
        """aam.py:read_declarative_agent: the EmbeddedKnowledge capability's `files` (v1.6+) are knowledge files but are never
        added to `knowledge`, so they are classified and gap-reported nowhere."""
        m = Loaded.get("copilot/declarative-agent/v1.9/declarativeAgent.json")
        files = know_of(m)
        self.assertEqual(files.get("file1.docx", (None,))[0], "unstructured")
        self.assertEqual(files.get("file2.csv", (None,))[0], "structured")

    def test_bug_capability_scope_dropped(self):
        """aam.py:read_declarative_agent: capability scoping (SharePoint items_by_url, connector connection_id, web `sites`,
        mailbox folders, Dataverse tables) is discarded; the tool entry says only 'knowledge is a pointer' so a migrator
        cannot tell which sites or connectors to route."""
        m = Loaded.get("copilot/declarative-agent/scoped-capabilities/declarativeAgent.json")
        self.assertTrue(anywhere(m, "https://example.sharepoint.com/sites/Policies", "ticketsConnector",
                                 "https://docs.example.com"))

    def test_bug_agent_level_settings_dropped(self):
        """aam.py:read_declarative_agent: v1.4 to v1.9 top-level settings (behavior_overrides.special_instructions
        .discourage_model_knowledge, disclaimer, editorial_answers, worker_agents, user_overrides, sensitivity_label,
        conversation-starter depends_on) are read nowhere, with no gap or note."""
        m = Loaded.get("copilot/declarative-agent/v1.9/declarativeAgent.json")
        for needle in ("discourage_model_knowledge", "disclaimer", "editorial_answers", "worker_agents"):
            self.assertTrue(anywhere(m, needle), f"{needle} not surfaced")

    def test_bug_unknown_capability_has_no_gap(self):
        """aam.py:read_declarative_agent: an unrecognised capability name becomes {'protocol': 'builtin', 'status': 'review'}
        with no reason (and Dataverse/ScenarioModels/EmailActions/MeetingActions/Fabric get the same empty entry), so
        the gap list cannot say what to do with them."""
        m = Loaded.get("copilot/declarative-agent/scoped-capabilities/declarativeAgent.json")
        t = [x for x in m["tools"] if x["name"] == "FutureCapabilityExample"][0]
        self.assertTrue(t.get("reason"))

    # ---- ChatGPT / hand-built config
    def test_bug_handbuilt_gemini_config_reported_as_chatgpt(self):
        """aam.py:read_custom_gpt hardcodes platform='chatgpt-enterprise' and read_paths only re-derives the platform for
        'agent-skills'/'unknown', so the hand-built Gemini Enterprise config that refs/sources/gemini.md prescribes is
        labelled ChatGPT even inside a gemini folder."""
        m = Loaded.get("gemini/agents/enterprise-agent-capture.json")
        self.assertEqual(m["asset"]["source"]["platform"], "google-gemini")

    def test_bug_gpt_workspace_sharing_dropped(self):
        """aam.py:read_custom_gpt: `sharing` given as a string (e.g. 'workspace') fails the isinstance(list) check and is
        dropped; sharing scope never reaches governance.shared_with."""
        m = Loaded.get("chatgpt/workspace-shared-gpt.json")
        self.assertTrue(m["governance"]["shared_with"] or anywhere(m, "workspace"))
        self.assertIn("workspace", json.dumps(m["governance"]) + json.dumps(m["notes"]))

    def test_bug_gpt_action_auth_type_dropped(self):
        """aam.py:read_custom_gpt: the action's authentication type (bearer, oauth, api_key, none) and OAuth scopes are not
        recorded on the tool, though the rebuild effort depends on it."""
        for key, auth in (("chatgpt/github-review-gpt/gpt.json", "bearer"), ("chatgpt/calendar-oauth-gpt.json", "oauth"),
                          ("chatgpt/crm-apikey-gpt.json", "api_key")):
            m = Loaded.get(key)
            self.assertIn(auth, json.dumps(m["tools"]), key)

    def test_bug_unknown_class_knowledge_has_no_gap(self):
        """aam.py:assess_target: knowledge with class 'unknown' (images, yaml specs, .mmd) adds no gap line, so such files
        are neither migrated nor reported."""
        m = Loaded.get("chatgpt/mixed-knowledge-gpt/gpt.json")
        self.assertIn("diagram.png", gaps_text(m))
        m = Loaded.get("claude/skills/data-cleanup-skill")
        self.assertIn("assets/logo.png", gaps_text(m))

    def test_bug_openapi_spec_listed_as_knowledge(self):
        """aam.py:read_custom_gpt: the action's OpenAPI file in the GPT folder is swept into `knowledge` as class 'unknown';
        it is the action schema, not knowledge, and should be attached to the tool."""
        m = Loaded.get("chatgpt/github-review-gpt/gpt.json")
        self.assertNotIn("openapi.yaml", know_of(m))

    # ---- Claude
    def test_bug_plugin_commands_agents_hooks_dropped(self):
        """aam.py:read_plugin_dir: `commands/`, `agents/` and `hooks/` in a plugin are never read or mentioned, and the
        skill still comes out fidelity 'direct' beyond its connector note."""
        m = Loaded.get("claude/plugins/flat-mcp-plugin/skills/example-skill")
        self.assertTrue(anywhere(m, "example-command") or "command" in json.dumps(m["notes"]).lower())
        self.assertTrue("reviewer" in json.dumps(m["notes"]) or "reviewer" in gaps_text(m))
        self.assertTrue("hook" in json.dumps(m["notes"]).lower() or "hook" in gaps_text(m).lower())

    def test_bug_stdio_only_connector_asset_marked_direct(self):
        """aam.py:assess_target (type 'tool'): fidelity is 'direct' whenever protocol is mcp, even when the server is a local
        stdio command flagged status 'gap'; the asset has no gap text either."""
        m = Loaded.get("claude/plugins/mcp-only-plugin", "browser-driver")
        self.assertNotEqual(m["targets"]["sigma"]["fidelity"], "direct")
        self.assertTrue(m["targets"]["sigma"]["gaps"])

    def test_bug_skill_allowed_tools_and_compatibility_dropped(self):
        """aam.py:read_skill_dir: Agent Skills frontmatter fields `allowed-tools`, `compatibility`, `license`, `metadata`
        are parsed and then discarded; pre-approved tools (Bash) are never listed as tools or gaps."""
        m = Loaded.get("claude/skills/data-cleanup-skill")
        self.assertTrue(anywhere(m, "Bash"))
        self.assertTrue(anywhere(m, "Python 3.11"))

    def test_bug_mermaid_artifact_not_recognized(self):
        """aam.py:ARTIFACT_EXT lacks .mmd/.mermaid, so a Mermaid diagram artifact is read as a generic 'knowledge' file
        (class unknown) with no artifact analysis or gap."""
        m = Loaded.get("claude/artifacts/flow.mmd")
        self.assertIn(m["asset"]["type"], ("artifact-dashboard", "artifact-app"))
        self.assertEqual(m["asset"]["source"]["kind"], "chat-artifact")

    def test_bug_html_table_data_not_detected(self):
        """aam.py:find_hardcoded_datasets only looks for JS array literals, so rows in a plain HTML <table> artifact are not
        found and the artifact is typed 'artifact-app' (UI code does not translate) instead of a dashboard/table with data."""
        m = Loaded.get("claude/artifacts/static-table.html")
        self.assertEqual(m["asset"]["type"], "artifact-dashboard")
        self.assertTrue(m["artifact"]["hardcoded_datasets"])

    def test_bug_react_chartjs_components_not_inventoried(self):
        """aam.py:find_charts: only `type: 'line'` literals are matched for Chart.js, so react-chartjs-2 components
        (<Line>, <Bar>) produce no chart entries."""
        m = Loaded.get("claude/artifacts/chartjs-react-usage.jsx")
        self.assertEqual([c["type"] for c in m["artifact"]["charts"]], ["line"])

    def test_bug_chartjs_alias_listed_twice(self):
        """aam.py:CHART_LIBS contains both 'chart.js' and 'chartjs', and 'react-chartjs-2' matches the second, so one
        library is listed under two names."""
        m = Loaded.get("claude/artifacts/chartjs-react-usage.jsx")
        self.assertEqual(m["artifact"]["chart_libs"], ["chart.js"])

    # ---- Gemini
    def test_bug_camel_case_data_agent_not_detected(self):
        """aam.py:detect_json/read_gemini_data_agent only know snake_case keys (published_context, data_analytics_agent,
        table_references, project_id); the camelCase JSON form of the same agent is read as a 'knowledge' file."""
        m = Loaded.get("gemini/data-agents/bq-camel-case.json")
        self.assertEqual(m["asset"]["type"], "agent")
        self.assertEqual(m["asset"]["source"]["kind"], "bigquery-data-agent")
        self.assertIn("Resolved means status is closed", m["instructions"]["text"])
        self.assertTrue(anywhere(m, "example-project.support.tickets"))

    def test_bug_looker_datasource_dropped(self):
        """aam.py:read_gemini_data_agent: only datasource_references.bq is read; Looker explores and Looker Studio sources
        are dropped with no gap and fidelity 'direct', though Sigma cannot query them."""
        for key, needle in (("gemini/data-agents/looker-datasource.json", "sales_model"),
                            ("gemini/data-agents/looker-studio-datasource.json", "studio_datasource_example")):
            m = Loaded.get(key)
            self.assertTrue(anywhere(m, needle), key)
            self.assertNotEqual(m["targets"]["sigma"]["fidelity"], "direct", key)

    def test_bug_data_agent_python_option_dropped(self):
        """aam.py:read_gemini_data_agent: options.analysis.python.enabled (advanced Python analysis) is ignored; it should be
        a review item like ChatGPT's code interpreter."""
        m = Loaded.get("gemini/data-agents/bq-snake-case.json")
        self.assertTrue(anywhere(m, "python") or anywhere(m, "Python"))


if __name__ == "__main__":
    unittest.main()
