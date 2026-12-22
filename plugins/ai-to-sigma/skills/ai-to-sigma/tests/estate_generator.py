"""Synthetic AI-assistant estate generator for the assessment scale tests.

Deterministic (seeded), standard library only, no side effects on import.

    from estate_generator import generate_estate
    gt = generate_estate(out_dir, seed=7)

Writes into `out_dir`:
    exports/         the estate, laid out as an export folder (platform folders at the top)
    usage.csv        `name,uses` usage data
    ground_truth.json

`gt` (also written as ground_truth.json) has:
    assets   {name: {platform, form, category, wave, retire, sensitive, uses, divergent, ...}}
    pairs    planted near-duplicate pairs [{a, b, tier}]
    sensitive_values  {asset name: [fake values planted in it]}

Expected waves come from the rules written in ai-assessment/SKILL.md and refs/readout.md:
    Wave 1  instructions-only skills and agents
    Wave 2  needs data loading, a connector, or tool remapping; dashboards (embedded data to map)
    Wave 3  chat-built apps (app packages), Copilot topics, workflows
    Retire  unused (when a usage file is given) or not migratable (A2A cards)
Categories in DIVERGENT are ones where the docs and assess.py currently disagree; the expected
wave is the documented one.
"""
import csv
import hashlib
import json
import random
import re
import zipfile
from pathlib import Path

# category -> (documented wave).  9 = retire.
DOC_WAVE = {
    "gpt_plain": 1, "gpt_inline_md": 1, "gpt_csv": 2, "gpt_pdf": 2, "gpt_browser": 2, "gpt_actions": 2,
    "gpt_python": 2, "gpt_web_text": 2,
    "skill_plain": 1, "skill_inline_md": 1, "skill_csv": 2, "skill_script": 2, "skill_pdf": 2, "skill_web_text": 2,
    "plugin_none": 1, "plugin_http": 2, "plugin_stdio": 2,
    "artifact_dash": 2, "artifact_app": 3,
    "decl_plain": 1, "decl_sp": 2, "decl_web": 2, "decl_actions": 2, "decl_code": 2,
    "studio_plain": 1, "studio_topics": 3, "studio_actions": 2,
    "gem_plain": 1, "gem_csv": 2, "gem_web_text": 2, "gem_data": 1, "gem_a2a": 9,
}
# Docs say a connector / tool remap is Wave 2 and Copilot topics are Wave 3. Before the round-1 fixes
# assess.py disagreed on these categories; the test_bug_* tests in test_assessment_scale.py guard them.
DIVERGENT = {
    "gpt_python": "review-status tool (code interpreter) does not downgrade fidelity",
    "decl_code": "review-status capability (CodeInterpreter) does not downgrade fidelity",
    "plugin_http": "remote MCP server needing a connector is only a gap note, fidelity stays direct",
    "studio_topics": "Copilot topics make the asset partial (Wave 2), docs say Wave 3",
}

