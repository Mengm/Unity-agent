"""Tests for the shared goal-state contract and the Claude Code Stop hook."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE


def run(script, args, cwd, stdin=""):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPTS / script), *args],
                          cwd=cwd, input=stdin, capture_output=True, text=True, timeout=30)


class GoalState(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_next_wait_clear_and_validation(self):
        out = run("goal_state.py", ["--dir", str(self.root), "next", "跑 native 测试"], self.root)
        self.assertEqual(out.returncode, 0, out.stderr)
        state = json.loads((self.root / ".claude/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["next"], "跑 native 测试")
        self.assertIsNone(state["wait_for"])
        self.assertTrue(state["updated"])

        out = run("goal_state.py", ["--dir", str(self.root), "wait", "human_test", "请你打开编辑器看画面"], self.root)
        self.assertEqual(out.returncode, 0, out.stderr)
        state = json.loads((self.root / ".claude/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["wait_for"], "human_test")
        self.assertEqual(state["next"], "")
        self.assertEqual(state["request"], "请你打开编辑器看画面")

        bad = run("goal_state.py", ["--dir", str(self.root), "wait", "human_test", "  "], self.root)
        self.assertNotEqual(bad.returncode, 0)

        out = run("goal_state.py", ["--dir", str(self.root), "clear"], self.root)
        self.assertEqual(out.returncode, 0)
        self.assertFalse((self.root / ".claude/state.json").exists())

    def test_show_without_state(self):
        out = run("goal_state.py", ["--dir", str(self.root), "show"], self.root)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(json.loads(out.stdout), {})

    def hook(self, payload):
        return run("goal_stop_hook.py", [], self.root, json.dumps(payload))

    def test_hook_no_state_allows_stop(self):
        out = self.hook({"session_id": "s1", "cwd": str(self.root), "stop_hook_active": False})
        self.assertEqual(out.returncode, 0)
        self.assertEqual(out.stdout.strip(), "")

    def test_hook_blocks_and_bounds_iterations(self):
        run("goal_state.py", ["--dir", str(self.root), "next", "构建 WinEditor"], self.root)
        out = self.hook({"session_id": "s1", "cwd": str(self.root), "stop_hook_active": False})
        blocked = json.loads(out.stdout)
        self.assertEqual(blocked["decision"], "block")
        self.assertIn("构建 WinEditor", blocked["reason"])
        state = json.loads((self.root / ".claude/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["iterations"], 1)
        self.assertEqual(state["session"], "s1")

        # A different session never blocks on this state.
        other = self.hook({"session_id": "s2", "cwd": str(self.root)})
        self.assertEqual(other.stdout.strip(), "")

        # Other projects are unaffected.
        elsewhere = tempfile.mkdtemp()
        out = run("goal_stop_hook.py", [], elsewhere, json.dumps({"session_id": "s3", "cwd": elsewhere}))
        self.assertEqual(out.stdout.strip(), "")

    def test_hook_allows_stop_for_human_wait(self):
        run("goal_state.py", ["--dir", str(self.root), "wait", "human_test", "请在编辑器里跑一遍"], self.root)
        out = self.hook({"session_id": "s1", "cwd": str(self.root)})
        self.assertEqual(out.returncode, 0)
        payload = json.loads(out.stdout)
        self.assertNotIn("decision", payload)
        self.assertIn("human_test", payload["systemMessage"])
        self.assertIn("请在编辑器里跑一遍", payload["systemMessage"])

    def test_hook_iteration_cap(self):
        run("goal_state.py", ["--dir", str(self.root), "next", "循环"], self.root)
        path = self.root / ".claude/state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        state["max_iterations"] = 1
        path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(json.loads(self.hook({"session_id": "s1", "cwd": str(self.root)}).stdout)["decision"], "block")
        out = self.hook({"session_id": "s1", "cwd": str(self.root)})
        payload = json.loads(out.stdout)
        self.assertNotIn("decision", payload)
        self.assertIn("上限", payload["systemMessage"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
