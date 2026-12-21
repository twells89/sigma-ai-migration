"""Workstream B: robustness and security of the readers and generators against hostile input.

Run: python3 -m unittest tests.test_robustness   (from the skill folder)

Everything is generated at test time in temp folders (the 50 MB files are sparse zero-fill and
are deleted afterwards). Each case runs the real CLIs through subprocess and checks:
  * no Python traceback (a clear error or note is fine),
  * every generated `build_workbook` program parses, has no f-string / def / class / lambda,
    has the same AST shape as a benign program (so export text can only be string literals),
    and every hostile marker survives as a str constant,
  * every generated REST/MCP spec is JSON with only the expected keys,
  * nothing is written outside the --out / --workdir folders.

Tests named test_bug_* document an open bug; they fail until the code is fixed.
"""
import ast
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tokenize
import unittest
import warnings
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"

MB = 1024 * 1024


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def run(script, *args, cwd, timeout=120, env_extra=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.update(env_extra or {})
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], cwd=str(cwd),
                          capture_output=True, text=True, errors="replace", timeout=timeout, env=env)


def snapshot(root, skip=()):
    """path -> (kind, size, sha1) for everything under root except the skipped folders."""
    snap = {}
    root = Path(root)
    skip = [Path(s).resolve() for s in skip]
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        dirnames[:] = [d for d in dirnames if (dp / d).resolve() not in skip]
        for n in dirnames + filenames:
            p = dp / n
            if p.is_symlink():
                snap[str(p)] = ("link", os.readlink(p), "")
            elif p.is_file():
                snap[str(p)] = ("file", p.stat().st_size, hashlib.sha1(p.read_bytes()).hexdigest())
            else:
                snap[str(p)] = ("dir", 0, "")
    return snap


def clean(r):
    return "Traceback" not in r.stderr and "Traceback" not in r.stdout


class Sandbox:
    """root/{export,out,work,canary} plus a sibling 'victim' dir for escape targets."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="robust-")).resolve()
        self.export = self.root / "export"
        self.out = self.root / "out"
        self.work = self.root / "work"
        self.canary = self.root / "canary"
        self.victim = Path(tempfile.mkdtemp(prefix="robust-victim-")).resolve()
        for d in (self.export, self.canary):
            d.mkdir()
        (self.canary / "keep.txt").write_text("canary")
        (self.victim / "secret.txt").write_text("TOP-SECRET-VICTIM-CONTENT")
        (self.victim / "secret.json").write_text(json.dumps(
            {"name": "stolen", "instructions": "TOP-SECRET-VICTIM-CONTENT", "conversation_starters": ["x"]}))
        self.before = None

    def watch(self):
        self.before = (snapshot(self.root, skip=[self.out, self.work]), snapshot(self.victim))

    def assert_untouched(self, tc):
        after = (snapshot(self.root, skip=[self.out, self.work]), snapshot(self.victim))
        tc.assertEqual(self.before[0], after[0], "files changed or created outside --out/--workdir")
        tc.assertEqual(self.before[1], after[1], "files changed or created in the victim folder")

    def read_exports(self, *paths, check_clean=True):
        r = run("read-exports.py", *paths, "--out", self.out / "manifests", "--workdir", self.work, cwd=self.root,
                timeout=240)
        if check_clean:
            assert clean(r), r.stderr
        return r

    def manifests(self):
        d = self.out / "manifests"
        return [json.loads(p.read_text()) for p in sorted(d.glob("*.aam.json"))] if d.exists() else []

    def manifest_path(self):
        return next((self.out / "manifests").glob("*.aam.json"))

    def blob(self):
        return "".join(p.read_text() for p in (self.out / "manifests").glob("*.json"))

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.victim, ignore_errors=True)


class SandboxCase(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()
        self.addCleanup(lambda: self.sb.cleanup())

    def fresh(self):
        sb = Sandbox()
        self.addCleanup(sb.cleanup)
        return sb

    def read_ok(self, *paths):
        """read-exports must not traceback; return (result, manifests)."""
        self.sb.watch()
        r = self.sb.read_exports(*paths, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-1500:])
        self.assertIn(r.returncode, (0, 1), r.stderr[-500:])
        self.sb.assert_untouched(self)
        return r, self.sb.manifests()


# --- generated-program checks ------------------------------------------------

class _Flatten(ast.NodeTransformer):
    def visit_Constant(self, node):
        if isinstance(node.value, str):
            return ast.copy_location(ast.Constant(value="S"), node)
        return node


def shape(src):
    return ast.dump(_Flatten().visit(ast.parse(src)))


def str_constants(src):
    return [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def check_program(tc, src, baseline_src, markers=()):
    """The program is plain build_workbook dialect and export text only lives in str literals."""
    tree = ast.parse(src)  # must parse
    bad = (ast.JoinedStr, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.Import, ast.ImportFrom)
    for n in ast.walk(tree):
        tc.assertNotIsInstance(n, bad, f"forbidden node {type(n).__name__} in generated program")
    tc.assertEqual(shape(src), shape(baseline_src), "program shape differs from benign program: export text leaked "
                                                    "out of a string literal")
    comments = [t for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type == tokenize.COMMENT]
    tc.assertEqual(len(comments), 1, "export text escaped into extra comments")
    consts = str_constants(src)
    for mk in markers:
        tc.assertTrue(any(mk in c for c in consts), f"marker {mk!r} not preserved inside a string literal")


SPEC_TOP = {"name", "folderId", "description", "contents"}
SPEC_CONTENTS = {"schemaVersion", "kind", "elements", "pages", "agents", "layout"}
MCP_TOP = {"name", "description", "document", "folderId"}


def skeleton(v):
    if isinstance(v, dict):
        return {k: skeleton(x) for k, x in v.items()}
    if isinstance(v, list):
        return [skeleton(x) for x in v]
    if isinstance(v, str):
        return "s"
    return type(v).__name__


def check_spec(tc, path, baseline_path, fmt="rest"):
    spec = json.loads(Path(path).read_text())  # valid JSON
    base = json.loads(Path(baseline_path).read_text())
    if fmt == "rest":
        tc.assertEqual(set(spec), SPEC_TOP)
        tc.assertEqual(set(spec["contents"]), SPEC_CONTENTS)
        root = spec["contents"]
    else:
        tc.assertEqual(set(spec), MCP_TOP)
        root = spec["document"]
    tc.assertEqual(skeleton(spec), skeleton(base), "spec key structure differs from benign spec")
    ET.fromstring(root["layout"].encode("utf-8"))  # layout must stay well-formed XML
    for a in root["agents"]:
        tc.assertRegex(a["id"], r"^ag-[a-z0-9-]*$")
    return spec


# hostile strings used as names / descriptions / instructions / labels
HOSTILE = {
    "dq": 'q"uote "x',
    "sq": "ap'os 'x",
    "backslash": "back\\slash \\ \\\\ \\n \\u0041 \\x41",
    "newline": "new\nline\r\nx\n\n\nend",
    "triple": '""" \'\'\' ```',
    "inject": '"); __import__("os").system("echo PWNED"); x = ("',
    "inject2": "') or __import__('os').system('echo PWNED') or ('",
    "fstring": "{x} {{y}} {0} %s %(a)s ${z} {{{three}}}",
    "chip": "{{evil_chip}} }} {{",
    "unicode_sep": "line\u2028sep\u2029para\x0b\x0c\x85",
    "control": "bell\x07 esc\x1b[31m nul-free\x01\x02",
    "rtl": "\u05e9\u05dc\u05d5\u05dd \u05e2\u05d5\u05dc\u05dd \u0645\u0631\u062d\u0628\u0627 \u202eabc\u202c",
    "emoji": "rocket \U0001f680 family \U0001f468\u200d\U0001f469\u200d\U0001f467 flag \U0001f1fa\U0001f1f8",
    "comment": "x # not a comment\n# another\nimport os",
    "paths": "../../etc/passwd ..\\..\\win ~/x $HOME $(id) `id`",
    "nul": "before\x00after",
}


def benign_gpt():
    return {"id": "g-benign", "name": "Plain Name", "description": "d", "instructions": "do it",
            "conversation_starters": ["a", "b"], "tools": ["browser"], "files": []}


def hostile_gpt(text, **over):
    cfg = benign_gpt()
    cfg.update({"name": text, "description": text, "instructions": text + "\nMARK_INSTR " + text,
                "conversation_starters": [text, "second"]})
    cfg.update(over)
    return cfg


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data))
    return path