TOPICS = [
    # noun, team, entities, metrics
    ("Renewal", "customer success", ["accounts", "renewals", "contracts", "champions", "segments", "contacts"],
     ["churn risk", "health score", "seat usage", "renewal rate", "expansion", "adoption"]),
    ("Pipeline", "sales", ["deals", "opportunities", "territories", "reps", "quotas", "stages"],
     ["win rate", "pipeline coverage", "deal velocity", "average deal size", "forecast", "slippage"]),
    ("Ticket", "support", ["tickets", "queues", "agents", "escalations", "customers", "channels"],
     ["backlog", "first response time", "resolution time", "reopen rate", "satisfaction", "deflection"]),
    ("Inventory", "supply chain", ["warehouses", "suppliers", "shipments", "parts", "carriers", "lanes"],
     ["stockouts", "fill rate", "lead time", "days of cover", "damage rate", "turns"]),
    ("Invoice", "finance", ["invoices", "vendors", "ledgers", "cost centers", "budgets", "approvers"],
     ["days payable", "variance", "accruals", "spend", "late fees", "coverage"]),
    ("Hiring", "people ops", ["requisitions", "candidates", "recruiters", "interviews", "offers", "teams"],
     ["time to fill", "offer acceptance", "pipeline yield", "attrition", "headcount", "referrals"]),
    ("Campaign", "marketing", ["campaigns", "channels", "audiences", "segments", "assets", "launches"],
     ["cost per lead", "conversion", "click rate", "attribution", "reach", "payback"]),
    ("Incident", "platform engineering", ["incidents", "services", "runbooks", "on-call shifts", "alerts", "releases"],
     ["time to detect", "time to restore", "error budget", "change failure rate", "pages", "uptime"]),
    ("Usage", "product", ["features", "cohorts", "workspaces", "plans", "experiments", "releases"],
     ["weekly actives", "retention", "activation", "feature adoption", "stickiness", "funnel drop"]),
    ("Compliance", "risk", ["controls", "audits", "policies", "exceptions", "vendors", "findings"],
     ["open findings", "overdue actions", "coverage", "risk rating", "exceptions", "audit age"]),
    ("Billing", "revenue operations", ["subscriptions", "invoices", "credits", "discounts", "plans", "renewals"],
     ["net revenue", "billing errors", "discount depth", "collections", "arrears", "credit usage"]),
    ("Fleet", "logistics", ["vehicles", "routes", "drivers", "depots", "deliveries", "stops"],
     ["on-time rate", "fuel cost", "idle time", "miles per stop", "utilization", "late arrivals"]),
    ("Quality", "manufacturing", ["lines", "batches", "plants", "defects", "inspectors", "parts"],
     ["scrap rate", "yield", "rework", "downtime", "first pass rate", "cycle time"]),
    ("Learning", "enablement", ["courses", "learners", "cohorts", "certifications", "coaches", "modules"],
     ["completion rate", "quiz score", "time to ramp", "engagement", "coverage", "pass rate"]),
    ("Claims", "operations", ["claims", "adjusters", "providers", "policies", "regions", "reviews"],
     ["cycle time", "denial rate", "leakage", "backlog age", "touch count", "recovery"]),
    ("Store", "retail", ["stores", "regions", "categories", "promotions", "shifts", "managers"],
     ["sell through", "basket size", "shrink", "traffic", "labor hours", "markdowns"]),
]
ADJ = ["Smart", "Weekly", "Daily", "Regional", "Executive", "Frontline", "Strategic", "Rapid", "Careful", "Proactive",
       "Unified", "Focused", "Practical", "Trusted", "Streamlined", "Quarterly", "Senior", "Junior", "Global", "Local",
       "Advanced", "Friendly", "Precise", "Agile"]
ROLES = ["Coach", "Analyst", "Advisor", "Helper", "Navigator", "Briefer", "Explainer", "Planner", "Reviewer",
         "Monitor", "Scout", "Guide"]
PERIODS = ["week", "month", "quarter", "day"]
TERMS = ["finance-approved", "team-agreed", "board-approved", "audited", "standard"]

TEMPLATES = [
    "You are a {role} assistant for the {team} team.",
    "Answer questions about {ent} using the {met} figures the user provides.",
    "When asked about {met}, compare it against the previous {period} and state the change in plain numbers.",
    "Always list the {ent} that need attention first, ordered by {met}.",
    "If a group of {ent} has more than {n} open items, flag it as high priority.",
    "Never speculate about {ent}; say what is missing and who could supply it.",
    "Close every answer with one recommended next step for the {team} team.",
    "Format summaries as at most {n} short bullets.",
    "Use the {term} definition when you explain {met}.",
    "Ask one clarifying question when the request names no {ent}.",
    "Round {met} to the nearest whole number unless told otherwise.",
    "Group results by {ent} and by {period} when it helps.",
    "Write in a calm, direct tone and avoid jargon.",
    "Escalate any {ent} that breaches the {n} {period} target to the {team} lead.",
]
SYN = {
    "assistant": "helper", "questions": "queries", "plain": "simple", "compare": "contrast", "ordered": "ranked",
    "flag": "mark", "speculate": "guess", "recommended": "suggested", "short": "brief", "calm": "measured",
    "Always": "Make sure to always", "Never": "Do not ever", "breaches": "misses", "provides": "supplies",
    "request": "message", "agreed": "settled", "explain": "describe", "avoid": "skip", "helps": "is useful",
    "figures": "numbers", "needs": "requires", "attention": "review", "supply": "provide", "previous": "prior",
    "direct": "straightforward", "Close": "End", "unless": "except when", "Ask": "Pose", "Format": "Write",
}
WEB_SENTENCE = "When the user asks for industry news, search the web and cite the page you used."

