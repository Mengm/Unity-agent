import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import claude_worker as worker
import legacy_dispatcher as dispatcher
from claude import Loop
from test_preview import issue
from test_claude import receipt


def body(job, **changes):
    event = receipt(job, **changes)
    for key in ("issue", "key", "batch", "turn", "children_complete"):
        del event[key]
    return {k: job[k] for k in ("issue", "key", "generation")} | {"events": [event]}


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for d in ("jnunity", "jnunity-packages", "Project-T3"):
            (self.root / d).mkdir()
        self.rows = [issue(80001, 3), issue(80002, 3)]
        self.loop = Loop(self.root, self.root, self.call)
        read = patch.object(worker, "issue_call", side_effect=self.details)
        self.read = read.start()
        self.addCleanup(read.stop)

    def call(self, argv):
        return {"data": {"getCurrentUser": {"id": 77}, "getIssuePriorities": [{"id": 3, "fullName": "高"}],
                         "searchIssues": {"entities": self.rows, "total": len(self.rows)}}[argv[1]], "ok": True}

    def details(self, root, method, ident):
        if method == "getIssueComments":
            return [{"content": "<p>no dump</p>"}]
        row = next(r for r in self.rows if r["id"] == ident)
        return dict(row, description='<p>闪退</p><a href="https://private">link</a>')

    def test_only_one_per_process_and_distinct_sessions(self):
        def run(exe, root, job, session, material, timeout):
            self.assertNotIn("private", str(material))
            self.assertEqual(job["issue"], self.loop.status()["items"][0]["issue"])
            return body(job), ["unity_crash_engineer"]
        with patch.object(worker, "run", side_effect=run) as mock:
            first = dispatcher.once(self.loop, "fake")
            self.assertTrue(first["finished"])
            self.assertEqual([80001], [x["issue"] for x in first["items"]])
            self.assertEqual(1, mock.call_count)
            second = dispatcher.once(self.loop, "fake")
            self.assertNotEqual(first["items"][0]["session"], second["items"][0]["session"])
            self.assertEqual({"action": "empty"}, dispatcher.once(self.loop, "fake"))
            self.assertEqual(2, mock.call_count)

    def test_no_self_review_or_automatic_retry(self):
        def run(exe, root, job, *args):
            return body(job, root_cause="confirmed", classification="fix_recommended"), ["unity_architect"]
        with patch.object(worker, "run", side_effect=run) as mock:
            with self.assertRaisesRegex(RuntimeError, "expected review"):
                dispatcher.once(self.loop, "fake")
            self.assertEqual("unknown", self.loop.status()["items"][0]["state"])
            with self.assertRaisesRegex(ValueError, "unfinished"):
                dispatcher.once(self.loop, "fake")
            mock.assert_called_once()

    def test_only_reclaim_original_issue_and_session(self):
        with patch.object(worker, "run", side_effect=ValueError("interrupted")):
            with self.assertRaises(RuntimeError):
                dispatcher.once(self.loop, "fake")
        saved = self.loop.status()["items"][0]
        with patch.object(worker, "run") as mock:
            for issue_id, stopped in ((80002, saved["session"]), (80001, "different")):
                with self.assertRaises(ValueError):
                    dispatcher.once(self.loop, "fake", issue=issue_id, stopped=stopped)
            mock.assert_not_called()
            mock.side_effect = lambda exe, root, job, *args: (body(job), ["unity_architect"])
            fresh = dispatcher.once(self.loop, "fake", issue=80001, stopped=saved["session"])
            self.assertNotEqual(saved["session"], fresh["items"][0]["session"])
            self.assertTrue(fresh["finished"])
            self.assertEqual(1, mock.call_count)

    def test_stopped_issue_with_new_generation_is_not_relaunched(self):
        job = self.loop.start(1, session="old")
        with self.assertRaisesRegex(ValueError, "external worker"):
            self.loop.advance(job["batch"], resume=True, stopped=job["turn"])
        self.rows[0]["revertTimes"] = 1
        with patch.object(worker, "run") as run:
            outcome = dispatcher.once(self.loop, "fake", issue=80001, stopped="old")
            self.assertEqual("withdrawn", outcome["action"])
            run.assert_not_called()
        self.assertTrue(self.loop.status()["finished"])
        self.assertEqual(2, self.loop.scan()["pending"][-1]["generation"])

    def test_generated_roster_includes_only_read_only_specialists_and_reviewer(self):
        roles = worker.agents()
        self.assertEqual(set(roles), worker.SPECIALISTS | {"unity_reviewer"})
        for role in roles.values():
            self.assertEqual(role["tools"], ["Read", "Grep", "Glob"])

    def test_check_scope_before_worker(self):
        self.read.side_effect = None
        self.read.return_value = dict(self.rows[0], assignee={"id": 42})
        with patch.object(worker, "run") as mock, self.assertRaisesRegex(RuntimeError, "scope changed"):
            dispatcher.once(self.loop, "fake")
        mock.assert_not_called()

    def test_withdrawn_during_run(self):
        def run(exe, root, job, *args):
            self.rows.pop(0)
            return body(job), ["unity_architect"]
        with patch.object(worker, "run", side_effect=run):
            summary = dispatcher.once(self.loop, "fake")
        self.assertEqual("withdrawn", summary["items"][0]["state"])
        self.assertEqual({}, summary["counts"])

    def test_worker_invocation_is_noninteractive_and_keeps_issue_out_of_argv(self):
        job = {"issue": 80001, "key": "task-key", "generation": 1}
        data = {"title": "不可信工单内容"}
        with patch.object(worker.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stdout = b""
            run.return_value.stderr = b"not logged in"
            with self.assertRaisesRegex(ValueError, "not logged in"):
                worker.run("cli", self.root, job, "session", data, 60)
        argv = run.call_args.args[0]
        self.assertIn("--restricted", argv)
        self.assertIn("--strict-mcp-config", argv)
        self.assertEqual("none", argv[argv.index("--permission-prompts") + 1])
        self.assertEqual("Read,Glob,Grep,Agent", argv[argv.index("--tools") + 1])
        self.assertEqual(worker.agents(), json.loads(argv[argv.index("--agents") + 1]))
        self.assertNotIn(data["title"], " ".join(argv))
        self.assertIn(data["title"], run.call_args.kwargs["input"].decode("utf-8"))
        self.assertFalse(run.call_args.kwargs.get("shell"))

    def test_check_needs_review_trace_not_just_claimed_review(self):
        job = self.loop.start(1, session="s")
        reply = body(job, review_required=True)
        reply["events"].append(dict(action="review", verdict="accept", notes="材料不足，未断言根因"))
        for roles in (["unity_architect"], ["unity_architect", "unity_crash_engineer"]):
            with self.assertRaises(ValueError):
                worker.check(job, reply, roles)
        _, reason = worker.check(job, reply, ["unity_architect", "unity_reviewer"])
        self.assertEqual("reviewed", reason)

    def test_stream_requires_actual_agent_and_bound_session(self):
        tool = dict(type="tool_use", name="Agent", id="a", input={"subagent_type": "unity_architect"})
        start = dict(type="assistant", message={"content": [tool]})
        end = dict(type="user", message={"content": [dict(type="tool_result", tool_use_id="a")]})
        final = dict(type="result", subtype="success", session_id="s", is_error=False, result='{"issue": 1}')
        stream = lambda *rows: "\n".join(json.dumps(r) for r in rows)
        self.assertEqual(({"issue": 1}, ["unity_architect"]), worker.parse_stream(stream(start, end, final), "s"))
        for failed in (stream(start, final), stream(start, end, dict(final, session_id="old")),
                       stream(start, end, dict(final, permission_denials=[{}]))):
            with self.assertRaises(ValueError):
                worker.parse_stream(failed, "s")