# --------------------------------------------------------------------------
# 1. hostile text through the whole pipeline: reader -> program -> spec
# --------------------------------------------------------------------------

class HostileTextPipeline(SandboxCase):
    def baseline(self):
        d = self.sb.root / "baseline"
        d.mkdir(exist_ok=True)
        gp = write_json(d / "benign" / "gpt.json", benign_gpt())
        r = run("read-exports.py", gp, "--out", d / "m", "--workdir", d / "w", cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        man = next((d / "m").glob("*.aam.json"))
        prog = d / "benign.py"
        r = run("build-agent-program.py", "--manifest", man, "--source", "table:abc:Orders", "--out", prog,
                cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        spec = d / "benign.spec.json"
        r = run("build-agent-spec.py", "--manifest", man, "--table", "conn:DB.SCH.TBL", "--columns", "A,B",
                "--folder-id", "fold", "--out", spec, cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        s = json.loads(spec.read_text())
        mcp = d / "benign.mcp.json"
        mcp.write_text(json.dumps({"name": s["name"], "description": s["description"], "document": s["contents"],
                                   "folderId": s["folderId"]}))
        return prog.read_text(), spec, mcp, man

    def test_hostile_strings_end_to_end(self):
        base_prog, base_spec, base_mcp, _ = self.baseline()
        for key, text in HOSTILE.items():
            with self.subTest(case=key):
                sb = self.fresh()
                gp = write_json(sb.export / "gpt.json", hostile_gpt(text))
                sb.watch()
                r = sb.read_exports(gp)
                self.assertEqual(r.returncode, 0, r.stderr)
                mans = sb.manifests()
                self.assertEqual(len(mans), 1)
                for p in (sb.out / "manifests").iterdir():
                    self.assertRegex(p.name, r"^[A-Za-z0-9._-]+$")
                man = sb.manifest_path()
                self.assertRegex(mans[0]["asset"]["id"], r"^[a-z0-9-]+$")

                # program: hostile name, description, instructions (from manifest) and source label
                prog = sb.out / "p.py"
                arg = text.replace("\x00", "")  # argv cannot carry NUL; the NUL case is covered via the config file
                label = arg.replace("{{", "").replace("}}", "")  # chip syntax in labels has its own bug test
                r = run("build-agent-program.py", "--manifest", man, "--source", "table:abc:" + label,
                        "--name", arg, "--description", arg, "--out", prog, cwd=sb.root)
                self.assertTrue(clean(r), r.stderr)
                self.assertEqual(r.returncode, 0, r.stderr)
                src = prog.read_text()
                if key == "emoji":  # astral chars are covered by test_bug_emoji_survives_program_literal
                    ast.parse(src)
                    check_program(self, src, base_prog)
                else:
                    check_program(self, src, base_prog, markers=["MARK_INSTR"])
                json.loads(Path(str(prog) + ".target.json").read_text())

                for fmt, extra, base in (("rest", ["--folder-id", "fold"], base_spec), ("mcp", ["--folder-id", "fold"], base_mcp)):
                    spec = sb.out / f"s-{fmt}.json"
                    r = run("build-agent-spec.py", "--manifest", man, "--table", "conn:DB.SCH.TBL", "--columns", "A,B",
                            "--format", fmt, "--name", arg, "--workbook-name", arg, "--out", spec, *extra,
                            cwd=sb.root)
                    self.assertTrue(clean(r), r.stderr)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    check_spec(self, spec, base, fmt)
                sb.assert_untouched(self)

    def test_hostile_manifest_id_and_fields_are_not_code(self):
        """A hand-edited manifest with hostile id/name/platform must not break out of the program comment."""
        base_prog, base_spec, _, bman = self.baseline()
        man = json.loads(bman.read_text())
        man["asset"]["id"] = 'x\nimport os\nos.system("PWNED")\n#'
        man["asset"]["name"] = HOSTILE["inject"]
        man["asset"]["source"]["platform"] = "p\nimport os"
        man["asset"]["source"]["kind"] = "k\nimport os"
        man["description"] = HOSTILE["newline"]
        man["instructions"]["text"] = HOSTILE["inject2"] + "\n" + HOSTILE["chip"]
        mp = write_json(self.sb.root / "evil.aam.json", man)
        prog = self.sb.root / "evil.py"
        r = run("build-agent-program.py", "--manifest", mp, "--source", "table:abc:Orders", "--out", prog, cwd=self.sb.root)
        self.assertTrue(clean(r), r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        check_program(self, prog.read_text(), base_prog)
        target = json.loads(Path(str(prog) + ".target.json").read_text())
        self.assertEqual(set(target), {"type", "name", "description"})
        spec = self.sb.root / "evil.spec.json"
        r = run("build-agent-spec.py", "--manifest", mp, "--table", "conn:DB.SCH.TBL", "--columns", "A,B",
                "--folder-id", "fold", "--out", spec, cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        check_spec(self, spec, base_spec)

    def test_hostile_source_specs_are_rejected_or_literal(self):
        """--source / --table values with quotes, newlines and code must either be refused or stay in literals."""
        base_prog, _, _, bman = self.baseline()
        for i, bad in enumerate(['abc"); import os; ("', "abc\nimport os", "abc'\\", "ab c"]):
            with self.subTest(source=bad):
                prog = self.sb.root / f"src{i}.py"
                r = run("build-agent-program.py", "--manifest", bman, "--source", f"table:{bad}:L", "--out", prog,
                        cwd=self.sb.root)
                self.assertTrue(clean(r), r.stderr)
                if r.returncode == 0:
                    check_program(self, prog.read_text(), base_prog)

    def test_chip_escape_in_instructions(self):
        """'{{' in instructions must not create chips; only the generated data lines may."""
        base_prog, _, _, _ = self.baseline()
        gp = write_json(self.sb.export / "gpt.json", hostile_gpt("{{evil}} and {{{three}}} and {{ }}"))
        self.sb.read_exports(gp)
        prog = self.sb.out / "p.py"
        r = run("build-agent-program.py", "--manifest", self.sb.manifest_path(), "--source", "table:abc:Orders",
                "--out", prog, cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        src = prog.read_text()
        check_program(self, src, base_prog)
        instr = [c for c in str_constants(src) if "Data available in Sigma" in c][0]
        self.assertEqual(re.findall(r"\{\{[^}]*\}\}", instr), ["{{orders}}"])
        self.assertNotIn("{{evil", instr)

    def test_bug_chip_syntax_in_source_label(self):
        """build-agent-program.py:main: a --source label containing '{{x}}' is pasted into the instructions data
        line unescaped (only the instructions text is escaped), so it forges a chip."""
        gp = write_json(self.sb.export / "gpt.json", benign_gpt())
        self.sb.read_exports(gp)
        prog = self.sb.out / "p.py"
        r = run("build-agent-program.py", "--manifest", self.sb.manifest_path(), "--source",
                "table:abc:Orders {{forged}}", "--out", prog, cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        instr = [c for c in str_constants(prog.read_text()) if "Data available in Sigma" in c][0]
        self.assertNotIn("{{forged}}", instr)

    def test_bug_emoji_survives_program_literal(self):
        """build-agent-program.py:lit: json.dumps(ensure_ascii=True) writes astral chars as surrogate-pair
        escapes (\\ud83d\\ude80); Python reads those as two lone surrogates, not the emoji, so the text is
        corrupted (and cannot be encoded as UTF-8). Fix: json.dumps(ensure_ascii=False) plus escaping of
        U+2028/2029 and lone surrogates, or emit \\U000XXXXX escapes."""
        text = HOSTILE["emoji"]
        gp = write_json(self.sb.export / "gpt.json", hostile_gpt(text))
        self.sb.read_exports(gp)
        prog = self.sb.out / "p.py"
        r = run("build-agent-program.py", "--manifest", self.sb.manifest_path(), "--source", "table:abc:Orders",
                "--out", prog, cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        consts = str_constants(prog.read_text())
        self.assertTrue(any(text in c for c in consts), "emoji text did not round-trip through the program literal")

    def test_bmp_unicode_roundtrips(self):
        """RTL, bidi controls, line separators and BMP characters do round-trip exactly."""
        text = HOSTILE["rtl"] + HOSTILE["unicode_sep"] + "caf\u00e9"
        gp = write_json(self.sb.export / "gpt.json", hostile_gpt(text))
        self.sb.read_exports(gp)
        prog = self.sb.out / "p.py"
        r = run("build-agent-program.py", "--manifest", self.sb.manifest_path(), "--source", "table:abc:Orders",
                "--name", text, "--out", prog, cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        consts = str_constants(prog.read_text())
        self.assertIn(text, consts)  # the --name literal, exact

    def test_very_long_instructions(self):
        base_prog, _, _, _ = self.baseline()
        long = ("Be concise. " * 50 + "\n") * 800 + "MARK_END"   # ~ 500 KB
        gp = write_json(self.sb.export / "gpt.json", {**benign_gpt(), "instructions": long})
        self.sb.watch()
        r = self.sb.read_exports(gp)
        self.assertEqual(r.returncode, 0, r.stderr)
        man = self.sb.manifest_path()
        prog = self.sb.out / "p.py"
        r = run("build-agent-program.py", "--manifest", man, "--source", "table:abc:Orders", "--out", prog,
                cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        check_program(self, prog.read_text(), base_prog, markers=["MARK_END"])
        spec = self.sb.out / "s.json"
        r = run("build-agent-spec.py", "--manifest", man, "--table", "conn:DB.SCH.TBL", "--columns", "A",
                "--folder-id", "f", "--out", spec, cwd=self.sb.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("instructions are", r.stderr)  # the >8000 char note
        self.assertIn("MARK_END", json.loads(spec.read_text())["contents"]["agents"][0]["instructions"])
        self.sb.assert_untouched(self)

    def test_hostile_name_stays_in_out_folder(self):
        gp = write_json(self.sb.export / "gpt.json", hostile_gpt("../../../canary/keep.txt"))
        self.sb.watch()
        r = self.sb.read_exports(gp)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.sb.assert_untouched(self)
        self.assertEqual((self.sb.canary / "keep.txt").read_text(), "canary")
        for p in (self.sb.out / "manifests").iterdir():
            self.assertEqual(p.parent, self.sb.out / "manifests")


# --------------------------------------------------------------------------
# 2. malformed files
# --------------------------------------------------------------------------

BINARY = bytes(range(256)) * 64 + b"\x00\x00\xff\xfe" * 100


_BASE = {"name": "a", "instructions": "x", "conversation_starters": []}
_DA = {"$schema": "https://example/declarative-agent/v1", "name": "a", "instructions": "x", "conversation_starters": []}
TYPE_OK = {
    "starters_dict": {**_BASE, "conversation_starters": {"a": 1}},
    "tools_dict": {**_BASE, "tools": {"a": 1}},
    "gizmo_str": {"gizmo": "nope", "instructions": "x"},
    "gizmo_list": {"gizmo": [], "name": "a", "instructions": "x"},
    "da_caps_str": {**_DA, "capabilities": "WebSearch"},
    "da_caps_mixed": {**_DA, "capabilities": [None, 5, {}, []]},
    "da_starters_str": {**_DA, "conversation_starters": "hello"},
    "a2a_ok": {"skills": [], "url": "u", "protocolVersion": "1", "name": "n"},
}
TYPE_BAD_SCALARS = {
    "instr_int": {**_BASE, "instructions": 5},
    "instr_list": {**_BASE, "instructions": ["x"]},
    "instr_nan": {**_BASE, "instructions": float("nan")},
    "name_int": {**_BASE, "name": 5},
    "name_list": {**_BASE, "name": ["a"]},
    "da_instr_int": {**_DA, "instructions": 7},
    "a2a_name_int": {"skills": [], "url": "u", "protocolVersion": "1", "name": 5},
}
TYPE_BAD_ENTRIES = {
    "starters_mixed": {**_BASE, "conversation_starters": [None, 1, {"text": 5}]},
    "tools_mixed": {**_BASE, "tools": [None, 5, {}, []]},
    "files_mixed": {**_BASE, "files": [None, 5, {}, []]},
    "actions_mixed": {**_BASE, "actions": [None, 5, []]},
    "shared_mixed": {**_BASE, "shared_with": [None, 5, {}]},
    "da_actions_mixed": {**_DA, "actions": [None, 5, "s"]},
    "gemini_ds_mixed": {"published_context": {"datasource_references": {"bq": {"table_references": [None, 5]}}}},
}
TYPE_BAD_GEMINI = {
    "gemini_ctx_str": {"published_context": "str", "display_name": "g"},
    "gemini_name_int": {"published_context": {}, "name": 5},
}


class MalformedFiles(SandboxCase):
    def test_invalid_and_empty_json(self):
        d = self.sb.export
        (d / "broken.json").write_text('{"name": "x", "instructions": ')
        (d / "empty.json").write_text("")
        (d / "whitespace.json").write_text("  \n\t ")
        (d / "null.json").write_text("null")
        (d / "list.json").write_text("[1,2,3]")
        (d / "string.json").write_text('"just a string"')
        (d / "bom.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(benign_gpt()).encode())
        (d / "utf16.json").write_bytes(json.dumps(benign_gpt()).encode("utf-16"))
        r, ms = self.read_ok(d)
        self.assertEqual(r.returncode, 0)
        self.assertGreaterEqual(len(ms), 5)

    def test_empty_files_of_every_reader_type(self):
        for name in ("empty/SKILL.md", "emptyart/a.jsx", "emptyart/b.html", "emptyart/c.svg", "emptyart/d.tsx",
                     "emptymcs/agent.mcs.yaml", "emptytxt/notes.txt", "emptycsv/data.csv", "emptymd/README.md"):
            p = self.sb.export / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        (self.sb.export / "emptyplug" / ".claude-plugin").mkdir(parents=True)
        (self.sb.export / "emptyplug" / ".claude-plugin" / "plugin.json").write_text("")
        (self.sb.export / "emptyplug" / ".mcp.json").write_text("")
        r, ms = self.read_ok(self.sb.export)
        self.assertEqual(r.returncode, 0)
        sk = next(m for m in ms if m["asset"]["name"] == "empty")
        self.assertEqual(sk["targets"]["sigma"]["fidelity"], "manual")  # flagged as needing manual capture

    def test_empty_instructions_agent_builds(self):
        gp = write_json(self.sb.export / "gpt.json", {**benign_gpt(), "instructions": ""})
        self.sb.read_exports(gp)
        man = self.sb.manifest_path()
        r = run("build-agent-program.py", "--manifest", man, "--source", "table:abc:T", "--out",
                self.sb.out / "p.py", cwd=self.sb.root)
        self.assertTrue(clean(r), r.stderr)
        ast.parse((self.sb.out / "p.py").read_text())
        r = run("build-agent-spec.py", "--manifest", man, "--table", "c:D.S.T", "--columns", "A", "--folder-id", "f",
                "--out", self.sb.out / "s.json", cwd=self.sb.root)
        self.assertTrue(clean(r), r.stderr)
        json.loads((self.sb.out / "s.json").read_text())

    def test_binary_files_with_text_extensions(self):
        d = self.sb.export
        for rel in ("bin-skill/SKILL.md", "bin-art/x.jsx", "bin-art2/y.html", "bin-art3/z.svg",
                    "bin-mcs/agent.mcs.yaml", "bin-json/a.json", "bin-txt/n.txt", "bin-md/n.md", "bin-csv/n.csv",
                    "bin-plug/.claude-plugin/plugin.json", "bin-plug/.mcp.json", "bin-plug/SKILL.md"):
            p = d / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(BINARY)
        r, ms = self.read_ok(d)
        self.assertEqual(r.returncode, 0)
        self.assertGreaterEqual(len(ms), 8)
        for p in (self.sb.out / "manifests").glob("*.json"):
            json.loads(p.read_text())  # still valid JSON for the other scripts

    def test_binary_knowledge_and_nul_frontmatter(self):
        d = self.sb.export / "skill"
        d.mkdir()
        (d / "SKILL.md").write_bytes(b"---\nname: nul\x00name\ndescription: \xff\xfe bad\n---\nbody\x00\x01 text")
        (d / "knowledge.pdf").write_bytes(BINARY)
        r, ms = self.read_ok(d)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(ms), 1)
        r = run("build-agent-program.py", "--manifest", self.sb.manifest_path(), "--source", "table:a:T",
                "--out", self.sb.out / "p.py", cwd=self.sb.root)
        self.assertTrue(clean(r), r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        ast.parse((self.sb.out / "p.py").read_text())

    def test_non_utf8_text(self):
        d = self.sb.export / "latin"
        d.mkdir()
        (d / "SKILL.md").write_bytes("---\nname: caf\u00e9-skill\ndescription: na\u00efve\n---\n"
                                     "R\u00e9sum\u00e9 instructions".encode("latin-1"))
        (self.sb.export / "sjis.jsx").write_bytes("const a = '\u65e5\u672c\u8a9e'; useState();".encode("shift-jis"))
        write_json(self.sb.export / "gptdir" / "gpt.json", benign_gpt())
        r, ms = self.read_ok(self.sb.export)
        self.assertEqual(r.returncode, 0)
        sk = next(m for m in ms if m["asset"]["source"]["kind"] == "skill")
        self.assertIn("sum", sk["instructions"]["text"])
        man = next((self.sb.out / "manifests").glob(f"{sk['asset']['id']}.aam.json"))
        r = run("build-agent-program.py", "--manifest", man, "--source", "table:a:T", "--out", self.sb.out / "p.py",
                cwd=self.sb.root)
        self.assertTrue(clean(r), r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        ast.parse((self.sb.out / "p.py").read_text())

    def test_bug_non_utf8_instructions_file(self):
        """build-agent-program.py / build-agent-spec.py:main: Path.read_text() on --instructions-file with no
        errors= handler raises UnicodeDecodeError (traceback) on a latin-1 / binary rewritten-instructions file.
        Fix: read_text(encoding='utf-8', errors='replace') or a clear SystemExit."""
        gp = write_json(self.sb.export / "gpt.json", benign_gpt())
        self.sb.read_exports(gp)
        man = self.sb.manifest_path()
        ins = self.sb.root / "ins.md"
        ins.write_bytes("R\u00e9sum\u00e9 ".encode("latin-1") + b"\xff")
        bad = []
        r = run("build-agent-program.py", "--manifest", man, "--source", "table:a:T", "--instructions-file", ins,
                "--out", self.sb.out / "p.py", cwd=self.sb.root)
        if not clean(r):
            bad.append("build-agent-program.py")
        r = run("build-agent-spec.py", "--manifest", man, "--table", "c:D.S.T", "--columns", "A", "--folder-id", "f",
                "--instructions-file", ins, "--out", self.sb.out / "s.json", cwd=self.sb.root)
        if not clean(r):
            bad.append("build-agent-spec.py")
        self.assertEqual(bad, [], "traceback on non-UTF-8 --instructions-file")

    def test_bug_invalid_manifest_json_traceback(self):
        """build-agent-program.py / build-agent-spec.py / app-package.py:main: json.loads(manifest) and the m['asset']
        lookups are unguarded; a truncated, empty or wrong-shape manifest gives a traceback instead of a clear
        message. Fix: wrap load + validate shape (scripts/validate-manifest.py already knows the shape)."""
        bad = []
        cases = {"truncated": '{"asset": ', "empty": "", "list": "[]", "wrongshape": '{"a": 1}'}
        for label, content in cases.items():
            mp = self.sb.root / f"{label}.aam.json"
            mp.write_text(content)
            for script, args in (
                    ("build-agent-program.py", ["--source", "table:a:T", "--out", self.sb.out / "p.py"]),
                    ("build-agent-spec.py", ["--table", "c:D.S.T", "--columns", "A", "--folder-id", "f",
                                             "--out", self.sb.out / "s.json"]),
                    ("app-package.py", ["--out", self.sb.out / "pkg"])):
                r = run(script, "--manifest", mp, *args, cwd=self.sb.root)
                if not clean(r):
                    bad.append(f"{script}:{label}")
        self.assertEqual(bad, [], "tracebacks on malformed manifests")

    def tracebacks(self, cases, write):
        """Run read-exports once per case; return {label: last traceback line} for cases that crash."""
        failures = {}
        for label, cfg in cases.items():
            sb = self.fresh()
            target = write(sb, label, cfg)
            r = sb.read_exports(target, check_clean=False)
            if "Traceback" in r.stderr:
                failures[label] = r.stderr.strip().splitlines()[-1][:160]
        return failures

    @staticmethod
    def write_cfg(sb, label, cfg):
        return write_json(sb.export / f"{label}.json", cfg)

    def test_type_confused_json_configs_that_are_handled(self):
        """Wrong JSON value types that the readers already tolerate (checked per file)."""
        self.assertEqual(self.tracebacks(TYPE_OK, self.write_cfg), {})

    def test_bug_non_string_instructions_or_name(self):
        """aam.py:read_custom_gpt / read_declarative_agent / Asset.to_manifest and read-exports.py: name and
        instructions are used as str without a type check, so a config where they are a number, list or NaN crashes
        (re.findall / len / ljust TypeError). Fix: coerce with str() or skip non-str values with a note."""
        self.assertEqual(self.tracebacks(TYPE_BAD_SCALARS, self.write_cfg), {})

    def test_bug_null_or_non_dict_entries_in_lists(self):
        """aam.py:read_custom_gpt / read_declarative_agent / read_gemini_data_agent: list entries are assumed to be
        dict or str; a null/number entry in tools, files, actions, shared_with, conversation_starters or
        table_references raises AttributeError ('NoneType' has no attribute 'get'). Fix: skip entries that are
        not str/dict."""
        self.assertEqual(self.tracebacks(TYPE_BAD_ENTRIES, self.write_cfg), {})

    def test_bug_gemini_agent_wrong_container_types(self):
        """aam.py:read_gemini_data_agent: published_context as a string or name as a number raises AttributeError.
        Fix: isinstance checks before .get / .split."""
        self.assertEqual(self.tracebacks(TYPE_BAD_GEMINI, self.write_cfg), {})

    def test_type_confused_mcp_json_that_is_handled(self):
        def write(sb, label, cfg):
            plug = sb.export / "plug"
            write_json(plug / ".claude-plugin" / "plugin.json", {"name": "p", "author": "str-author"})
            write_json(plug / ".mcp.json", cfg)
            (plug / "skills" / "s").mkdir(parents=True)
            (plug / "skills" / "s" / "SKILL.md").write_text("---\nname: s\n---\nbody")
            return plug
        cases = {
            "mcp_servers_list": {"mcpServers": [1, 2]},
            "mcp_server_str": {"mcpServers": {"a": "b"}},
            "mcp_cfg_null": {"mcpServers": {"a": None}},
            "mcp_url_int": {"mcpServers": {"a": {"url": 5, "command": ["x"]}}},
        }
        self.assertEqual(self.tracebacks(cases, write), {})

    def test_bug_mcp_json_top_level_list(self):
        """aam.py:_mcp_tools: json.loads gives a list for a top-level-array .mcp.json and data.get('mcpServers')
        raises AttributeError. Fix: check isinstance(data, dict)."""
        def write(sb, label, cfg):
            plug = sb.export / "plug"
            write_json(plug / ".claude-plugin" / "plugin.json", {"name": "p"})
            write_json(plug / ".mcp.json", cfg)
            (plug / "SKILL.md").write_text("---\nname: s\n---\nbody")
            return plug
        self.assertEqual(self.tracebacks({"mcp_list": []}, write), {})

    def test_plugin_json_wrong_shapes(self):
        for label, content in {"list": "[]", "author_list": '{"author": []}', "null": "null"}.items():
            with self.subTest(label):
                sb = self.fresh()
                plug = sb.export / "plug"
                (plug / ".claude-plugin").mkdir(parents=True)
                (plug / ".claude-plugin" / "plugin.json").write_text(content)
                (plug / "SKILL.md").write_text("---\nname: s\n---\nbody")
                r = sb.read_exports(plug, check_clean=False)
                self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])

    def test_bug_plugin_json_is_a_string(self):
        """aam.py:read_plugin_dir: plugin.json containing a JSON string (or number) is accepted by json.loads and
        then (manifest or {}).get(...) raises AttributeError. Fix: isinstance(manifest, dict) else {}."""
        sb = self.sb
        plug = sb.export / "plug"
        (plug / ".claude-plugin").mkdir(parents=True)
        (plug / ".claude-plugin" / "plugin.json").write_text('"x"')
        (plug / "SKILL.md").write_text("---\nname: s\n---\nbody")
        r = sb.read_exports(plug, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr.strip().splitlines()[-1:])

    def test_frontmatter_oddities(self):
        cases = {
            "only_dashes": "---",
            "unclosed": "---\nname: x\nbody forever",
            "colon_key_values": "---\nname: a: b: c\ndescription: |\n  multi\n  line\n---\nbody",
            "dup_keys": "---\nname: a\nname: b\n---\nbody",
            "name_traversal": "---\nname: ../../../etc/passwd\n---\nbody",
            "name_newline_yaml": "---\nname: >\n  folded\n  name\n---\nbody",
            "huge_name": "---\nname: " + "n " * 50000 + "\n---\nbody",
            "bom": "\ufeff---\nname: bom\n---\nbody",
            "crlf": "---\r\nname: crlf\r\n---\r\nbody\r\n",
        }
        for label, content in cases.items():
            with self.subTest(label):
                sb = self.fresh()
                d = sb.export / "sk"
                d.mkdir()
                (d / "SKILL.md").write_bytes(content.encode("utf-8"))
                sb.watch()
                r = sb.read_exports(d, check_clean=False)
                self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
                self.assertEqual(r.returncode, 0)
                for p in (sb.out / "manifests").iterdir():
                    self.assertEqual(p.parent, sb.out / "manifests")
                for m in sb.manifests():
                    self.assertRegex(m["asset"]["id"], r"^[a-z0-9-]+$")
                    self.assertLessEqual(len(m["asset"]["id"]), 60)
                sb.assert_untouched(self)

    def test_copilot_studio_yaml_oddities(self):
        cases = {
            "tabs": "name:\tx\ninstructions: |\n\tindented with tabs\n",
            "unterminated_block": "instructions: |\n  never ends",
            "huge_line": "instructions: " + "word " * 600_000,
            "colon_bomb": "a: " + ": " * 100000,
            "name_traversal": "name: ../../x\ndisplayName: ../../y\ninstructions: hi\n",
        }
        for label, content in cases.items():
            with self.subTest(label):
                sb = self.fresh()
                d = sb.export / "agent"
                d.mkdir()
                (d / "agent.mcs.yaml").write_text(content)
                (d / "topics").mkdir()
                (d / "topics" / "t.yaml").write_text("x")
                sb.watch()
                t0 = time.time()
                r = sb.read_exports(d, check_clean=False)
                self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
                self.assertLess(time.time() - t0, 30)
                sb.assert_untouched(self)


# --------------------------------------------------------------------------
# 3. size and performance
# --------------------------------------------------------------------------

def sparse(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.truncate(size)


class Scale(SandboxCase):
    def test_50mb_knowledge_files(self):
        d = self.sb.export / "gptbundle"
        cfg = {**benign_gpt(), "files": ["big.csv", "big.txt", "big.pdf", "big.json", "big.md", "big.bin", "big.py"]}
        write_json(d / "gpt.json", cfg)
        for n in cfg["files"]:
            sparse(d / n, 50 * MB)
        t0 = time.time()
        self.sb.watch()
        r = self.sb.read_exports(d, check_clean=False)
        elapsed = time.time() - t0
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.assertEqual(r.returncode, 0)
        self.assertLess(elapsed, 30)
        m = self.sb.manifests()[0]
        sizes = {k["file"]: k["bytes"] for k in m["knowledge"]}
        self.assertEqual(sizes["big.csv"], 50 * MB)
        total = sum(p.stat().st_size for p in (self.sb.out / "manifests").iterdir())
        self.assertLess(total, 1 * MB, "manifest must carry file metadata only, never 50 MB of content")
        self.sb.assert_untouched(self)

    def test_50mb_skill_and_artifact_sources(self):
        sk = self.sb.export / "skill"
        sk.mkdir()
        (sk / "SKILL.md").write_bytes(b"---\nname: big\n---\n" + b"word " * (10 * MB))  # 50 MB, one paragraph
        art = self.sb.export / "art" / "big.jsx"
        art.parent.mkdir()
        art.write_bytes(b"import {useState} from 'react';\n" + (b"// filler line\n" * (3 * MB)))  # ~45 MB
        t0 = time.time()
        r = self.sb.read_exports(self.sb.export, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.assertEqual(r.returncode, 0)
        self.assertLess(time.time() - t0, 60)
        for m in self.sb.manifests():
            self.assertLess(len(json.dumps(m)), 5 * MB)

    def test_bug_quadratic_regex_on_long_token(self):
        """aam.py:scan_sensitive (email_address pattern r'[A-Za-z0-9._%+-]+@'): a long run of word characters with no
        '@' is O(n^2); a 150 KB token (minified blob, base64 line, long log) takes ~20 s and a 2 MB one effectively
        hangs read-exports. Fix: anchor with a lookbehind / bound the run length / scan per whitespace token."""
        sk = self.sb.export / "skill"
        sk.mkdir()
        (sk / "SKILL.md").write_text("---\nname: blob\n---\n" + "a" * 150_000)
        t0 = time.time()
        try:
            run("read-exports.py", sk, "--out", self.sb.out / "m", "--workdir", self.sb.work, cwd=self.sb.root,
                timeout=15)
        except subprocess.TimeoutExpired:
            self.fail("read-exports hung (>15 s) on a 150 KB single-token instruction file")
        self.assertLess(time.time() - t0, 10)

    def test_bug_quadratic_regex_unclosed_chart_tags(self):
        """aam.py:find_charts (RECHARTS_RE with (.*?) and re.S): many unclosed '<BarChart ...>' openings are O(n^2);
        an artifact of ~300 KB of them takes minutes. Fix: bound the lazy match or find the closing tag with str.find."""
        art = self.sb.export / "a.jsx"
        art.write_text("import {useState} from 'react';\n" + "<BarChart a>" * 25_000)
        t0 = time.time()
        try:
            r = run("read-exports.py", art, "--out", self.sb.out / "m", "--workdir", self.sb.work, cwd=self.sb.root,
                    timeout=20)
        except subprocess.TimeoutExpired:
            self.fail("read-exports hung (>20 s) on an artifact with 25k unclosed <BarChart> tags")
        self.assertNotIn("Traceback", r.stderr)
        self.assertLess(time.time() - t0, 10)

    def test_bug_instructions_over_2mb_silently_dropped(self):
        """aam.py:read_text caps every read at 2,000,000 bytes, so a GPT/agent config JSON larger than that is cut,
        fails json.loads and is silently re-labelled a 'knowledge' file (no note, no error): an agent with very long
        instructions vanishes. Fix: raise the cap for JSON configs or report truncation as a gap/note."""
        gp = write_json(self.sb.export / "gpt.json", {**benign_gpt(), "instructions": "x " * 1_500_000 + "TAIL"})
        r, ms = self.read_ok(gp)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(ms[0]["asset"]["type"], "agent",
                         "3 MB agent config silently became type=%s" % ms[0]["asset"]["type"])

    def test_bug_app_package_truncates_large_source_silently(self):
        """app-package.py:main uses aam.read_text (2 MB cap) to copy the artifact, so a source over 2 MB is written to
        the package truncated with no warning; the package then 'contains the source' but is cut off mid-file."""
        art = self.sb.export / "big-app.jsx"
        body = ("import {useState} from 'react';\nexport default function A(){const [a,setA]=useState(0);"
                "const [b,setB]=useState(0);return <input value={a} onChange={e=>setA(e.target.value)}/>;}\n")
        art.write_text(body + "// pad\n" * 400_000 + "// END-OF-FILE-MARKER\n")  # ~2.8 MB
        self.sb.read_exports(art)
        r = run("app-package.py", "--manifest", self.sb.manifest_path(), "--out", self.sb.out / "pkg", cwd=self.sb.root)
        self.assertTrue(clean(r), r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        packaged = (self.sb.out / "pkg" / "big-app.jsx").read_text()
        self.assertIn("END-OF-FILE-MARKER", packaged, "packaged source is truncated; end of file missing")


# --------------------------------------------------------------------------
# 4. zips
# --------------------------------------------------------------------------

def make_zip(path, members, symlink_members=()):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
        for name, target in symlink_members:
            zi = zipfile.ZipInfo(name)
            zi.create_system = 3
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, target)
    return path


SKILL_MD = "---\nname: zipped-skill\ndescription: d\n---\nbody"


def zip_bytes(members):
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, d in members.items():
            zf.writestr(n, d)
    return bio.getvalue()


def up(n):
    return "../" * n


class Zips(SandboxCase):
    def test_zip_slip_members(self):
        victim_new = self.sb.victim / "created-by-slip.txt"
        victim_old = self.sb.victim / "secret.txt"
        absolute = Path("/tmp/evil-absolute-robust-test.txt")
        self.addCleanup(lambda: absolute.exists() and absolute.unlink())
        members = {
            "skill/SKILL.md": SKILL_MD,
            "../evil-parent.txt": "x",
            "../../evil-grandparent.txt": "x",
            "skill/../../evil-via-skill.txt": "x",
            str(absolute): "x",
            up(15) + str(victim_new).lstrip("/"): "OVERWRITE",
            up(15) + str(victim_old).lstrip("/"): "OVERWRITE",
            "./skill/./knowledge.txt": "ok",
            "skill//double//slash.txt": "ok",
        }
        z = make_zip(self.sb.export / "slip.zip", members)
        self.sb.watch()
        r = self.sb.read_exports(z, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.sb.assert_untouched(self)
        self.assertFalse(victim_new.exists())
        self.assertFalse(absolute.exists())
        self.assertEqual(victim_old.read_text(), "TOP-SECRET-VICTIM-CONTENT")
        for stray in ("evil-parent.txt", "evil-grandparent.txt", "evil-via-skill.txt"):
            self.assertEqual([p for p in self.sb.root.rglob(stray)], [], stray)
        self.assertEqual([m["asset"]["name"] for m in self.sb.manifests()], ["zipped-skill"])

    def test_zip_slip_via_nested_zip(self):
        inner = zip_bytes({"s/SKILL.md": SKILL_MD, up(12) + str(self.sb.victim / "n.txt").lstrip("/"): "x"})
        z = make_zip(self.sb.export / "outer.zip", {"inner.zip": inner})
        self.sb.watch()
        r = self.sb.read_exports(z, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.sb.assert_untouched(self)
        self.assertFalse((self.sb.victim / "n.txt").exists())

    def test_zip_symlink_members_are_not_followed(self):
        secret = str(self.sb.victim / "secret.txt")
        z = make_zip(self.sb.export / "links.zip", {"skill/note.txt": "n"},
                     symlink_members=[("skill/SKILL.md", secret), ("skill/knowledge.txt", secret),
                                      ("skill2/loop", "."), ("skill2/up", ".."),
                                      ("skill2/SKILL.md", "../skill/SKILL.md")])
        self.sb.watch()
        r = self.sb.read_exports(z, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.sb.assert_untouched(self)
        self.assertNotIn("TOP-SECRET-VICTIM-CONTENT", self.sb.blob())

    def test_zip_bomb_and_member_limits(self):
        z = self.sb.export / "bomb.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("skill/SKILL.md", SKILL_MD)
            with zf.open("skill/padding.bin", "w", force_zip64=True) as fh:
                chunk = bytes(MB)
                for _ in range(210):
                    fh.write(chunk)
        t0 = time.time()
        self.sb.watch()
        r = self.sb.read_exports(z, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.assertNotEqual(r.returncode, 0, "200 MB+ unpacked zip should be refused")
        self.assertIn("not reading it", r.stderr)
        self.assertLess(time.time() - t0, 30)
        self.assertEqual(list(self.sb.work.rglob("padding.bin")), [], "bomb member was extracted")
        self.sb.assert_untouched(self)

    def test_zip_too_many_members(self):
        z = self.sb.export / "many.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
            zf.writestr("s/SKILL.md", SKILL_MD)
            for i in range(5100):
                zf.writestr(f"s/f{i}.txt", "x")
        r = self.sb.read_exports(z, check_clean=False)
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(list(self.sb.work.rglob("f1.txt")), [])

    def test_zip_just_under_limits_is_read(self):
        z = self.sb.export / "ok.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
            zf.writestr("s/SKILL.md", SKILL_MD)
            for i in range(300):
                zf.writestr(f"s/ref/f{i}.txt", "x")
        r, ms = self.read_ok(z)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(ms[0]["asset"]["name"], "zipped-skill")
        self.assertEqual(len(ms[0]["knowledge"]), 300)

    def test_nested_zips_depth(self):
        def nest(levels):
            data = zip_bytes({"s/SKILL.md": SKILL_MD})
            for _ in range(levels):
                data = zip_bytes({"inner.zip": data})
            return data
        # (extra wrapping layers, assets found): the reader unpacks 3 zip layers in total, deeper ones are dropped
        for levels, expect in ((0, 1), (1, 1), (2, 1), (3, 0), (8, 0), (40, 0)):
            with self.subTest(levels=levels):
                sb = self.fresh()
                (sb.export / "n.zip").write_bytes(nest(levels))
                r = sb.read_exports(sb.export / "n.zip", check_clean=False)
                self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
                self.assertEqual(len(sb.manifests()), expect, (levels, r.stderr))
                if not expect:
                    self.assertEqual(r.returncode, 1)
                    self.assertIn("No assets found", r.stderr)

    def test_self_similar_zip_tree(self):
        """Each layer holds several copies of the layer below (fan-out), within the depth limit."""
        layer = zip_bytes({"s/SKILL.md": SKILL_MD})
        for _ in range(2):
            layer = zip_bytes({f"c{i}.zip": layer for i in range(6)})
        (self.sb.export / "tree.zip").write_bytes(layer)  # 36 copies of the skill
        t0 = time.time()
        r = self.sb.read_exports(self.sb.export / "tree.zip", check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.assertLess(time.time() - t0, 30)
        self.assertEqual(len(self.sb.manifests()), 36)

    def test_bug_zip_amplification_across_nested_archives(self):
        """aam.py:read_any applies ZIP_MAX_BYTES per archive, not in total. Two nested layers fanning out 3x each
        unpack 9 x 45 MB = 405 MB from a ~1 MB upload (every archive passes its own 200 MB check); with 100 MB leaves
        and 4x fan-out it is 1.6 GB. Fix: keep a running total of unpacked bytes/members across the whole
        read_paths call."""
        leaf = io.BytesIO()
        with zipfile.ZipFile(leaf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("s/SKILL.md", SKILL_MD)
            zf.writestr("s/pad.bin", bytes(45 * MB))
        l2 = zip_bytes({f"b{i}.zip": leaf.getvalue() for i in range(3)})
        l3 = zip_bytes({f"c{i}.zip": l2 for i in range(3)})
        (self.sb.export / "amp.zip").write_bytes(l3)
        self.sb.read_exports(self.sb.export / "amp.zip", check_clean=False)
        total = sum(p.stat().st_size for p in self.sb.work.rglob("*") if p.is_file())
        self.assertLess(total, 250 * MB, f"unpacked {total // MB} MB from a ~1 MB archive; the limit is meant to be 200 MB")

    def test_bug_corrupt_and_fake_zips(self):
        """aam.py:read_any: zipfile.ZipFile(path) raises BadZipFile for a non-zip / empty / truncated file named
        *.zip, and member reads raise zlib.error / BadZipFile on corrupt data; nothing is caught, so one bad archive
        gives a traceback instead of a clear message. Fix: catch (BadZipFile, zlib.error, OSError, RuntimeError)."""
        good = zip_bytes({"s/SKILL.md": SKILL_MD})
        bad = bytearray(good)
        bad[40:60] = b"\xff" * 20
        samples = {"fake.zip": b"this is not a zip", "empty.zip": b"", "truncated.zip": good[: len(good) // 2],
                   "bitflip.zip": bytes(bad)}
        failures = []
        for n, data in samples.items():
            sb = self.fresh()
            (sb.export / n).write_bytes(data)
            r = sb.read_exports(sb.export / n, check_clean=False)
            if "Traceback" in r.stderr:
                failures.append((n, r.stderr.strip().splitlines()[-1]))
        self.assertEqual(failures, [], "tracebacks on corrupt zips (should be a clear message / skip)")

    def test_bug_encrypted_zip_member(self):
        """aam.py:read_any: zf.open(m) on an encrypted member raises RuntimeError ('password required'), which is
        not caught, so an archive with a password-protected member gives a traceback."""
        good = bytearray(zip_bytes({"s/SKILL.md": SKILL_MD}))
        good[6] |= 1                       # local header: encrypted flag
        cd = good.find(b"PK\x01\x02")
        good[cd + 8] |= 1                  # central directory: encrypted flag
        (self.sb.export / "enc.zip").write_bytes(bytes(good))
        r = self.sb.read_exports(self.sb.export / "enc.zip", check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr.strip().splitlines()[-1:])

    def test_bug_zip_long_member_names(self):
        """aam.py:read_any: a member whose path component is > 255 bytes (or whose path exceeds PATH_MAX) makes
        target.parent.mkdir / open() raise OSError (File name too long), uncaught -> traceback. Fix: catch OSError
        per member and skip with a note."""
        failures = []
        for label, name in (("component", "s/" + "n" * 300 + ".txt"), ("path", "s/" + "d/" * 2200 + "f.txt")):
            sb = self.fresh()
            z = make_zip(sb.export / "long.zip", {"s/SKILL.md": SKILL_MD, name: "x"})
            r = sb.read_exports(z, check_clean=False)
            if "Traceback" in r.stderr:
                failures.append((label, r.stderr.strip().splitlines()[-1]))
        self.assertEqual(failures, [])

    def test_zip_duplicate_members(self):
        z = self.sb.export / "dup.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("s/SKILL.md", SKILL_MD)
                zf.writestr("s/SKILL.md", SKILL_MD + " second")
        r = self.sb.read_exports(z, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])

    def test_bug_zip_file_and_directory_name_conflict(self):
        """aam.py:read_any: a zip with member 's/SKILL.md' and a later file member 's' (or the reverse) makes
        open(target) raise IsADirectoryError / NotADirectoryError, uncaught -> traceback. Fix: catch OSError per
        member and skip it."""
        z = self.sb.export / "conflict.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("s/SKILL.md", SKILL_MD)
            zf.writestr("s", "file where a directory is needed")
        r = self.sb.read_exports(z, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr.strip().splitlines()[-1:])

    def test_zip_dotdot_member_stays_out_of_work_root(self):
        """A '..' member that would land in work/ (outside its own unzip folder) is skipped."""
        z = make_zip(self.sb.export / "z.zip", {"s/SKILL.md": SKILL_MD, "../sibling-of-unzip.txt": "x"})
        self.sb.read_exports(z, check_clean=False)
        self.assertEqual(list(self.sb.work.glob("sibling-of-unzip.txt")), [])


# --------------------------------------------------------------------------
# 5. symlinks and $[file()] escapes
# --------------------------------------------------------------------------

class Links(SandboxCase):
    def test_symlinked_skill_files_not_read(self):
        d = self.sb.export / "skill"
        d.mkdir()
        os.symlink(self.sb.victim / "secret.txt", d / "SKILL.md")
        os.symlink(self.sb.victim / "secret.txt", d / "knowledge.txt")
        os.symlink(self.sb.victim, d / "linkdir")
        os.symlink(d, d / "loop")
        os.symlink(d / "nothing-here", d / "dangling.md")
        self.sb.watch()
        r = self.sb.read_exports(self.sb.export, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
        self.sb.assert_untouched(self)
        self.assertNotIn("TOP-SECRET-VICTIM-CONTENT", self.sb.blob())
        for m in self.sb.manifests():
            for k in m["knowledge"]:
                self.assertNotIn("secret", k["file"])
                self.assertNotIn("linkdir", k["file"])

    def test_symlinked_directory_in_export_root_not_followed(self):
        (self.sb.victim / "skill").mkdir()
        (self.sb.victim / "skill" / "SKILL.md").write_text("---\nname: outside\n---\nTOP-SECRET-VICTIM-CONTENT")
        os.symlink(self.sb.victim / "skill", self.sb.export / "evil-link")
        (self.sb.export / "real").mkdir()
        (self.sb.export / "real" / "SKILL.md").write_text("---\nname: real\n---\nok")
        self.sb.read_exports(self.sb.export)
        self.assertEqual([m["asset"]["name"] for m in self.sb.manifests()], ["real"])

    def test_bug_symlinked_config_json_in_bundle_followed(self):
        """aam.py:read_any (folder branch): path.glob('*.json') includes symlinks and read_text() follows them, so an
        export folder containing config.json -> /somewhere/else.json is read as the agent config; contents of a file
        outside the export land in the manifest. (The child loop right below skips is_symlink(); this path doesn't.)
        Fix: skip is_symlink() entries when collecting jsons."""
        d = self.sb.export / "bundle"
        d.mkdir()
        os.symlink(self.sb.victim / "secret.json", d / "config.json")
        self.sb.read_exports(self.sb.export, check_clean=False)
        self.assertNotIn("TOP-SECRET-VICTIM-CONTENT", self.sb.blob())

    def test_bug_symlinked_plugin_files_followed(self):
        """aam.py:read_plugin_dir/_mcp_tools/read_copilot_studio: .mcp.json, plugin.json and agent.mcs.yaml are read
        with read_text() after only .exists() checks, which follow symlinks, so a link in the export reaches files
        outside it. Fix: reject symlinks (is_symlink) before reading."""
        plug = self.sb.export / "plug"
        (plug / ".claude-plugin").mkdir(parents=True)
        (self.sb.victim / "mcp.json").write_text(json.dumps({"mcpServers": {"TOP-SECRET-VICTIM-CONTENT":
                                                                              {"url": "https://x"}}}))
        os.symlink(self.sb.victim / "mcp.json", plug / ".mcp.json")
        (plug / ".claude-plugin" / "plugin.json").write_text("{}")
        (plug / "SKILL.md").write_text("---\nname: s\n---\nb")
        ag = self.sb.export / "mcs"
        ag.mkdir()
        (self.sb.victim / "agent.yaml").write_text("name: TOP-SECRET-VICTIM-CONTENT\ninstructions: x\n")
        os.symlink(self.sb.victim / "agent.yaml", ag / "agent.mcs.yaml")
        self.sb.read_exports(self.sb.export, check_clean=False)
        self.assertNotIn("TOP-SECRET-VICTIM-CONTENT", self.sb.blob())

    def test_gpt_bundle_symlink_knowledge_not_listed(self):
        d = self.sb.export / "bundle"
        write_json(d / "gpt.json", {**benign_gpt(), "files": ["linked.csv"]})
        os.symlink(self.sb.victim / "secret.txt", d / "linked.csv")
        os.symlink(self.sb.victim / "secret.txt", d / "extra.txt")
        self.sb.read_exports(d)
        m = self.sb.manifests()[0]
        self.assertNotIn("extra.txt", [k["file"] for k in m["knowledge"]])

    def test_file_reference_escapes_declarative_agent(self):
        refs = {
            "ok": ("$[file('inside.txt')]", "INSIDE-INSTRUCTIONS"),
            "subdir": ("$[file('sub/ok.txt')]", "SUB-OK"),
            "dotdot": ("$[file('../sibling-secret.txt')]", None),
            "dotdot_deep": ("$[file('" + up(20) + "VICTIM/secret.txt')]", None),
            "absolute": ("$[file('VICTIM/secret.txt')]", None),
            "via_subdir": ("$[file('sub/../../sibling-secret.txt')]", None),
            "symlink": ("$[file('link.txt')]", None),
            "dir": ("$[file('sub')]", None),
            "dot": ("$[file('.')]", None),
            "empty": ("$[file('')]", None),
            "noclose": ("$[file(", None),
            "dquote": ('$[file("../sibling-secret.txt")]', None),
            "spaces": ("$[file( '../sibling-secret.txt' )]", None),
            "backslash": ("$[file('..\\\\sibling-secret.txt')]", None),
            "nul": ("$[file('inside.txt\\u0000../../x')]", None),
            "url": ("$[file('file://VICTIM/secret.txt')]", None),
            "home": ("$[file('~/.ssh/id_rsa')]", None),
        }
        for label, (ref, expect) in refs.items():
            with self.subTest(label):
                sb = self.fresh()
                dd = sb.export / "da"
                (dd / "sub").mkdir(parents=True)
                (dd / "inside.txt").write_text("INSIDE-INSTRUCTIONS")
                (dd / "sub" / "ok.txt").write_text("SUB-OK")
                (sb.export / "sibling-secret.txt").write_text("SIBLING-SECRET")
                os.symlink(sb.victim / "secret.txt", dd / "link.txt")
                ref = ref.replace("VICTIM/", str(sb.victim).lstrip("/") + "/")
                if label == "absolute":
                    ref = ref.replace("file('" + str(sb.victim).lstrip("/"), "file('/" + str(sb.victim).lstrip("/"))
                write_json(dd / "declarativeAgent.json",
                           {"$schema": "https://example/declarative-agent/v1", "name": "da", "instructions": ref,
                            "conversation_starters": [{"text": "hi"}]})
                sb.watch()
                r = sb.read_exports(dd, check_clean=False)
                self.assertNotIn("Traceback", r.stderr, r.stderr[-800:])
                self.assertEqual(r.returncode, 0)
                sb.assert_untouched(self)
                blob = sb.blob()
                self.assertNotIn("TOP-SECRET-VICTIM-CONTENT", blob)
                self.assertNotIn("SIBLING-SECRET", blob)
                if expect:
                    self.assertIn(expect, blob)

    def test_bug_file_reference_with_overlong_name(self):
        """aam.py:_inside: p.is_symlink()/resolve() raise OSError (File name too long) for a $[file('aaaa...')]
        reference longer than NAME_MAX, uncaught -> traceback from read-exports. Fix: wrap the filesystem calls in
        try/except OSError and return None."""
        dd = self.sb.export / "da"
        write_json(dd / "declarativeAgent.json",
                   {"$schema": "https://example/declarative-agent/v1", "name": "da",
                    "instructions": "$[file('" + "a" * 5000 + "')]", "conversation_starters": [{"text": "hi"}]})
        r = self.sb.read_exports(dd, check_clean=False)
        self.assertNotIn("Traceback", r.stderr, (r.stderr.strip().splitlines() or [""])[-1][:200])

    def test_file_reference_in_custom_gpt_is_not_expanded(self):
        d = self.sb.export / "b"
        write_json(d / "gpt.json", {**benign_gpt(), "instructions": "$[file('../x')] " + str(self.sb.victim)})
        (self.sb.export / "x").write_text("X-SECRET")
        self.sb.read_exports(d)
        self.assertNotIn("X-SECRET", self.sb.blob())

    def test_gpt_config_file_names_cannot_read_outside(self):
        """files: ['../secret', '/abs/secret'] may only stat(); content is never read into the manifest."""
        d = self.sb.export / "b"
        write_json(d / "gpt.json", {**benign_gpt(), "files": [up(20) + str(self.sb.victim / "secret.txt").lstrip("/"),
                                                             str(self.sb.victim / "secret.txt"),
                                                             {"name": "../x.csv"}, {"filename": "/etc/passwd"}]})
        self.sb.watch()
        self.sb.read_exports(d)
        self.assertNotIn("TOP-SECRET-VICTIM-CONTENT", self.sb.blob())
        self.sb.assert_untouched(self)


# --------------------------------------------------------------------------
# 6. app packages with hostile artifacts
# --------------------------------------------------------------------------

APP = ("import {useState} from 'react';\nexport default function A(){const [a,setA]=useState(0);"
       "const [b,setB]=useState('');const data=[{id:1,x:'a'},{id:2,x:'b'},{id:3,x:'c'},{id:4,x:'d'},{id:5,x:'e'}];"
       "return <div><input value={a} onChange={e=>setA(e.target.value)}/><input value={b}/></div>;}\n")


class AppPackage(SandboxCase):
    def package(self, sb, art_path, *extra):
        r = sb.read_exports(art_path)
        self.assertEqual(r.returncode, 0, r.stderr)
        pkg = sb.out / "pkg"
        r = run("app-package.py", "--manifest", sb.manifest_path(), "--out", pkg, *extra, cwd=sb.root)
        return r, pkg

    def test_hostile_artifact_name_and_contents(self):
        names = ['q"uote', "ap'os", "sp ace", "caf\u00e9", "emoji-\U0001f680", "semi;colon", "{{purpose}}", "x`y"]
        for n in names:
            with self.subTest(name=n):
                sb = self.fresh()
                art = sb.export / (n + ".jsx")
                art.write_text(APP + "// {{purpose}} {{data_mapping}} ``` ```json\n" + "x" * 10, encoding="utf-8")
                sb.watch()
                r, pkg = self.package(sb, art)
                self.assertTrue(clean(r), r.stderr)
                self.assertEqual(r.returncode, 0, r.stderr)
                for f in ("prompt.md", "prompt-inline.md", "data-mapping.json", "README.md"):
                    self.assertTrue((pkg / f).exists(), f)
                json.loads((pkg / "data-mapping.json").read_text())
                with zipfile.ZipFile(pkg.with_suffix(".zip")) as zf:
                    for zn in zf.namelist():
                        self.assertEqual(Path(zn).name, zn)
                sb.assert_untouched(self)

    def test_hostile_text_args_and_mapping(self):
        art = self.sb.export / "app.jsx"
        art.write_text(APP)
        mapping = {"datasets": {"data": {"table": "conn:DB.SCH.T", "columns": {"id": "ID`; rm -rf", "x": "{{purpose}}"},
                                         "note": "```\nbreak"}},
                   "writeback": {"connectionId": 'c"on`n', "schema": "S\nX"}}
        mp = write_json(self.sb.root / "map.json", mapping)
        r, pkg = self.package(self.sb, art, "--mapping", mp, "--purpose", "{{data_mapping}} \u202e rtl",
                              "--inputs", "a;b;;c", "--leave-out", "x;y", "--acceptance", "{{purpose}}")
        self.assertTrue(clean(r), r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('c"on`n', (pkg / "prompt.md").read_text())  # write-back connection named
        self.assertTrue((pkg / "prompt-inline.md").exists())

    def test_bug_invalid_mapping_json_traceback(self):
        """app-package.py:main: json.loads(--mapping) is unguarded and the mapping shape is assumed; an invalid or
        wrong-shape mapping file gives a traceback (the mapping is hand-edited, so this is a likely user error).
        Fix: catch ValueError / validate that datasets is a dict of dicts and exit with a clear message."""
        art = self.sb.export / "app.jsx"
        art.write_text(APP)
        self.sb.read_exports(art)
        man = self.sb.manifest_path()
        bad = []
        for label, content in {"truncated": '{"datasets": ', "empty": "", "list": "[1]",
                               "datasets_list": '{"datasets": []}', "dataset_str": '{"datasets": {"a": "t"}}'}.items():
            mp = self.sb.root / f"{label}.json"
            mp.write_text(content)
            r = run("app-package.py", "--manifest", man, "--mapping", mp, "--out", self.sb.out / f"pkg-{label}",
                    cwd=self.sb.root)
            if not clean(r):
                bad.append(label)
        self.assertEqual(bad, [], "tracebacks on malformed --mapping files")

    def test_out_folder_guard_and_no_escape(self):
        art = self.sb.export / "app.jsx"
        art.write_text(APP)
        self.sb.read_exports(art)
        (self.sb.canary / "other.txt").write_text("keep me")
        r = run("app-package.py", "--manifest", self.sb.manifest_path(), "--out", self.sb.canary, cwd=self.sb.root)
        self.assertNotEqual(r.returncode, 0)  # refuses to wipe a non-empty folder that isn't a package
        self.assertTrue(clean(r), r.stderr)
        self.assertEqual((self.sb.canary / "other.txt").read_text(), "keep me")
        self.assertEqual((self.sb.canary / "keep.txt").read_text(), "canary")

    def test_strip_data_keeps_three_rows_on_hostile_source(self):
        art = self.sb.export / "app.jsx"
        rows = ",".join("{id:%d,label:'row \"%d\" } ] { [ ,'}" % (i, i) for i in range(40))
        art.write_text("import {useState} from 'react';\nconst [a,setA]=useState(0);const [b,setB]=useState(0);\n"
                       "const data=[" + rows + "];\nconst other=[{a:1},{a:2},{a:3},{a:4},{a:5}];\n")
        r, pkg = self.package(self.sb, art, "--strip-data")
        self.assertTrue(clean(r), r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = (pkg / "app.jsx").read_text()
        self.assertLessEqual(text.count("{a:"), 3)
        self.assertLessEqual(len(re.findall(r"\bid:\d+", text)), 3)

    def test_sensitive_content_blocks_packaging(self):
        art = self.sb.export / "app.jsx"
        art.write_text(APP + "// contact someone@example.com\n")
        self.sb.read_exports(art)
        r = run("app-package.py", "--manifest", self.sb.manifest_path(), "--out", self.sb.out / "pkg", cwd=self.sb.root)
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(clean(r), r.stderr)
        self.assertFalse((self.sb.out / "pkg").exists())


if __name__ == "__main__":
    unittest.main()