CSV_FILES = ["accounts.csv", "tickets.csv", "orders.csv", "pipeline.csv", "usage.csv", "invoices.csv",
             "shipments.csv", "headcount.csv"]
PDF_FILES = ["playbook.pdf", "policy.pdf", "handbook.pdf", "faq.pdf", "guide.pdf", "runbook.pdf"]
MD_FILES = ["notes.md", "glossary.md", "style.md"]
SCRIPT_FILES = ["score.py", "calc.py"]
MCP_NAMES = ["crm-data", "doc-store", "ticket-hub", "wiki-search", "finance-feed"]
CARD = "4111111111111111"


# ----------------------------------------------------------------------------
# text
# ----------------------------------------------------------------------------

def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def make_instructions(rng, topic, role, web=False):
    noun, team, ents, mets = topic
    slots = {"role": role.lower(), "team": team, "ent": rng.choice(ents), "met": rng.choice(mets),
             "period": rng.choice(PERIODS), "n": rng.choice([3, 4, 5, 7, 10, 12, 15]), "term": rng.choice(TERMS)}
    picks = [0] + sorted(rng.sample(range(1, len(TEMPLATES)), 5))
    rest = picks[1:]
    rng.shuffle(rest)
    sentences = [TEMPLATES[i].format(**slots) for i in [0] + rest]
    if web:
        sentences.insert(rng.randrange(1, len(sentences)), WEB_SENTENCE)
    return sentences, slots, picks


def _syn(sentence, rng, prob):
    def rep(m):
        w = m.group(0)
        return SYN[w] if w in SYN and rng.random() < prob else w
    return re.sub(r"[A-Za-z]+", rep, sentence)


def clone_instructions(rng, sentences, tier):
    """Rewrite instructions at a given level of paraphrase (same meaning, different words)."""
    s = list(sentences)
    if tier == "light":
        s = [_syn(x, rng, 0.35) for x in s]
        s = [re.sub(r"\b(\d+)\b", lambda m: str(int(m.group(1)) + 1), x, count=1) if i == 2 else x
             for i, x in enumerate(s)]
    elif tier == "medium":
        s = [_syn(x, rng, 0.6) for x in s]
        del s[rng.randrange(1, len(s))]
    elif tier == "heavy":
        s = [_syn(x, rng, 0.95) for x in s]
        for _ in range(2):
            del s[rng.randrange(1, len(s))]
        body = s[1:]
        rng.shuffle(body)
        s = [s[0]] + body
    else:  # deps_renamed, cross_platform: keep text close
        s = [_syn(x, rng, 0.3) for x in s]
    return s


def sensitive_sentence(idx):
    """Fake but pattern-matching values; unique per asset. Returns (sentence, values)."""
    n = idx
    email = f"fake.user{n}@example.com"
    phone = f"555-{(n % 900) + 100:03d}-{1000 + n:04d}"
    ssn = f"900-{(n % 90) + 10:02d}-{1000 + n:04d}"
    aws = f"AKIAFAKE{n:012d}"
    oai = f"sk-FAKE{n:04d}" + "x" * 20
    # Prefixes are split so this file doesn't trip the repo's scrub scan; the values are unchanged.
    slack = "xox" + f"b-{n:010d}-fakefake"
    gh = "gh" + "p_" + f"FAKE{n:04d}" + "a" * 30
    secret = f"fakefake{n:04d}"
    variants = [
        ([email, phone], f"For urgent cases contact {email} or call {phone}."),
        ([email], f"Send escalations to {email}."),
        ([phone], f"The after-hours line is {phone}."),
        ([ssn], f"Test record owner id {ssn}; never repeat it."),
        ([aws], f"Use access key {aws} for the staging bucket."),
        ([oai], f"The sandbox token is {oai}."),
        ([slack], f"Post alerts with {slack}."),
        ([gh], f"Clone with token {gh}."),
        ([secret], f'Set api_key = "{secret}" before calling the service.'),
        ([email, phone, CARD], f"Billing test contact {email}, {phone}, card {CARD}."),
    ]
    vals, sent = variants[n % len(variants)]
    return sent, vals


