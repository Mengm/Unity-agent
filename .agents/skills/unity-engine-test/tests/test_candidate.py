import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from run_native_tests import run
from summarize_results import summarize
from verify_candidate import snapshot, verify


class Candidate(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / "repo"
        self.root.mkdir()
        self.source = self.root / "source.cpp"
        self.source.write_text("base")
        self.git("init", "-q")
        self.git("add", "source.cpp")
        self.git("-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "base")
        self.source.write_text("candidate")
        self.new = self.root / "added.cpp"
        self.new.write_text("new test")
        self.editor = base / "runtime" / "Unity.exe"
        self.editor.parent.mkdir()
        self.editor.write_text("build")
        self.manifest = base / "manifest.json"
        self.data = snapshot(self.root, "C1", ["source.cpp", "added.cpp"], [self.editor])
        self.manifest.write_text(json.dumps(self.data))
        self.args = argparse.Namespace(root=self.root, manifest=self.manifest, editor=self.editor,
                                       out=base / "out", case="reader", suite="Reader",
                                       repeat=1, expect=["Reader.Test"], timeout=30)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True)

    def test_changes_to_tracked_untracked_and_artifact_invalidate(self):
        self.assertEqual(verify(self.root, self.manifest)[1], self.data)
        for path in (self.source, self.new, self.editor):
            original = path.read_bytes()
            path.write_text("changed")
            with self.assertRaises(ValueError):
                verify(self.root, self.manifest)
            path.write_bytes(original)

    def test_outside_source_rejected(self):
        with self.assertRaises(ValueError):
            snapshot(self.root, "C1", ["../manifest.json"], [self.editor])

    def test_wrong_editor_and_unsafe_output_rejected(self):
        with self.assertRaises(ValueError):
            run(argparse.Namespace(**{**vars(self.args), "editor": self.new}))
        self.args.out = self.root / "out"
        with self.assertRaises(ValueError):
            run(self.args)

    def test_isolated_run_and_log_recheck(self):
        def launch(command, **kwargs):
            self.assertEqual(command[0], str(self.editor))
            self.assertEqual(kwargs["cwd"], self.args.out / "project")
            self.assertEqual(kwargs["env"]["TEMP"], str(self.args.out / "TEMP"))
            stream = kwargs["stdout"]
            for phase, state in (("Begin", 0), ("End", 4)):
                record = dict(type="TestStatus", phase=phase, name="Reader.Test",
                              state=state, version=2, processId=42)
                stream.write(b"##utp:" + json.dumps(record).encode() + b"\n")
            stream.write(b"All Tests Finished\n")
            stream.flush()
            process = unittest.mock.MagicMock(pid=42)
            process.__enter__.return_value = process
            process.wait.return_value = 0
            return process

        real = subprocess.Popen
        with patch("subprocess.Popen", side_effect=lambda cmd, **kw:
                   real(cmd, **kw) if cmd[0] == "git" else launch(cmd, **kw)):
            report = run(self.args)
        sha = verify(self.root, self.manifest)[0]
        plan = dict(required=["reader"], candidate_sha256=sha)
        self.assertTrue(summarize(plan, [report], sha)["required_pass"])
        Path(report["evidence"]).write_text("replaced")
        with self.assertRaises(ValueError):
            summarize(plan, [report], sha)
        with self.assertRaises(FileExistsError):
            run(self.args)
