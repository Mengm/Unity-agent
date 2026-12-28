"""Run with python tests/test_task.py. All state lives in temporary folders."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "task.py"


class TaskTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.root = self.cwd / "记录"
        self.thread = "first"
        self.title = "修复偶发结账失败"
        self.task = self.cli("new", self.title, "--scope", "只改测试")["id"]
        self.source = self.cwd / "结账.py"
        self.log = self.cwd / "run.log"
        self.source.write_bytes(b"v1")
        self.log.write_bytes(b"passed on v1")

    def cli(self, *args, code=0, cwd=None):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root), *args],
            cwd=cwd or self.cwd, env=dict(os.environ, CODEX_THREAD_ID=self.thread),
            encoding="utf-8", capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, (args, result.stderr, result.stdout))
        if code == 2:
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        return json.loads(result.stdout)

    def action(self, name, *args, **options):
        return self.cli(name, self.task, *args, **options)

    def verify(self, code=0):
        return self.action("verify", "C1", "run test", "--author", "Dev",
                           "--file", self.source.name, "--file", self.log.name, code=code)

    def review(self):
        self.action("review", "C1", "reproduced", "--reviewer", "Tester")

    def test_acceptance(self):
        self.action("audit", code=1)
        self.action("check", "C1", "replay failing case", "--independent")
        self.action("check", "C1", "weaker", code=2)
        self.action("review", "C1", "too early", "--reviewer", "Tester", code=2)
        self.verify()
        for name in (" dev ", "self"):
            self.action("review", "C1", "not independent", "--reviewer", name, code=2)
        self.action("review", "C1", "wrong seed", "--reviewer", "Tester", "--reject")
        self.action("audit", code=1)
        self.verify()
        self.source.write_bytes(b"v2")
        self.action("review", "C1", "stale", "--reviewer", "Tester", code=2)
        self.log.write_bytes(b"pass on v2")
        self.verify()
        self.review()
        self.assertTrue(self.action("audit")["audit"]["ready"])
        self.log.unlink()
        result = self.action("audit", code=1)["audit"]["checks"]["C1"]
        self.assertEqual(result["state"], "stale")
        self.assertIn(str(self.log), result["changed"])
        self.verify(code=2)

    def test_replan_and_block(self):
        self.action("check", "C1", "date")
        for note in ["clock drift", "still failing"]:
            self.action("fail", "C1", note, "--symptom", "date-offset")
        self.assertEqual(self.action("show")["audit"]["checks"]["C1"]["state"], "replan")
        self.verify(code=2)
        self.action("pivot", "C1", "compare server timezone instead")
        self.action("block", "B1", "waiting for server time")
        self.verify()
        self.review()
        self.action("audit", code=1)
        self.action("unblock", "B1", "got server time")
        self.action("audit")
        self.action("fail", "C1", "new failure", "--symptom", "date-offset")
        self.assertEqual(self.action("audit", code=1)["audit"]["checks"]["C1"]["state"], "failed")

    def test_wait_contract(self):
        self.action("wait", "human_test", "请在编辑器跑一遍")
        data = self.action("show")["task"]
        self.assertEqual(data["wait_for"], "human_test")
        self.assertEqual(data["next"], "请在编辑器跑一遍")
        self.action("wait", "unknown", "x", code=2)
        self.action("wait", "external", "等报告")
        self.assertEqual(self.action("show")["task"]["wait_for"], "external")
        self.action("unwait", "继续跑测试")
        data = self.action("show")["task"]
        self.assertIsNone(data["wait_for"])
        self.assertEqual(data["next"], "继续跑测试")
        self.action("unwait", "again", code=2)
        self.action("wait", "human_approve", "待批准")
        self.action("progress", "继续做别的")
        self.assertIsNone(self.action("show")["task"]["wait_for"])

    def test_handoff(self):
        self.action("check", "C1", "verified")
        self.action("assign", "W1", "check inputs")
        self.action("decision", "do not edit payments")
        self.action("progress", "waiting for independent review")
        self.verify()
        self.review()
        self.action("audit", code=1)
        self.thread = "next"
        self.action("collect", "W1", "without takeover", code=2)
        self.action("takeover", "race", "--previous", "other", code=2)
        self.action("takeover", "previous stopped", "--previous", "first")
        self.action("collect", "W1", "inputs valid")
        self.action("audit")
        self.thread = "first"
        self.action("progress", "old writer", code=2)
        folder = self.root / self.task
        (folder / "progress.md").unlink()
        data = self.action("show")["task"]
        self.assertEqual(data["owner"], "next")
        for page, term in [("goal", self.title), ("progress", "inputs valid"),
                           ("decisions", "do not edit"), ("verification", "Tester"),
                           ("blockers", self.task)]:
            self.assertIn(term, (folder / (page + ".md")).read_text(encoding="utf-8"))

    def test_search_and_workspace(self):
        self.cli("new", self.title, "--scope", "different")
        self.assertEqual(len(self.cli("list", "结账")), 2)
        self.assertEqual(self.cli("list", self.task)[0]["objective"], self.title)
        self.assertEqual(self.cli("list", cwd=self.root), [])
        self.action("show", cwd=self.root, code=2)
        self.cli("show", "../outside", code=2)

    def test_unowned_and_review_files(self):
        self.thread = ""
        self.task = self.cli("new", "portable", "--scope", "local")["id"]
        self.action("check", "C1", "retest")
        self.thread = "second"
        self.action("progress", "without claim", code=2)
        self.action("takeover", "confirmed idle", "--previous", "unowned")
        self.verify()
        extra = self.cwd / "review.log"
        args = ("review", "C1", "checked", "--reviewer", "Tester", "--file", extra.name)
        self.action(*args, code=2)
        extra.write_bytes(b"independent evidence")
        self.action(*args)
        self.action("audit")
        extra.write_bytes(b"oops")
        self.assertIn(str(extra), self.action("audit", code=1)["audit"]["checks"]["C1"]["changed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