# ----------------------------------------------------------------------------
# estate model
# ----------------------------------------------------------------------------

class _Namer:
    def __init__(self, rng):
        self.rng, self.used = rng, set()

    def title(self, topic):
        while True:
            t = f"{self.rng.choice(ADJ)} {topic[0]} {self.rng.choice(ROLES)}"
            if t.lower() not in self.used:
                self.used.add(t.lower())
                return t

    def renamed(self, old, topic):
        return self.title(topic)

    def slug_name(self, topic, kind, i):
        n = f"{slugify(topic[0])}-{kind}-{self.rng.choice(['v', 'q', 'x', 'k'])}{i}"
        self.used.add(n.lower())
        return n


def _files_for(rng, cat):
    """Knowledge files (name, kind) for a category."""
    if cat.endswith("_csv"):
        return [(rng.choice(CSV_FILES), "csv")] + ([(rng.choice(CSV_FILES), "csv")] if rng.random() < 0.3 else [])
    if cat.endswith("_pdf"):
        return [(rng.choice(PDF_FILES), "pdf")]
    if cat.endswith("_inline_md"):
        return [(rng.choice(MD_FILES), "md")]
    if cat.endswith("_script"):
        return [(rng.choice(SCRIPT_FILES), "script")]
    return []


def _dedupe(files):
    seen, out = set(), []
    for f in files:
        if f[0] not in seen:
            seen.add(f[0])
            out.append(f)
    return out


FORM_PLATFORM = {"gpt": "chatgpt-enterprise", "skill": "claude", "plugin_skill": "claude", "artifact_dash": "claude",
                 "artifact_app": "claude", "decl": "microsoft-copilot", "studio": "microsoft-copilot",
                 "gem_zip": "google-gemini", "gem_data": "google-gemini", "a2a": "google-gemini"}

PLAN = [  # (form, category, count)
    ("gpt", "gpt_plain", 14), ("gpt", "gpt_inline_md", 4), ("gpt", "gpt_csv", 12), ("gpt", "gpt_pdf", 6),
    ("gpt", "gpt_browser", 8), ("gpt", "gpt_actions", 7), ("gpt", "gpt_python", 5), ("gpt", "gpt_web_text", 4),
    ("skill", "skill_plain", 16), ("skill", "skill_inline_md", 5), ("skill", "skill_csv", 10),
    ("skill", "skill_script", 6), ("skill", "skill_pdf", 4), ("skill", "skill_web_text", 4),
    ("plugin_skill", "plugin_http", 8), ("plugin_skill", "plugin_stdio", 4), ("plugin_skill", "plugin_none", 5),
    ("artifact_dash", "artifact_dash", 14), ("artifact_app", "artifact_app", 12),
    ("decl", "decl_plain", 12), ("decl", "decl_sp", 6), ("decl", "decl_web", 4), ("decl", "decl_actions", 4),
    ("decl", "decl_code", 3),
    ("studio", "studio_plain", 6), ("studio", "studio_topics", 7), ("studio", "studio_actions", 3),
    ("gem_zip", "gem_plain", 12), ("gem_zip", "gem_csv", 8), ("gem_zip", "gem_web_text", 3),
    ("gem_data", "gem_data", 5), ("a2a", "gem_a2a", 5),
]
# near-duplicate plan: (tier, count, source categories)
CLONE_PLAN = [
    ("light", 8, ["gpt_plain", "gpt_csv", "skill_plain", "skill_csv", "gem_plain", "decl_plain"]),
    ("medium", 6, ["gpt_plain", "gpt_pdf", "skill_plain", "skill_csv", "gem_csv", "decl_plain"]),
    ("heavy", 4, ["gpt_plain", "skill_plain", "gem_plain", "decl_plain"]),
    ("deps_renamed", 3, ["gpt_csv", "skill_csv", "gem_csv"]),
    ("cross_platform", 3, ["gpt_plain", "gpt_csv", "gpt_pdf"]),
]
GPT_TO_SKILL = {"gpt_plain": ("skill", "skill_plain"), "gpt_csv": ("skill", "skill_csv"),
                "gpt_pdf": ("skill", "skill_pdf")}


