"""Portable path regression tests. Run with python -B scripts/test_skill_paths.py."""

import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from check_skill_paths import SKILLS, check


class PathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name) / "测试 workspace"
        self.root = self.work / ".agents" / "skills"
        self.root.mkdir(parents=True)
        (self.work / ".git").mkdir()
        self.env = dict(os.environ, HOME=str(self.work), USERPROFILE=str(self.work),
                        CODEX_HOME=str(self.work / ".codex"))
        self.env.pop("T3_PROJECT_ROOT", None)

    def copy(self, name):
        dest = self.root / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(SKILLS / name, dest)
        return dest

    def cli(self, *args, cwd=None, code=0):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", *args],
                                cwd=cwd or self.work, env=self.env, capture_output=True,
                                encoding="utf-8", timeout=25)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return result.stdout + result.stderr

    def test_scan(self):
        skill = self.root / "example"
        skill.mkdir()
        entry = skill / "SKILL.md"
        entry.write_text("https://example.org/docs\n" + r"\d\d:\d\d" + "\n", encoding="utf-8")
        self.assertEqual(check(self.root), [])
        entry.write_text("D:/private/engine\n/home/example/data\n"
                         r"C:\Users\test\file" "\n"
                         "[missing](../absent/SKILL.md)\n"
                         "~/.claude/skills/example/scripts/run.py", encoding="utf-8")
        self.assertEqual(len(check(self.root)), 5)

    def test_readme_index_counts(self):
        skill = self.root / "example"
        skill.mkdir()
        (skill / "SKILL.md").write_text("# example\n", encoding="utf-8")
        readme = self.root / "README.md"
        readme.write_text(
            "本检出共 **1 个 skill，1 类用途**。\n"
            "| 类型 | 数量 |\n|---|---:|\n| [示例](#cat) | 1 |\n\n"
            '<a id="cat"></a>\n\n## 示例\n\n| Skill | 用途 |\n|---|---|\n| [example](example/SKILL.md) | ok |\n',
            encoding="utf-8",
        )
        self.assertEqual(check(self.root), [])
        readme.write_text(readme.read_text(encoding="utf-8").replace("共 **1 个", "共 **2 个"), encoding="utf-8")
        self.assertTrue(any("headline skill count" in err for err in check(self.root)))

    def test_scene(self):
        parser = self.copy("silk-streaming-inspect/parser.py")
        project = self.work / "T3 workspace" / "client"
        scene = project / "Assets/ResTemp/Scene/PCGLevel/Lithos/Test"
        blocks = scene / "ReleaseData/Silk/BlockV2~"
        blocks.mkdir(parents=True)
        prefab = scene / "test_streaming.prefab"
        prefab.write_text("AvailableCustomLayerNames:\n- TestLayer\nAvailableCustomLayerIds: 01000000\n")
        self.assertIn("TestLayer", self.cli(parser, "--project-root", project.parent, "list-layers", "Test"))
        self.assertIn("TestLayer", self.cli(parser, "list-layers", "Test", cwd=project / "Assets"))
        self.assertIn("TestLayer", self.cli(parser, "list-layers", prefab))
        self.assertIn("--project-root", self.cli(parser, "list-layers", "Missing", code=2))
        self.env["T3_PROJECT_ROOT"] = str(project)
        self.assertIn("TestLayer", self.cli(parser, "query-layer", "Test", "TestLayer"))
        info, data = blocks / "layer_block_00_00.bin", blocks / "block_00_00.bin"
        info.write_bytes((1).to_bytes(4, "little") + bytes(8))  # One chunk with zero layers.
        data.touch()
        self.assertIn("ChunkCount: 1", self.cli(parser, "inspect", info, data, "--full"))

    def test_finder(self):
        finder = self.copy("find-local-skill/scripts/find_local_skill.py")
        self.copy("debug-live/SKILL.md")
        self.assertIn("SKILL.md", self.cli(finder, "--name", "debug-live"))
        self.assertIn("Configure", self.cli(finder, "--config", "absent.json", "--name", "missing", code=2))

    def test_profiler_requires_input(self):
        script = self.copy("analysis-profiler-data/scripts/stutter_analysis.py")
        self.copy("analysis-profiler-data/scripts/unity_profiler_parser.py")
        self.assertIn("data_file", self.cli(script, code=2))
        self.assertIn("Input file not found", self.cli(script, "missing.data", code=2))

    def test_binary2text(self):
        find = runpy.run_path(str(self.copy("unity-artifact-inspect/unity_artifact.py")))["find_bin2text"]
        tool = self.work / "artifacts/Binary2Text/release_Win64_VS2019/binary2text.exe"
        tool.parent.mkdir(parents=True)
        tool.touch()
        with patch.dict(os.environ, {"UNITY_SOURCE_ROOT": str(self.work), "UNITY_BINARY2TEXT": "env"}):
            self.assertEqual(find(self.work, "arg"), "arg")
            self.assertEqual(find(self.work, None), "env")
            del os.environ["UNITY_BINARY2TEXT"]
            self.assertEqual(Path(find(self.work, None)), tool)

    def test_zstd_missing(self):
        decoder = runpy.run_path(str(self.copy("jnfs-unpack/scripts/jnfs_extract.py")))["Decoder"]
        with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(ValueError, "--zstd-dll"):
            decoder(None).load_zstd()


if __name__ == "__main__":
    unittest.main()
