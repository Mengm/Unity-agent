import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter import Queue
from preview import issue_call, preview, readonly_call


def issue(i, priority):
    return dict(id=i, project={"id": 5029}, type={"id": 19}, state={"id": 14},
                assignee={"id": 77}, priority={"id": priority} if priority else None,
                title=f"模拟 {i}", description="excluded", revertTimes=0)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / "dry run"
        self.path = self.state / "jnpm-5029-77.sqlite"
        self.fixture()

    def fixture(self):
        self.owner = 77
        self.rows = [issue(4, 2), issue(3, 3), issue(2, None), issue(1, 3)]
        self.catalog = [{"id": 2, "fullName": "普通"}, {"id": 3, "fullName": "高"}]
        self.calls = []

    def call(self, args):
        self.calls.append(args[1])
        if args[1] == "getCurrentUser":
            return {"ok": True, "data": {"id": self.owner}}
        if args[1] == "getIssuePriorities":
            return {"ok": True, "data": self.catalog}
        self.assertEqual(["call", "searchIssues", "--args-json"], args[:3])
        params = json.loads(args[3])
        offset = params["offset"]
        self.assertEqual(dict(assignees=str(self.owner), type_ids="19", state_ids="14",
                              limit=50, offset=offset), params)
        return {"ok": True, "data": dict(total=len(self.rows), entities=self.rows[offset:offset+2])}

    @patch.object(Queue, "step", side_effect=AssertionError("no dispatch allowed"))
    def test_order_replay_and_output_isolation(self, step):
        result = preview(self.call, self.state)
        self.assertEqual([self.path], list(self.state.iterdir()))
        self.assertEqual([3, 1, 4, 2], [j["issue"] for j in result])
        self.assertEqual(["高", "高", "普通", "未设置"], [j["priority"] for j in result])
        self.assertEqual(["getCurrentUser", "getIssuePriorities", "searchIssues", "searchIssues"],
                         self.calls)
        self.assertEqual({"issue", "priority", "title", "revertTimes"}, set(result[0]))
        self.assertEqual(result, preview(self.call, self.state))
        self.assertNotIn("模拟".encode(), self.path.read_bytes())
        self.assertNotIn(b"excluded", self.path.read_bytes())
        step.assert_not_called()

    def test_all_priority_levels_follow_names_not_ids(self):
        self.catalog = [{"id": i, "fullName": name} for i, name in
                        [(4, "普通"), (1, "高"), (5, "紧急"), (2, "低"), (3, "立刻")]]
        self.rows = [issue(i, i) for i in range(1, 6)]
        self.assertEqual([3, 5, 1, 4, 2], [j["issue"] for j in preview(self.call, self.state)])

    def test_empty_or_unexpected_rows(self):
        for field in ("project", "type", "state", "assignee"):
            self.rows = [dict(issue(1, 3), **{field: {"id": 88}})]
            with self.assertRaises(ValueError):
                preview(self.call, self.state)
        self.rows = []
        self.assertEqual([], preview(self.call, self.state))

    def test_ambiguous_priority_and_overlapping_pages_stop(self):
        self.rows[2] = self.rows[0]
        with self.assertRaisesRegex(ValueError, "overlapping"):
            preview(self.call, self.state)
        self.catalog.append({"id": 42, "fullName": "高"})
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            preview(self.call, self.state)

    @patch("preview.subprocess.run")
    def test_account_probe_does_not_consume_operator_input(self, run):
        (self.state / 'Project-T3').mkdir(parents=True)
        run.return_value = subprocess.CompletedProcess([], 0, stdout='{"ok":true,"data":{"id":77}}')
        result = readonly_call(['call', 'getCurrentUser'], workspace=self.state)
        self.assertEqual(77, result['data']['id'])
        self.assertEqual(subprocess.DEVNULL, run.call_args.kwargs['stdin'])
        issue_call(self.state, "getIssue", 12345)
        issue_call(self.state, "getIssueComments", 12345, page=2)
        for invocation in run.call_args_list:
            self.assertEqual(ROOT.parents[1] / ".agents/skills/jnpm-cli/scripts/jnpm.py",
                             Path(invocation.args[0][4]))
        self.assertEqual(2, json.loads(run.call_args.args[0][-1])["page"])

    @patch("preview.subprocess.run")
    def test_auth_error_does_not_fall_back_to_project_cli(self, run):
        old = self.state / "Project-T3/.claude/skills/jnpm-cli/scripts/jnpm_cli.py"
        old.parent.mkdir(parents=True)
        old.touch()
        run.return_value = subprocess.CompletedProcess([], 3, stdout="private error")
        with self.assertRaisesRegex(ValueError, "AUTH_OR_CONFIG_ERROR") as failure:
            readonly_call(["call", "getCurrentUser"], workspace=self.state)
        self.assertNotIn("private error", str(failure.exception))
        run.assert_called_once()
        self.assertNotEqual(old, Path(run.call_args.args[0][4]))

    @patch("preview.subprocess.run")
    def test_read_allowlist(self, run):
        for cmd in [["call", "updateIssue"], ["call", "searchIssues", "--confirm-write"],
                    ["call", "getCurrentUser", "--confirm-write"], ["orchestration", "send"]]:
            with self.assertRaises(ValueError):
                readonly_call(cmd)
        run.assert_not_called()

    def test_cli_rejects_snapshot_and_wrong_mode(self):
        from main import main
        for argv in (["--summary", "run"], ["dry-run", "snapshot.json"]):
            with patch.object(sys, "argv", ["main.py", *argv]), patch("sys.stderr"), \
                    patch("preview.readonly_call") as call, self.assertRaises(SystemExit):
                main()
            call.assert_not_called()

    def scan(self):
        return preview(self.call, self.state, summary=True)

    def test_restart_priority_change_and_new_lifecycle(self):
        first = self.scan()
        self.assertEqual((1, 4, 0), (first["revision"], first["added"], first["reused"]))
        keys = {j["issue"]: j["key"] for j in first["pending"]}
        self.rows.reverse()
        self.rows[1]["priority"] = {"id": 3}
        self.rows[1]["title"] = "new title"
        repeat = self.scan()
        self.assertEqual((2, 0, 4), (repeat["revision"], repeat["added"], repeat["reused"]))
        self.assertEqual(keys, {j["issue"]: j["key"] for j in repeat["pending"]})
        self.assertEqual([3, 2, 1, 4], [j["issue"] for j in repeat["pending"]])
        self.rows = [issue(3, 3), issue(4, 2)]
        self.scan()
        self.rows += [issue(1, 3)]
        self.rows[0]["revertTimes"] = 1
        changed = self.scan()
        self.assertEqual(2, changed["added"])
        self.assertEqual([2, 2, 1], [j["generation"] for j in changed["pending"]])
        self.assertEqual(keys[4], changed["pending"][-1]["key"])
        self.assertEqual(0, self.scan()["added"])

    def test_account_isolation_and_no_delivery_even_if_channel_matches(self):
        first = self.scan()
        self.owner = 78
        self.rows = [dict(issue(4, 2), assignee={"id": 78})]
        other = self.scan()
        self.assertNotEqual(first["database"], other["database"])
        self.assertEqual(1, other["added"])
        q = Queue(self.path)
        for channel in ("mock", "orca", "jnpm-dry-run:5029:77"):
            bot = Mock(channel=channel)
            with self.assertRaises(ValueError):
                q.step(bot)
            bot.send.assert_not_called()
        self.assertEqual(4, len(q.pending()))

    def test_failed_page_keeps_last_complete_checkpoint(self):
        first = self.scan()
        self.rows = [issue(8, 3), issue(9, 2), issue(10, 3)]
        def interrupted(args):
            if args[1] == "searchIssues" and json.loads(args[3])["offset"]:
                raise TimeoutError
            return self.call(args)
        with self.assertRaises(TimeoutError):
            preview(interrupted, self.state)
        self.assertEqual([j["key"] for j in first["pending"]],
                         [j["key"] for j in Queue(self.path).pending()])
        self.assertEqual(2, self.scan()["revision"])

    def child(self, fault):
        code = """
import os, sys, json
from test_preview import PreviewTests
from adapter import Queue
case = PreviewTests()
case.fixture()
case.state = sys.argv[1]
if sys.argv[2] == 'before':
    def crash(db):
        os._exit(33)
    Queue._pending = staticmethod(crash)
result = case.scan()
if sys.argv[2] == 'after':
    os._exit(34)
print(json.dumps(result))
"""
        return subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code,
                               str(self.state), fault], cwd=ROOT / "tests",
                              capture_output=True, encoding="utf8", timeout=30)

    def test_hard_exit_before_and_after_commit(self):
        self.rows = [issue(4, 2)]
        first = self.scan()
        before = self.child("before")
        self.assertEqual(33, before.returncode, before.stderr)
        self.assertEqual([first["pending"][0]["key"]], [j["key"] for j in Queue(self.path).jobs()])
        after = self.child("after")
        self.assertEqual(34, after.returncode, after.stderr)
        committed = Queue(self.path).jobs()
        self.assertEqual(4, len(committed))
        recovered = json.loads(self.child("restart").stdout)
        self.assertEqual((3, 0, 4), (recovered["revision"], recovered["added"], recovered["reused"]))
        self.assertEqual(committed, Queue(self.path).jobs())

    def test_slow_identical_preview_reuses_latest_without_overwrite(self):
        def slow(args):
            if args[1] == "searchIssues" and not json.loads(args[3])["offset"]:
                self.scan()
                self.scan()
            return self.call(args)

        result = preview(slow, self.state, summary=True)
        self.assertEqual((2, 0, 4), (result["revision"], result["added"], len(result["pending"])))
        keys = result["pending"]
        def conflict(args):
            if args[1] == "searchIssues":
                self.scan()
                self.scan()
                self.rows = [issue(123, 2)]
            return self.call(args)
        with self.assertRaises(ValueError):
            preview(conflict, self.state)
        self.fixture()
        self.assertEqual(keys, self.scan()["pending"])

    def test_processes_share_persistent_dry_run(self):
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(self.child, ["normal"] * 4))
        for p in results:
            self.assertEqual(0, p.returncode, p.stderr)
        runs = [json.loads(p.stdout) for p in results]
        self.assertEqual(4, sum(r["added"] for r in runs))
        self.assertTrue(all(r["pending"] == runs[0]["pending"] for r in runs))
        self.assertEqual(4, len(Queue(self.path).jobs()))


if __name__ == "__main__":
    unittest.main()