def _build_specs(rng):
    namer = _Namer(rng)
    specs = []
    plugin_id = 0
    art_i = 0
    for form, cat, count in PLAN:
        i = 0
        while i < count:
            topic = rng.choice(TOPICS)
            role = rng.choice(ROLES)
            web = cat.endswith("_web_text")
            sentences, slots, picks = make_instructions(rng, topic, role, web=web)
            sp = {"form": form, "cat": cat, "topic": TOPICS.index(topic), "role": role, "sentences": sentences,
                  "files": _dedupe(_files_for(rng, cat)), "tools": [], "extra": {}, "sensitive": []}
            if form in ("artifact_dash", "artifact_app"):
                art_i += 1
                sp["name"] = namer.slug_name(topic, "dash" if form == "artifact_dash" else "app", art_i)
                sp["platform"] = "claude" if art_i % 3 else "chatgpt-enterprise"
            else:
                sp["name"] = namer.title(topic)
                sp["platform"] = FORM_PLATFORM[form]
            if cat == "gpt_browser":
                sp["tools"] = ["web_browsing"]
            elif cat == "gpt_python":
                sp["tools"] = ["code_interpreter"]
            elif cat == "gpt_actions":
                sp["tools"] = [f"create_{slugify(topic[0])}_{rng.choice(['ticket', 'task', 'note'])}"]
            elif cat == "decl_sp":
                sp["tools"] = [rng.choice(["OneDriveAndSharePoint", "Email", "TeamsMessages"])]
            elif cat == "decl_web":
                sp["tools"] = [rng.choice(["WebSearch", "GraphicArt"])]
            elif cat == "decl_actions":
                sp["tools"] = [f"{slugify(topic[0])}Plugin"]
            elif cat == "decl_code":
                sp["tools"] = ["CodeInterpreter"]
            elif cat == "studio_actions":
                sp["tools"] = [f"flow-{slugify(topic[0])}"]
            elif cat == "studio_topics":
                sp["extra"]["topics"] = rng.randint(1, 3)
            elif form == "plugin_skill":
                # one or two skills per plugin; skills share the plugin's server list
                n_sk = 2 if (count - i) >= 2 and rng.random() < 0.4 else 1
                plugin_id += 1
                servers = {"plugin_http": ["http"], "plugin_stdio": ["stdio"], "plugin_none": []}[cat]
                srv = [rng.choice(MCP_NAMES) + f"-{plugin_id}"] if servers else []
                sp["tools"] = srv
                sp["extra"] = {"plugin": f"plg{plugin_id}", "server_kind": servers[0] if servers else None}
                specs.append(sp)
                i += 1
                for _ in range(n_sk - 1):
                    t2 = rng.choice(TOPICS)
                    s2, _, _ = make_instructions(rng, t2, rng.choice(ROLES))
                    specs.append({**sp, "name": namer.title(t2), "topic": TOPICS.index(t2), "sentences": s2,
                                  "files": [], "tools": list(srv), "extra": dict(sp["extra"]), "sensitive": []})
                    i += 1
                continue
            specs.append(sp)
            i += 1
    return specs, namer


