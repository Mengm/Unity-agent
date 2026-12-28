"""T3 automatic experience, exercised through both real CLI entry points."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import helpers
import learning


class Experience(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.work = Path(home.name).resolve()
        skills = self.work / ".agents/skills"
        vh_dir = helpers.copy_skill_tree(skills, "verification-harness",
                                         include=("SKILL.md", "scripts", "features"))
        ag_dir = helpers.copy_skill_tree(skills, "auto-goal", include=("scripts",))
        self.vh = vh_dir / "scripts/harness.py"
        self.ag = ag_dir / "scripts/task.py"
        self.store = vh_dir / "experience"
        self.project = self.work / "Project-T3"
        self.project.mkdir()
        self.file = self.project / "StreamingLOD.cs"
        self.file.write_text("fixture", encoding="utf-8")
        self.spec = self.work / "spec.json"
        self.spec.write_text(json.dumps(dict(mode="verify", files=["project/StreamingLOD.cs"],
                                             candidate="test", environment="test")), encoding="utf-8")
        self.proof = self.work / "proof.txt"
        self.proof.write_text("before after", encoding="utf-8")
        self.note = ["--lesson", "VH.lod", "streaming-lod", "Edit Mode", "重复切换", "复用后未重复入队"]

    def call(self, script, *args, code=0, thread="owner"):
        return helpers.run_cli(self, script, "--root", self.work / "runs", *args,
                               cwd=self.work, env={"CODEX_THREAD_ID": thread}, code=code, timeout=20)

    def complete(self, script):
        args = ["start", self.spec] if script == self.vh else ["new", "test", "--scope", "local", "--verification", self.spec]
        result = self.call(script, *args)
        ident = result["id"]
        self.assertEqual(self.call(script, "audit", ident, *self.note, code=1)["learning"]["status"], "skipped")
        for key in result["audit"]["checks"]:
            self.call(script, "verify", ident, key, "fixture", "--author", "owner", "--file", self.proof)
            self.call(script, "review", ident, key, "fixture", "--reviewer", "self")
        self.assertFalse(self.store.exists())
        return ident

    def test_harness_dedup_and_next_plan(self):
        ident = self.complete(self.vh)
        before = self.call(self.vh, "plan", self.spec)
        self.assertFalse(before["experience"])
        self.assertEqual(self.call(self.vh, "audit", ident, "--no-learn")["learning"]["status"], "skipped")
        self.assertEqual(self.call(self.vh, "audit", ident, *self.note)["learning"]["added"], 1)
        second = self.call(self.vh, "audit", ident, *self.note)
        self.assertTrue(second["audit"]["ready"])
        self.assertEqual(second["learning"]["duplicates"], 1)
        after = self.call(self.vh, "plan", self.spec)
        self.assertEqual(before["plan_id"], after["plan_id"])
        sample = Path(after["experience"][0]["examples"][0])
        self.assertEqual(json.loads(sample.read_bytes())["example"]["observed"], self.note[-1])
        self.assertNotIn(str(self.work), sample.read_text(encoding="utf-8"))
        self.proof.write_text("replaced", encoding="utf-8")
        self.assertEqual(self.call(self.vh, "audit", ident, *self.note, code=1)["learning"]["status"], "skipped")

    def test_owner_and_rejected_notes(self):
        ident = self.complete(self.ag)
        self.assertEqual(self.call(self.ag, "audit", ident, *self.note, thread="child")["learning"]["status"], "not_owner")
        for pos, value in [(1, "missing"), (2, "../outside"), (5, "Authorization=private")]:
            note = self.note.copy()
            note[pos] = value
            result = self.call(self.ag, "--brief", "audit", ident, *note)
            self.assertTrue(result["ready"])
            self.assertEqual(result["learning"]["status"], "error")
        self.assertFalse(self.store.exists())
        result = self.call(self.ag, "--brief", "audit", ident, *self.note)
        self.assertEqual(result["learning"]["added"], 1)
        self.assertEqual(self.call(self.ag, "show", ident)["experience"][0]["topic"], "streaming-lod")

    def test_automatic_examples_only_use_approved_fields(self):
        spec = dict(native=dict(expected=["Suite.B", "Suite.A"], repeat=2, editor="local"),
                    nunit=dict(editmode=dict(expected=["Test.Only"])),
                    t3=dict(qa_scope=dict(scene=63, total=124, block="蓝色空间号")),
                    p0=dict(route=dict(scene=63, total=124, quality=1, environment="private")))
        plan = dict(adapters=dict(native="native", editmode="nunit", qa_scope="t3", render="route", logs="logs"))
        rows = list(learning.automatic(plan, spec))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0][2]["cases"], ["Suite.A", "Suite.B"])
        self.assertNotIn("private", str(rows))
        self.assertNotIn("editor", str(rows))

    def test_replay_tester_and_non_t3_workspace(self):
        args = SimpleNamespace(no_learn=False, lesson=None)
        with patch.object(learning, "enabled", return_value=True):
            for task in ({"harness": {"mode": "replay"}}, {"tester": {"job": "T"}}):
                self.assertEqual(learning.finish(task, {"ready": True}, args)["status"], "skipped")
        with tempfile.TemporaryDirectory() as other:
            prev = Path.cwd()
            try:
                os.chdir(other)
                self.assertFalse(learning.enabled())
            finally:
                os.chdir(prev)


if __name__ == "__main__":
    unittest.main()
