"""Docs as tests: every script, flag and relative path the docs mention must exist.

Offline and fast: it only reads the docs and the scripts' source text.
"""
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ASSESS = SKILL.parent / "ai-assessment"
ROOT = SKILL.parents[3]
DOCS = [
    ROOT / "README.md",
    ROOT / "AGENTS.md",
    ROOT / "plugins" / "ai-to-sigma" / "README.md",
    SKILL / "SKILL.md",
    ASSESS / "SKILL.md",
    ROOT / "examples" / "plugs" / "README.md",
]
SCRIPT_DIRS = {SKILL.name: SKILL / "scripts", ASSESS.name: ASSESS / "scripts"}


def home_skill(doc):
    """The skill folder a doc's relative script paths are meant to be run from."""
    return ASSESS if doc.parent == ASSESS else SKILL


def find_script(doc, name):
    for d in (home_skill(doc) / "scripts", SKILL / "scripts", ASSESS / "scripts"):
        if (d / name).is_file():
            return d / name
    return None


def defined_flags(script):
    src = script.read_text()
    out = {"-h", "--help"}
    for call in re.findall(r"add_argument\(([^)]*)\)", src):
        # Option strings are the quoted names before the first keyword argument.
        head = re.split(r"\b\w+=", call)[0]
        out.update(n for n in re.findall(r"""["'](-[^"']+)["']""", head))
    return out, "add_argument" in src


def doc_commands(text):
    """Yield (script name, argument text) for every `...<name>.py args` in a doc."""
    seen = []
    # Full commands: python3 [path/]scripts/x.py args (backslash continuations allowed).
    for m in re.finditer(r"python3 (?:\S*/)?scripts/([\w-]+\.py)((?:[^\n`]|\\\n)*)", text):
        seen.append((m.group(1), m.group(2)))
    # Inline spans such as `build-agent-spec.py --tools-file`.
    for span in re.findall(r"`([^`\n]+)`", text):
        m = re.match(r"^(?:python3 )?(?:\S*/)?([\w-]+\.py)((?:\s.*)?)$", span)
        if m:
            seen.append((m.group(1), m.group(2)))
    return seen


class DocsMatchScripts(unittest.TestCase):
    def test_scripts_exist_and_flags_are_defined(self):
        problems, checked = [], 0
        for doc in DOCS:
            for name, args in doc_commands(doc.read_text()):
                script = find_script(doc, name)
                if script is None:
                    problems.append(f"{doc.name}: script {name} does not exist")
                    continue
                flags, uses_argparse = defined_flags(script)
                if not uses_argparse:
                    continue
                for flag in re.findall(r"(?<![\w-])(--?[A-Za-z][\w-]*)", args):
                    checked += 1
                    if flag not in flags:
                        problems.append(f"{doc.name}: {name} has no {flag}")
        self.assertGreater(checked, 30, "extractor found too few flags; has the doc format changed?")
        self.assertEqual(problems, [])

    def test_every_script_is_documented_in_skill_md(self):
        text = (SKILL / "SKILL.md").read_text()
        missing = [p.name for p in sorted((SKILL / "scripts").glob("*.py")) if p.name not in text]
        self.assertEqual(missing, [])


class DocsPaths(unittest.TestCase):
    EXTERNAL = {"scripts/get-token.sh"}  # lives in the sigma-api skill, not this repo
    PATHISH = re.compile(r"^(?:\.\./)*(?:refs|scripts|fixtures|templates|examples|plugins|docs)/[\w./-]*[\w/]$")

    def resolves(self, doc, rel):
        bases = [doc.parent, home_skill(doc), SKILL, ROOT]
        return any((b / rel).exists() for b in bases)

    def test_markdown_links_resolve(self):
        bad = []
        for doc in DOCS:
            for target in re.findall(r"\]\(([^)\s]+)\)", doc.read_text()):
                if re.match(r"^[a-z]+:|^#|^mailto:", target):
                    continue
                if not (doc.parent / target.split("#")[0]).exists():
                    bad.append(f"{doc.name}: {target}")
        self.assertEqual(bad, [])

    def test_backticked_paths_resolve(self):
        bad, checked = [], 0
        for doc in DOCS:
            for span in re.findall(r"`([^`\n]+)`", doc.read_text()):
                if "<" in span or "*" in span or span in self.EXTERNAL or not self.PATHISH.match(span):
                    continue
                checked += 1
                if not self.resolves(doc, span):
                    bad.append(f"{doc.name}: {span}")
        self.assertGreater(checked, 20)
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