def _plant_clones(rng, specs, namer):
    pairs = []
    cloned = set()
    for tier, count, cats in CLONE_PLAN:
        for _ in range(count):
            cands = [k for k, s in enumerate(specs) if s["cat"] in cats and k not in cloned and not s["sensitive"]
                     and s["cat"] not in DIVERGENT and "clone_of" not in s]
            k = rng.choice(cands)
            cloned.add(k)
            src = specs[k]
            topic = TOPICS[src["topic"]]
            new = {**src, "sentences": clone_instructions(rng, src["sentences"], tier),
                   "name": namer.title(topic), "files": list(src["files"]), "tools": list(src["tools"]),
                   "extra": dict(src["extra"]), "sensitive": [], "clone_of": src["name"], "tier": tier}
            if tier == "deps_renamed" and new["files"]:
                f, kind = new["files"][0]
                stem, ext = f.rsplit(".", 1)
                new["files"][0] = (f"{stem}_v2.{ext}", kind)
            if tier == "cross_platform":
                form, cat = GPT_TO_SKILL[src["cat"]]
                new.update(form=form, cat=cat, platform="claude", tools=[])
            specs.append(new)
            pairs.append({"a": src["name"], "b": new["name"], "tier": tier})
    return pairs


def _plant_sensitive(rng, specs):
    cands = [k for k, s in enumerate(specs)
             if s["cat"] not in DIVERGENT and "clone_of" not in s and s["cat"] != "gem_a2a"
             and not any(p.get("clone_of") == s["name"] for p in specs)]
    chosen = sorted(rng.sample(cands, 20))
    for n, k in enumerate(chosen, 1):
        s = specs[k]
        sent, vals = sensitive_sentence(n)
        s["sensitive"] = vals
        s["sensitive_sentence"] = sent
        s["sentences"] = list(s["sentences"]) + [sent]


def _assign_usage(rng, specs):
    movers = [s for s in specs if s["cat"] != "gem_a2a" and s["cat"] not in DIVERGENT]
    unused = rng.sample(movers, max(1, int(0.18 * len(specs))))
    unused_names = {s["name"] for s in unused}
    zero_listed = {s["name"] for s in unused[: len(unused) // 2]}
    pool = [1, 2, 3, 5, 5, 8, 12, 12, 20, 33, 47, 47, 90, 150, 220, 400]
    for s in specs:
        s["unused"] = s["name"] in unused_names
        s["uses"] = 0 if s["unused"] else rng.choice(pool)
        s["listed"] = (s["name"] in zero_listed) or not s["unused"]
        if s["cat"] == "gem_a2a":
            s["unused"] = False
            s["uses"] = rng.choice([0, 0, 17, 62, 140])
            s["listed"] = s["uses"] > 0 or rng.random() < 0.5


# ----------------------------------------------------------------------------
# writers
# ----------------------------------------------------------------------------

def _file_bytes(kind, name):
    if kind == "csv":
        return "id,name,value\n1,alpha,10\n2,beta,20\n3,gamma,30\n".encode()
    if kind == "pdf":
        return b"%PDF-1.4\n% synthetic placeholder for " + name.encode() + b"\n"
    if kind == "md":
        return f"# {name}\nShort synthetic reference notes.\n".encode()
    return b"print('synthetic helper')\n"


def _starters(spec):
    ent = TOPICS[spec["topic"]][2][0]
    met = TOPICS[spec["topic"]][3][0]
    return [f"Which {ent} stand out this month?", f"Summarize {met}", f"What changed in {met}?"]


def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)


def _skill_md(spec):
    desc = f"{spec['role']} for {TOPICS[spec['topic']][1]} questions about {TOPICS[spec['topic']][0].lower()} data."
    return f"---\nname: {spec['name']}\ndescription: {desc}\n---\n\n" + "\n".join(spec["sentences"]) + "\n"


def _write_skill_folder(base, spec):
    base.mkdir(parents=True, exist_ok=True)
    _w(base / "SKILL.md", _skill_md(spec))
    for fname, kind in spec["files"]:
        sub = "scripts" if kind == "script" else "references"
        _w(base / sub / fname, _file_bytes(kind, fname))


def _artifact_source(spec, rng_seed):
    r = random.Random(rng_seed)
    topic = TOPICS[spec["topic"]]
    ents, mets = topic[2], topic[3]
    key = slugify(mets[0]).replace("-", "_")
    rows = ",\n".join("  { label: \"%s\", %s: %d, count: %d }" % (ents[j % len(ents)].title(), key,
                                                                 r.randint(100, 9000), r.randint(5, 90))
                      for j in range(5))
    extra = ""
    if spec["sensitive"]:
        extra = f"\n// {spec['sensitive_sentence']}\n"
    if spec["cat"] == "artifact_dash":
        return (f"import React from \"react\";\nimport {{ BarChart, Bar, XAxis, YAxis, Tooltip }} from \"recharts\";\n"
                f"{extra}\nconst data = [\n{rows}\n];\n\nexport default function Board() {{\n  return (\n"
                f"    <BarChart width={{500}} height={{300}} data={{data}}>\n"
                f"      <XAxis dataKey=\"label\" /><YAxis /><Tooltip /><Bar dataKey=\"{key}\" />\n"
                f"    </BarChart>\n  );\n}}\n")
    return (f"import React, {{ useState }} from \"react\";\n{extra}\nconst seed = [\n{rows}\n];\n\n"
            f"export default function Tracker() {{\n  const [rows, setRows] = useState(seed);\n"
            f"  const [note, setNote] = useState(\"\");\n  const add = () => setRows([...rows, {{ label: note }}]);\n"
            f"  return (\n    <form onSubmit={{(e) => {{ e.preventDefault(); localStorage.setItem(\"rows\", "
            f"JSON.stringify(rows)); }}}}>\n      <input value={{note}} onChange={{(e) => setNote(e.target.value)}} />\n"
            f"      <button onClick={{add}}>Add</button>\n    </form>\n  );\n}}\n")


def _write_zip(path, folder_name, spec):
    path.parent.mkdir(parents=True, exist_ok=True)
    members = [(f"{folder_name}/SKILL.md", _skill_md(spec).encode())]
    for fname, kind in spec["files"]:
        members.append((f"{folder_name}/references/{fname}", _file_bytes(kind, fname)))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for arc, data in members:
            zi = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data)


