"""Workstream F: determinism.

Every CLI (read-exports, build-agent-program, build-agent-spec, app-package) is run
twice on the same inputs (and, for read-exports, on a second copy of the inputs in a
different folder). Output must be byte-identical apart from timestamps (exported_at) and
temp-dir prefixes, which are normalized here and nothing else.

Coverage: read-exports runs on ALL fixtures (fixtures/ + examples/plugs/exports/);
build-agent-program / build-agent-spec run on EVERY agent and skill manifest read from
them (spec in both --format rest and mcp); app-package runs on every artifact-app
manifest, with and without --strip-data.

Run: python3 -m unittest tests.test_determinism   (from the skill folder)
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
FIXTURES = SKILL / "fixtures"
PLUGS = SKILL.parents[3] / "examples" / "plugs" / "exports"
CORPUS = FIXTURES / "app-corpus"

DATE_RE = re.compile(r'"exported_at": "\d{4}-\d{2}-\d{2}"')
DIGEST_RE = re.compile(r"-[0-9a-f]{6}(?=\.aam\.json|\")")
UNZIP_RE = re.compile(r"(unzipped-[\w-]*?)-[0-9a-f]{8}")


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True)


def norm(text, prefixes):
    """Normalize ONLY temp-dir prefixes and the exported_at date."""
    for prefix, label in sorted(prefixes.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(prefix, label)
    return DATE_RE.sub('"exported_at": "<DATE>"', text)


def read_tree(root: Path, prefixes, text_norm=True):
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(root))
            if p.suffix == ".zip":
                out[rel] = p.read_bytes()
            else:
                out[rel] = norm(p.read_text(), prefixes) if text_norm else p.read_text()
    return out


def diff_keys(a, b):
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def sha(b):
    return hashlib.sha1(b).hexdigest()[:10]


class Determinism(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="det-"))
        # Two copies of the inputs in different folders (absolute paths differ).
        cls.roots = {}
        for label, rel in (("A", "alpha/in"), ("B", "beta/deeper/place")):
            root = cls.tmp / rel
            shutil.copytree(FIXTURES, root / "fixtures")
            shutil.copytree(PLUGS, root / "plugs")
            cls.roots[label] = root
        cls.prefixes = {str(cls.tmp / "alpha" / "in"): "<ROOT>", str(cls.tmp / "beta" / "deeper" / "place"): "<ROOT>"}
        cls.counts = {}
        # read-exports: A twice (same workdir path, run sequentially), B once.
        cls.read = {}
        for tag, label in (("A1", "A"), ("A2", "A"), ("B1", "B")):
            root = cls.roots[label]
            out = cls.tmp / tag / "manifests"
            p = run("read-exports.py", root / "fixtures", root / "plugs", "--out", out,
                    "--workdir", cls.tmp / label / "work")
            assert p.returncode == 0, p.stderr
            cls.read[tag] = {"out": out, "root": root, "proc": p}
        cls.counts["read-exports"] = len(list((cls.read["A1"]["out"]).glob("*.aam.json")))
        cls._build_all()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- helpers -----------------------------------------------------
    def pf(self, tag):
        r = self.read[tag]
        return {str(r["root"]): "<ROOT>", str(r["out"]): "<MANIFESTS>", str(self.tmp / tag): "<RUN>",
                str(self.tmp / ("A" if tag.startswith("A") else "B") / "work"): "<WORK>"}

    def manifests(self, tag):
        return {p.name: norm(p.read_text(), self.pf(tag)) for p in sorted(self.read[tag]["out"].glob("*.json"))}

    @classmethod
    def _build_all(cls):
        """Build programs, specs and packages twice from A1's manifests."""
        src = cls.read["A1"]["out"]
        mans = [(p, json.loads(p.read_text())) for p in sorted(src.glob("*.aam.json"))]
        cls.builds = {"program": {}, "spec-rest": {}, "spec-mcp": {}, "pkg": {}, "pkg-strip": {}}
        ins_dir = cls.tmp / "ins"
        ins_dir.mkdir()
        for p, m in mans:
            a = m["asset"]
            if a["type"] in ("agent", "skill"):
                ins = ins_dir / (a["id"] + ".md")
                ins.write_text(m["instructions"]["text"] or "")
                base = ["--manifest", p, "--instructions-file", ins]
                for n in (1, 2):
                    od = cls.tmp / f"build{n}"
                    od.mkdir(exist_ok=True)
                    cls.builds["program"].setdefault(a["id"], {})[n] = (
                        run("build-agent-program.py", *base, "--source", 'table:INODE1:"Orders"',
                            "--source", 'datamodel:DM1:EL1:"Customers"', "--out", od / (a["id"] + ".py")),
                        od, a["id"] + ".py")
                    spec_args = base + ["--table", "CONN1:DB.SCH.ORDERS", "--columns", "ORDER_ID,AMOUNT,REGION",
                                        "--table", "CONN1:DB.SCH.CUSTOMERS", "--columns", "CUST_ID,NAME",
                                        "--folder-id", "FOLDER1"]
                    cls.builds["spec-rest"].setdefault(a["id"], {})[n] = (
                        run("build-agent-spec.py", *spec_args, "--out", od / (a["id"] + ".rest.json")),
                        od, a["id"] + ".rest.json")
                    cls.builds["spec-mcp"].setdefault(a["id"], {})[n] = (
                        run("build-agent-spec.py", *spec_args, "--format", "mcp", "--out", od / (a["id"] + ".mcp.json")),
                        od, a["id"] + ".mcp.json")
            elif a["type"] == "artifact-app":
                for variant, flags in (("pkg", []), ("pkg-strip", ["--strip-data"])):
                    for n in (1, 2):
                        d = cls.tmp / f"{variant}{n}"
                        d.mkdir(exist_ok=True)
                        mp = d / "m" / p.name
                        mp.parent.mkdir(exist_ok=True)
                        shutil.copy(p, mp)
                        mapping = CORPUS / (Path(a["source"]["path"]).stem + ".mapping.json")
                        extra = ["--mapping", mapping] if mapping.exists() else []
                        out = d / a["id"]
                        proc = run("app-package.py", "--manifest", mp, "--out", out, "--purpose", "P.",
                                   "--inputs", "a;b", "--allow-sensitive", *extra, *flags)
                        cls.builds[variant].setdefault(a["id"], {})[n] = (proc, out, mp)
        cls.counts["build-agent-program"] = len(cls.builds["program"])
        cls.counts["build-agent-spec"] = len(cls.builds["spec-rest"])
        cls.counts["app-package"] = len(cls.builds["pkg"])

    def prefixes_for(self, n):
        return {str(self.tmp / f"build{n}"): "<OUT>", str(self.tmp / f"pkg{n}"): "<OUT>",
                str(self.tmp / f"pkg-strip{n}"): "<OUT>", str(self.tmp / "ins"): "<INS>",
                str(self.read["A1"]["out"]): "<MANIFESTS>", str(self.roots["A"]): "<ROOT>",
                str(self.tmp / "A" / "work"): "<WORK>"}

    # ---- sanity ------------------------------------------------------
    def test_coverage_is_broad(self):
        self.assertGreater(self.counts["read-exports"], 100)
        self.assertGreater(self.counts["build-agent-program"], 30)
        self.assertGreaterEqual(self.counts["app-package"], 6)

    # ---- read-exports ------------------------------------------------
    def test_read_exports_same_folder_twice_identical(self):
        a1, a2 = self.manifests("A1"), self.manifests("A2")
        self.assertEqual(sorted(a1), sorted(a2))
        self.assertEqual(diff_keys(a1, a2), [])

    def test_read_exports_stdout_identical(self):
        n = [norm(self.read[t]["proc"].stdout, self.pf(t)) for t in ("A1", "A2")]
        self.assertEqual(n[0], n[1])

    def test_read_exports_other_folder_same_content_modulo_id_digest(self):
        """Documented behaviour: only the 6-hex id digest (sha1 of the source path) differs across folders.

        refs/manifest.md and SKILL.md do not promise ids are stable across locations. Everything
        else (after normalizing the root prefix) must be identical, in the same order.
        """
        def strip(v):
            return DIGEST_RE.sub("-HASH", UNZIP_RE.sub(r"\1-H8", v))
        a, b = self.manifests("A1"), self.manifests("B1")
        self.assertEqual(len(a), len(b))
        self.assertEqual(sorted(strip(v) for v in a.values()), sorted(strip(v) for v in b.values()))

    def test_ids_depend_on_folder_location_current_behaviour(self):
        """Asset ids embed sha1(source path)[:6], so the same export in another folder gets new ids.

        Documented here as current behaviour (not asserted stable by the docs); owner decision.
        """
        a, b = set(self.manifests("A1")), set(self.manifests("B1"))
        a.discard("index.json"), b.discard("index.json")
        self.assertEqual(len(a & b), 0, "ids unexpectedly identical across folders")

    def test_bug_zip_asset_ids_depend_on_workdir(self):
        """aam.py:read_any hashes the unzip *destination* (inside --workdir), so asset ids of zip-sourced
        assets change whenever --workdir (default ./ai-migration/.work, i.e. cwd-relative) changes;
        fix: derive the digest from the archive path + member path, not the scratch dir."""
        zdir = self.tmp / "zipcase"
        zdir.mkdir()
        shutil.copy(FIXTURES / "gemini-skill" / "pipeline-explainer.zip", zdir / "pipeline-explainer.zip")
        ids = []
        for w in ("w1", "w2"):
            out = zdir / ("out-" + w)
            p = run("read-exports.py", zdir / "pipeline-explainer.zip", "--out", out, "--workdir", zdir / w)
            self.assertEqual(p.returncode, 0, p.stderr)
            ids.append(sorted(f.name for f in out.glob("*.aam.json")))
        self.assertEqual(ids[0], ids[1])

    def test_no_other_timestamps_in_manifests(self):
        """Sanity: after normalizing exported_at, no other date/time stamp differs between runs
        (fails if a new timestamp field appears that is not normalized)."""
        a1 = {k: v for k, v in self.manifests("A1").items()}
        stamps = set()
        for v in a1.values():
            stamps.update(re.findall(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", v))
        self.assertEqual(stamps, set())

    # ---- build scripts -----------------------------------------------
    def _compare_single(self, kind):
        bad = []
        for aid, runs in sorted(self.builds[kind].items()):
            (p1, d1, f1), (p2, d2, f2) = runs[1], runs[2]
            self.assertEqual(p1.returncode, p2.returncode, aid)
            if p1.returncode != 0:
                continue
            n1, n2 = self.prefixes_for(1), self.prefixes_for(2)
            if norm(p1.stdout + p1.stderr, n1) != norm(p2.stdout + p2.stderr, n2):
                bad.append(aid + ":stdout")
            t1, t2 = read_tree(d1, n1), read_tree(d2, n2)
            # restrict to this asset's files
            t1 = {k: v for k, v in t1.items() if k.startswith(f1[:-len(Path(f1).suffix)]) or k == f1}
            t2 = {k: v for k, v in t2.items() if k.startswith(f2[:-len(Path(f2).suffix)]) or k == f2}
            bad += [aid + ":" + k for k in diff_keys(t1, t2)]
        self.assertEqual(bad, [])

    def test_build_agent_program_twice_identical(self):
        self._compare_single("program")

    def test_build_agent_spec_rest_twice_identical(self):
        self._compare_single("spec-rest")

    def test_build_agent_spec_mcp_twice_identical(self):
        self._compare_single("spec-mcp")

    def test_builds_mostly_succeed(self):
        ok = sum(1 for r in self.builds["spec-rest"].values() if r[1][0].returncode == 0)
        self.assertGreater(ok, 20)

    def _compare_pkgs(self, kind):
        bad = []
        for aid, runs in sorted(self.builds[kind].items()):
            (p1, o1, m1), (p2, o2, m2) = runs[1], runs[2]
            self.assertEqual(p1.returncode, p2.returncode, aid)
            self.assertEqual(p1.returncode, 0, p1.stderr)
            n1, n2 = self.prefixes_for(1), self.prefixes_for(2)
            if norm(p1.stdout + p1.stderr, n1) != norm(p2.stdout + p2.stderr, n2):
                bad.append(aid + ":stdout")
            if diff_keys(read_tree(o1, n1), read_tree(o2, n2)):
                bad += [aid + ":" + k for k in diff_keys(read_tree(o1, n1), read_tree(o2, n2))]
            if norm(m1.read_text(), n1) != norm(m2.read_text(), n2):
                bad.append(aid + ":manifest-after-package")
        return bad

    def test_app_package_twice_identical_files(self):
        bad = [b for b in self._compare_pkgs("pkg") if not b.endswith(".zip")]
        self.assertEqual(bad, [])

    def test_app_package_strip_data_twice_identical_files(self):
        bad = [b for b in self._compare_pkgs("pkg-strip") if not b.endswith(".zip")]
        self.assertEqual(bad, [])

    def test_app_package_zip_members_identical(self):
        bad = []
        for kind in ("pkg", "pkg-strip"):
            for aid, runs in sorted(self.builds[kind].items()):
                zs = []
                for n in (1, 2):
                    z = Path(str(runs[n][1]) + ".zip")
                    with zipfile.ZipFile(z) as zf:
                        zs.append([(i.filename, sha(zf.read(i))) for i in zf.infolist()])
                if zs[0] != zs[1]:
                    bad.append(f"{kind}:{aid}")
        self.assertEqual(bad, [])

    def test_bug_app_package_zip_bytes_not_reproducible(self):
        """app-package.py zips files with ZipFile.write (stamps each member with the file's mtime), so the
        raw .zip bytes differ between runs even when contents are identical; fix: write ZipInfo with a
        fixed date_time (e.g. 1980-01-01) and fixed external_attr."""
        import time
        src = self.read["A1"]["out"]
        mp0 = next(p for p in sorted(src.glob("*.aam.json"))
                   if json.loads(p.read_text())["asset"]["type"] == "artifact-app")
        blobs = []
        for n in (1, 2):
            d = self.tmp / f"zipbytes{n}"
            (d / "m").mkdir(parents=True)
            mp = d / "m" / mp0.name
            shutil.copy(mp0, mp)
            p = run("app-package.py", "--manifest", mp, "--out", d / "pkg", "--allow-sensitive")
            self.assertEqual(p.returncode, 0, p.stderr)
            blobs.append((d / "pkg.zip").read_bytes())
            time.sleep(2.2)  # zip stamps 2-second mtimes
        self.assertEqual(sha(blobs[0]), sha(blobs[1]))

    def test_app_package_strip_differs_from_plain(self):
        """Guard against comparing identical-by-accident: stripped and plain source files should differ."""
        differing = 0
        for aid, runs in self.builds["pkg"].items():
            a = read_tree(runs[1][1], {})
            b = read_tree(self.builds["pkg-strip"][aid][1][1], {})
            differing += any(a[k] != b[k] for k in a if k in b and k not in ("README.md", "prompt.md", "prompt-inline.md"))
        self.assertGreater(differing, 0)


if __name__ == "__main__":
    unittest.main()
