"""Offline incident routing and JNFS evidence checks. No Bot or issue access."""
from contextlib import chdir, redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SKILLS = Path(__file__).resolve().parents[1] / ".agents/skills"


class Investigation(unittest.TestCase):
    def test_discover_specialist_skills_without_router(self):
        lookup = runpy.run_path(str(SKILLS.parents[1] / "tools/orca/find_skill.py"))["lookup"]
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            for term, name in (("event.dmp", "local-crash-analysis"), ("源码调研", "unity-source-research"),
                               ("NativeTests", "unity-engine-test"), ("Profiler", "analysis-profiler-data")):
                with self.subTest(term=term):
                    hits = lookup(Path(tmp), "shared", "--keywords", [term])
                    self.assertIn(name, [hit["name"] for hit in hits])
                    self.assertTrue((SKILLS / name / "SKILL.md").is_file())

    def test_explicit_dump_takes_precedence_and_can_skip_report_file(self):
        script = SKILLS / "local-crash-analysis/scripts/analyze_crash.py"
        with (tempfile.TemporaryDirectory() as tmp, chdir(tmp),
              redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO())):
            folder = Path(tmp)
            legacy = folder / "crash.dmp"
            event = folder / "event.dmp"
            legacy.touch()
            event.touch()
            other = folder / "other"
            other.mkdir()
            (other / "Player.log").touch()
            spec = importlib.util.spec_from_file_location("analyze_crash", script)
            analyzer = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(analyzer)
            self.assertEqual(analyzer.discover_files(folder)["dmp"], legacy)
            self.assertIsNone(analyzer.discover_files(folder, dump=event)["player_log"])
            result = {"modules": [{"key": "unityplayer", "display": "UnityPlayer.dll",
                                   "base": 4096, "size": 1024}]}
            with (patch.object(sys, "argv", [str(script), str(event), "--output", "-"]),
                  patch.dict(sys.modules, {"minidump": object(), "pefile": object()}),
                  patch.object(analyzer, "parse_crash_dmp", return_value=result) as parse):
                analyzer.main()
            parse.assert_called_once_with(event, {})
            self.assertFalse((folder / "crash-report.txt").exists())
            self.assertFalse((folder / "-").exists())
            self.assertIn("PC 包体崩溃", out.getvalue())

    def test_index_covers_installed_skills(self):
        import re
        index = (SKILLS / "README.md").read_text(encoding="utf-8")
        listed = set(re.findall(r"\]\(([\w.-]+)/SKILL\.md\)", index))
        self.assertEqual(listed, {p.parent.name for p in SKILLS.glob("*/SKILL.md")})

    def test_specialist_evidence_stays_in_domain_skill(self):
        root = SKILLS / "jnfs-package-inspect"
        self.assertIn("](references/virtual-texturing.md)", (root / "SKILL.md").read_text(encoding="utf-8"))
        guide = (root / "references/virtual-texturing.md").read_text(encoding="utf-8")
        for term in ("BuildSVT.log", "TextureStack", "GTS", "GTP", "InternalPath", "jnfs_verified"):
            self.assertIn(term, guide)

    def test_granite_manifest_is_not_proof_of_data(self):
        # Two distinct synthetic resources, one index mapping, no .data file.
        # Repeated request offsets cannot identify either resource.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            paths = ["Assets/A.gtp", "Assets/B.gtp"]
            manifest = root / "manifest.json"
            entries = [dict(AssetPath=path, InternalPath=f"svt/{i}.gtp", Hash=f"{i:032x}",
                            PackageTag="base", FileSize=16000000) for i, path in enumerate(paths, 1)]
            manifest.write_text(json.dumps(entries), encoding="utf-8")
            index = root / "base.idx"
            index.write_bytes(struct.pack(">IIQ16s", 1, 0, 17, bytes.fromhex(entries[0]["Hash"])))
            script = SKILLS / "jnfs-package-inspect/scripts/jnfs_inspect.py"
            output = subprocess.run([sys.executable, "-B", "-X", "utf8", script, "lookup", manifest,
                                     "--game-data", root, "--asset-path", paths[0], "--asset-path", paths[1],
                                     "--json"], check=True, capture_output=True, encoding="utf-8", timeout=15)
            first, second = json.loads(output.stdout)
            self.assertEqual(first["special_bucket"], "svt")
            self.assertEqual(first["jnfs_package"], "base.idx")
            self.assertTrue(first["jnfs_verified"])
            self.assertTrue(second["in_package"])
            self.assertFalse(second["jnfs_verified"])
            self.assertEqual(set(root.iterdir()), {manifest, index})


if __name__ == "__main__":
    unittest.main()