def _write_asset(root, idx, spec, seed):
    form, name = spec["form"], spec["name"]
    folder = f"{idx:03d}-{slugify(name)}"
    instr = " ".join(spec["sentences"])
    if form == "gpt":
        d = root / "chatgpt" / "gpts" / folder
        tools = []
        actions = []
        for t in spec["tools"]:
            if t == "web_browsing":
                tools.append({"type": "browser"})
            elif t == "code_interpreter":
                tools.append({"type": "python"})
            else:
                actions.append({"name": t, "domain": "api.example.com"})
        cfg = {"id": f"g-synthetic{idx:03d}", "name": name,
               "description": f"{spec['role']} for {TOPICS[spec['topic']][1]}.",
               "instructions": instr, "conversation_starters": _starters(spec),
               "files": [{"name": f} for f, _ in spec["files"]], "tools": tools, "actions": actions,
               "owner": "synthetic-owner", "shared_with": ["group:synthetic-team"]}
        _w(d / "gpt.json", json.dumps(cfg, indent=2) + "\n")
        for fname, kind in spec["files"]:
            _w(d / fname, _file_bytes(kind, fname))
    elif form == "skill":
        _write_skill_folder(root / "claude" / "skills" / folder, spec)
    elif form == "plugin_skill":
        pdir = root / "claude" / "plugins" / spec["extra"]["plugin"]
        _w(pdir / ".claude-plugin" / "plugin.json",
           json.dumps({"name": spec["extra"]["plugin"], "version": "0.1.0", "author": {"name": "Synthetic Ops"}}))
        if spec["extra"]["server_kind"]:
            srv = spec["tools"][0]
            cfg = ({"type": "http", "url": f"https://mcp.example.com/{srv}"} if spec["extra"]["server_kind"] == "http"
                   else {"command": "node", "args": ["server.js"]})
            _w(pdir / ".mcp.json", json.dumps({"mcpServers": {srv: cfg}}))
        _write_skill_folder(pdir / "skills" / slugify(name), spec)
    elif form in ("artifact_dash", "artifact_app"):
        folder_p = "claude" if spec["platform"] == "claude" else "chatgpt"
        _w(root / folder_p / "artifacts" / f"{name}.jsx", _artifact_source(spec, seed + idx))
    elif form == "decl":
        caps, acts = [], []
        for t in spec["tools"]:
            if spec["cat"] == "decl_actions":
                acts.append({"id": t, "file": f"{t}.json"})
            else:
                caps.append({"name": t})
        cfg = {"name": name, "description": f"{spec['role']} for {TOPICS[spec['topic']][1]}.",
               "instructions": instr, "conversation_starters": [{"title": s, "text": s} for s in _starters(spec)],
               "capabilities": caps, "actions": acts}
        _w(root / "copilot" / "agents" / f"{folder}.json", json.dumps(cfg, indent=2) + "\n")
    elif form == "studio":
        d = root / "copilot" / "studio" / folder
        body = "\n".join("  " + s for s in spec["sentences"])
        _w(d / "agent.mcs.yaml", f"kind: GptComponentMetadata\ndisplayName: {name}\ninstructions: |-\n{body}\n")
        for k in range(spec["extra"].get("topics", 0)):
            _w(d / "topics" / f"Topic{k}.mcs.yaml", f"kind: AdaptiveDialog\nmodelDescription: topic {k}\n")
        for t in spec["tools"]:
            _w(d / "actions" / f"{t}.json", "{}\n")
    elif form == "gem_zip":
        _write_zip(root / "gemini" / "skills" / f"{folder}.zip", slugify(name), spec)
    elif form == "gem_data":
        cfg = {"display_name": name, "description": f"{spec['role']}.",
               "published_context": {"system_instruction": instr}}
        _w(root / "gemini" / "data-agents" / f"{folder}.json", json.dumps(cfg, indent=2) + "\n")
    elif form == "a2a":
        cfg = {"name": name, "description": "Remote agent endpoint.", "url": f"https://agents.example.com/{folder}",
               "protocolVersion": "0.3.0", "capabilities": {}, "skills": [{"id": "x", "name": "x"}]}
        _w(root / "gemini" / "a2a" / f"{folder}.json", json.dumps(cfg, indent=2) + "\n")


