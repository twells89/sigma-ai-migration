"""Workstream G1: app packages built from the app-corpus fixtures.

Run: python3 -m unittest tests.test_app_packages   (from the skill folder)
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
import aam  # noqa: E402

CORPUS = SKILL / "fixtures" / "app-corpus"
SCRIPTS = SKILL / "scripts"
APPS = {
    "store-visit-form": {"datasets": {"stores": 9, "checklistItems": 4}, "network": False},
    "staffing-planner": {"datasets": {"weeklyPlan": 10}, "network": True},
    "ticket-summarizer": {"datasets": {"tickets": 8}, "network": True},
}
VARIANTS = {
    "plain": {"strip": False, "mapping": False},
    "strip": {"strip": True, "mapping": False},
    "mapping": {"strip": False, "mapping": True},
    "strip_mapping": {"strip": True, "mapping": True},
}


def run(script, *args, check=True):
    p = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f"{script} failed: {p.stderr}\n{p.stdout}")
    return p


def tree_hash(root: Path):
    return {str(p.relative_to(root)): hashlib.sha1(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class AppPackages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.exports = cls.tmp / "exports" / "claude" / "artifacts"
        cls.exports.mkdir(parents=True)
        for name in APPS:
            shutil.copy(CORPUS / f"{name}.jsx", cls.exports / f"{name}.jsx")
        cls.manifests = cls.tmp / "manifests"
        run("read-exports.py", cls.exports.parent, "--out", cls.manifests, "--workdir", cls.tmp / "work")
        cls.src_manifests = {}
        cls.pkgs = {}  # (app, variant) -> dict(out, manifest, proc)
        for app in APPS:
            found = [p for p in cls.manifests.glob("*.aam.json") if json.loads(p.read_text())["asset"]["name"] == app]
            assert len(found) == 1, (app, found)
            src_manifest = found[0]
            cls.src_manifests[app] = src_manifest
            for vname, v in VARIANTS.items():
                mp = cls.tmp / "m" / f"{app}-{vname}.aam.json"
                mp.parent.mkdir(exist_ok=True)
                shutil.copy(src_manifest, mp)
                out = cls.tmp / "pkgs" / vname / app
                args = ["--manifest", mp, "--out", out, "--purpose", "Test purpose.", "--inputs", "a;b"]
                if v["strip"]:
                    args.append("--strip-data")
                if v["mapping"]:
                    args += ["--mapping", CORPUS / f"{app}.mapping.json"]
                p = run("app-package.py", *args)
                cls.pkgs[(app, vname)] = {"out": out, "manifest": mp, "proc": p}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def each(self):
        for (app, vname), info in self.pkgs.items():
            with self.subTest(app=app, variant=vname):
                yield app, vname, info

    def test_fixtures_have_at_least_8_rows_each(self):
        for app, spec in APPS.items():
            ds = aam.extract_datasets((CORPUS / f"{app}.jsx").read_text())
            for name, n in spec["datasets"].items():
                self.assertEqual(len(ds[name]), n, (app, name))
            self.assertTrue(any(len(r) >= 8 for r in ds.values()), app)

    def test_fixtures_are_clean_of_sensitive_content(self):
        for app in APPS:
            self.assertEqual(aam.scan_sensitive((CORPUS / f"{app}.jsx").read_text()), [], app)

    def test_manifests_are_artifact_apps(self):
        for app, spec in APPS.items():
            m = json.loads(self.src_manifests[app].read_text())
            self.assertEqual(m["asset"]["type"], "artifact-app", app)
            self.assertEqual(m["artifact"]["framework"], "react")
            self.assertGreaterEqual(m["artifact"]["input_signals"], 2)
            self.assertEqual(sorted(d["name"] for d in m["artifact"]["hardcoded_datasets"]),
                             sorted(spec["datasets"]), app)
            self.assertEqual(bool(m["artifact"]["network_calls"]), spec["network"], app)

    def test_package_files_present(self):
        for app, vname, info in self.each():
            out = info["out"]
            for f in (f"{app}.jsx", "data-mapping.json", "prompt.md", "prompt-inline.md", "README.md"):
                self.assertTrue((out / f).is_file(), f)
            self.assertTrue(out.with_suffix(".zip").is_file())

    def test_zip_members_equal_folder_files(self):
        for app, vname, info in self.each():
            out = info["out"]
            with zipfile.ZipFile(out.with_suffix(".zip")) as zf:
                members = sorted(zf.namelist())
                self.assertEqual(members, sorted(p.name for p in out.iterdir()))
                for n in members:
                    self.assertEqual(zf.read(n), (out / n).read_bytes(), n)

    def test_manifest_marked_packaged(self):
        for app, vname, info in self.each():
            m = json.loads(info["manifest"].read_text())
            t = m["targets"]["sigma"]
            self.assertEqual(t["status"], "packaged")
            self.assertEqual(Path(t["app_package"]), info["out"].with_suffix(".zip").resolve())

    def test_strip_data_limits_rows(self):
        for app, vname, info in self.each():
            src = (info["out"] / f"{app}.jsx").read_text()
            ds = aam.extract_datasets(src)
            full = aam.extract_datasets((CORPUS / f"{app}.jsx").read_text())
            self.assertEqual(set(ds), set(full))
            for name, rows in ds.items():
                if VARIANTS[vname]["strip"]:
                    self.assertLessEqual(len(rows), 3, name)
                    self.assertEqual(rows, full[name][:len(rows)], name)  # sample rows are the first rows
                else:
                    self.assertEqual(len(rows), len(full[name]), name)
            if not VARIANTS[vname]["strip"]:
                self.assertEqual(src, (CORPUS / f"{app}.jsx").read_text())

    def test_stripped_source_keeps_app_logic(self):
        for app in APPS:
            s = (self.pkgs[(app, "strip")]["out"] / f"{app}.jsx").read_text()
            self.assertIn("export default function", s)
            self.assertIn("useState", s)
            self.assertIn("sample only", s)

    def test_readme_reports_strip_state(self):
        for app, vname, info in self.each():
            readme = (info["out"] / "README.md").read_text()
            if VARIANTS[vname]["strip"]:
                self.assertIn("trimmed to sample rows", readme)
            else:
                self.assertIn("Consider --strip-data", readme)

    def test_mapping_written_through(self):
        for app, vname, info in self.each():
            written = json.loads((info["out"] / "data-mapping.json").read_text())
            if VARIANTS[vname]["mapping"]:
                self.assertEqual(written, json.loads((CORPUS / f"{app}.mapping.json").read_text()))
                # placeholder table ids still count as unmapped (by design); the stub text must be gone
                self.assertNotIn("fill in from Sigma MCP", (info["out"] / "data-mapping.json").read_text())
            else:
                self.assertEqual(sorted(written["datasets"]), sorted(APPS[app]["datasets"]))
                self.assertNotIn("writeback", written)
                self.assertIn("UNMAPPED", (info["out"] / "README.md").read_text())
                self.assertIn("WARNING", info["proc"].stdout)

    def test_prompts_name_writeback_connection_and_schema(self):
        for app, vname, info in self.each():
            wb = json.loads((CORPUS / f"{app}.mapping.json").read_text())["writeback"]
            for f in ("prompt.md", "prompt-inline.md"):
                text = (info["out"] / f).read_text()
                if VARIANTS[vname]["mapping"]:
                    self.assertIn(wb["connectionId"], text, f)
                    self.assertIn(wb["schema"], text, f)
                    self.assertIn("input tables", text, f)
                else:
                    self.assertNotIn("<WRITEBACK_CONNECTION_ID>", text, f)

    def test_prompts_list_mapped_tables(self):
        for app in APPS:
            text = (self.pkgs[(app, "mapping")]["out"] / "prompt.md").read_text()
            for name in APPS[app]["datasets"]:
                self.assertIn(f"`{name}`", text)
            self.assertIn("DB.SCHEMA.", text)

    def test_prompt_inline_contains_source_and_mapping(self):
        for app, vname, info in self.each():
            inline = (info["out"] / "prompt-inline.md").read_text()
            src = (info["out"] / f"{app}.jsx").read_text().rstrip()
            mapping = (info["out"] / "data-mapping.json").read_text().strip()
            self.assertIn(src, inline)
            self.assertIn(json.dumps(json.loads(mapping), indent=2), inline)
            self.assertNotIn("attached", inline.replace("attach the mapped", "").replace("attached to", "")
                             .split("## Data mapping")[0].replace("Attach", ""), "inline prompt still says 'attached'")

    def test_prompt_md_references_uploads(self):
        for app, vname, info in self.each():
            text = (info["out"] / "prompt.md").read_text()
            self.assertIn(f"{app}.jsx", text)
            self.assertIn("data-mapping.json", text)
            self.assertNotIn("{{", text)
            self.assertNotIn("{{", (info["out"] / "prompt-inline.md").read_text())

    def test_inputs_and_purpose_land_in_prompt(self):
        for app, vname, info in self.each():
            text = (info["out"] / "prompt.md").read_text()
            self.assertIn("Test purpose.", text)
            self.assertIn("- a\n- b", text)

    def test_network_call_reported_as_gap(self):
        for app, spec in APPS.items():
            if not spec["network"]:
                continue
            for vname in VARIANTS:
                info = self.pkgs[(app, vname)]
                m = json.loads(info["manifest"].read_text())
                gaps = m["targets"]["sigma"]["gaps"]
                self.assertTrue(any("network/model calls" in g for g in gaps), (app, gaps))
                self.assertIn("network/model calls", (info["out"] / "README.md").read_text())
                self.assertIn("calls an API or the chat model", (info["out"] / "prompt.md").read_text())

    def test_no_network_app_has_no_network_gap(self):
        info = self.pkgs[("store-visit-form", "plain")]
        self.assertNotIn("network/model calls", (info["out"] / "README.md").read_text())
        self.assertNotIn("calls an API", (info["out"] / "prompt.md").read_text())

    def test_no_secrets_in_packages(self):
        for app, vname, info in self.each():
            for f in info["out"].iterdir():
                self.assertEqual(aam.scan_sensitive(f.read_text()), [], f.name)

    def test_nothing_written_outside_out(self):
        base = Path(tempfile.mkdtemp())
        try:
            shutil.copy(CORPUS / "staffing-planner.jsx", base / "staffing-planner.jsx")
            run("read-exports.py", base / "staffing-planner.jsx", "--out", base / "man", "--workdir", base / "work")
            mp = next((base / "man").glob("*staffing-planner*.aam.json"))
            mapping = base / "map.json"
            shutil.copy(CORPUS / "staffing-planner.mapping.json", mapping)
            before_inputs = {p: p.read_bytes() for p in (base / "staffing-planner.jsx", mapping)}
            sandbox = base / "sandbox"
            sandbox.mkdir()
            out = sandbox / "pkg"
            before = tree_hash(base)
            run("app-package.py", "--manifest", mp, "--mapping", mapping, "--strip-data", "--out", out)
            after = tree_hash(base)
            changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
            allowed = {f"man/{mp.name}"}  # the manifest is updated by design
            for k in changed:
                self.assertTrue(k in allowed or k.startswith("sandbox/"), f"unexpected write: {k}")
            for p, b in before_inputs.items():
                self.assertEqual(p.read_bytes(), b)  # source artifact and mapping untouched
        finally:
            shutil.rmtree(base, ignore_errors=True)

    def test_rerun_into_same_out_is_idempotent(self):
        info = self.pkgs[("ticket-summarizer", "strip_mapping")]
        before = tree_hash(info["out"])
        run("app-package.py", "--manifest", info["manifest"], "--mapping", CORPUS / "ticket-summarizer.mapping.json",
            "--strip-data", "--purpose", "Test purpose.", "--inputs", "a;b", "--out", info["out"])
        self.assertEqual(tree_hash(info["out"]), before)

    def test_refuses_nonempty_foreign_out(self):
        info = self.pkgs[("ticket-summarizer", "plain")]
        d = Path(tempfile.mkdtemp())
        try:
            (d / "keep.txt").write_text("precious")
            p = run("app-package.py", "--manifest", info["manifest"], "--out", d, check=False)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual((d / "keep.txt").read_text(), "precious")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_sensitive_source_refused_without_flag(self):
        d = Path(tempfile.mkdtemp())
        try:
            (d / "leaky.jsx").write_text((CORPUS / "ticket-summarizer.jsx").read_text()
                                         + '\n// contact: jane.doe@example.com\n')
            run("read-exports.py", d / "leaky.jsx", "--out", d / "man", "--workdir", d / "w")
            mp = next((d / "man").glob("*leaky*.aam.json"))
            p = run("app-package.py", "--manifest", mp, "--out", d / "pkg", check=False)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse((d / "pkg").exists())
        finally:
            shutil.rmtree(d, ignore_errors=True)

    # ---- bugs found by G1 (failing on purpose; see docstrings) ----

    def _package_source(self, src, out_name="pkg", extra=()):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "edge-app.jsx").write_text(src)
        run("read-exports.py", d / "edge-app.jsx", "--out", d / "man", "--workdir", d / "w")
        mp = next((d / "man").glob("*edge-app*.aam.json"))
        run("app-package.py", "--manifest", mp, "--out", d / out_name, *extra)
        return d, mp

    def test_bug_zip_name_with_dot_in_out(self):
        """app-package.py:main uses out.with_suffix('.zip'), so --out pkg-v1.2 writes pkg-v1.zip (drops '.2'), not pkg-v1.2.zip."""
        d, mp = self._package_source((CORPUS / "ticket-summarizer.jsx").read_text(), out_name="pkg-v1.2")
        self.assertTrue((d / "pkg-v1.2.zip").is_file(), sorted(p.name for p in d.iterdir()))
        self.assertFalse((d / "pkg-v1.zip").exists())

    def test_bug_inline_prompt_fence_broken_by_backticks_in_source(self):
        """app-package.py:main wraps the source in a fixed ``` fence; an LLM-call app whose prompt contains ```json closes the fence early."""
        src = (CORPUS / "ticket-summarizer.jsx").read_text() + "\nconst FMT = `Reply as ```json fenced output`;\n"
        d, mp = self._package_source(src)
        inline = (d / "pkg" / "prompt-inline.md").read_text()
        src_part = inline.split("## Original source")[1]
        opener = next(l for l in src_part.splitlines() if l.startswith("`"))
        fence = opener[:len(opener) - len(opener.lstrip("`"))]
        # the fence that wraps the source must be longer than any backtick run inside it
        longest_inside = max(len(r) for r in __import__("re").findall(r"`+", src))
        self.assertGreater(len(fence), longest_inside)

    def test_bug_rows_in_source_counts_nested_braces(self):
        """aam.py:find_hardcoded_datasets sets rows = count of '{', so rows with nested objects or ${} inflate rows_in_source."""
        src = ('import React, { useState } from "react";\nconst items = [\n'
               + "".join(f'  {{ id: {i}, meta: {{ a: {i} }}, label: "r{i}" }},\n' for i in range(1, 6))
               + '];\nexport default function A() { const [v, setV] = useState(0); return <input value={v} onChange={(e) => setV(e.target.value)} />; }\n')
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "edge-app.jsx").write_text(src)
        run("read-exports.py", d / "edge-app.jsx", "--out", d / "man", "--workdir", d / "w")
        mp = next((d / "man").glob("*edge-app*.aam.json"))
        m = json.loads(mp.read_text())
        self.assertEqual(m["artifact"]["hardcoded_datasets"][0]["rows"], 5)


if __name__ == "__main__":
    unittest.main()