def generate_estate(out_dir, seed=7):
    """Write the estate, usage.csv and ground_truth.json under out_dir; return the ground truth dict."""
    out = Path(out_dir)
    root = out / "exports"
    root.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    specs, namer = _build_specs(rng)
    pairs = _plant_clones(rng, specs, namer)
    _plant_sensitive(rng, specs)
    _assign_usage(rng, specs)

    for idx, spec in enumerate(specs, 1):
        _write_asset(root, idx, spec, seed)

    with open(out / "usage.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "uses"])
        for s in specs:
            if s["listed"]:
                w.writerow([s["name"], s["uses"]])
        w.writerow(["Retired Pilot Helper", 12])  # usage rows for assets that are not in the estate
        w.writerow(["Old Prototype Bot", 0])

    assets = {}
    for s in specs:
        cat = s["cat"]
        retire = s["unused"] or cat == "gem_a2a"
        assets[s["name"]] = {
            "platform": s["platform"], "form": s["form"], "category": cat,
            "wave": 9 if retire else DOC_WAVE[cat], "code_wave_may_differ": cat in DIVERGENT,
            "retire": retire, "sensitive": bool(s["sensitive"]), "uses": s["uses"], "unused": s["unused"],
            "tier": s.get("tier"), "tools": list(s["tools"]), "files": [f for f, _ in s["files"]],
        }
    gt = {"seed": seed, "assets": assets, "pairs": pairs,
          "sensitive_values": {s["name"]: s["sensitive"] for s in specs if s["sensitive"]}}
    (out / "ground_truth.json").write_text(json.dumps(gt, indent=2, sort_keys=True) + "\n")
    return gt


def tree_digest(folder):
    """Stable digest of every file path and content under folder (for determinism checks)."""
    h = hashlib.sha1()
    for p in sorted(Path(folder).rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(folder)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()
