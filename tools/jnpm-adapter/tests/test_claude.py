import json
import os
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import claude
from test_preview import issue


def receipt(step, **overrides):
    data = {k: step[k] for k in ("batch", "turn", "key", "issue", "action")}
    data["children_complete"] = True
    if step["action"] == "review":
        data.update(verdict="accept", notes="已核对事故版本与现场")
    else:
        data.update(version="42", hypothesis="版本不匹配", conclusion="尚缺现场记录",
                    next_steps="补充事故日志", evidence=["日志:12"], contradictions=[],
                    gaps=["缺少日志尾部"], classification="missing_evidence",
                    root_cause="unconfirmed", follow_up=None, review_required=False)
    return dict(data, **overrides)


class ClaudeLoopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "本地 T3"
        (self.root / "Project-T3").mkdir(parents=True)
        self.owner = 77
        self.rows = [issue(30101, 2), issue(30102, 3), issue(30103, 3), issue(30104, None)]
        self.directory = self.home / ".unity-agent/jnpm-loop"
        self.loop = claude.Loop(self.directory, self.root, self.call)

    def call(self, args, **kwargs):
        self.assertEqual(args[0], "call")
        if args[1] == "getCurrentUser":
            data = {"id": self.owner}
        elif args[1] == "getIssuePriorities":
            data = [{"id": 2, "fullName": "普通"}, {"id": 3, "fullName": "高"}]
        else:
            self.assertEqual("searchIssues", args[1])
            data = {"total": len(self.rows), "entities": self.rows}
        return {"ok": True, "data": data}

    def first(self):
        return self.loop.advance(self.loop.start(1)["batch"])

    def test_scan_accepts_equivalent_state_directory(self):
        # preview returns a resolved path, including expanded Windows 8.3 names.
        alias = self.root / ".." / ".unity-agent" / "jnpm-loop"
        loop = claude.Loop(alias, self.root, self.call)
        scan = loop.scan()
        self.assertEqual(4, scan["pendingCount"])
        self.assertTrue(loop.path.samefile(scan["database"]))
        self.assertEqual(0, self.loop.scan()["added"])

    def test_cli_three_issues_and_rebuild_reports(self):
        (self.root / "AGENTS.md").touch()
        with patch.object(Path, "home", return_value=self.home), \
             patch.object(os, "environ", dict(os.environ, JNPM_LOOP_WORKSPACE=str(self.root))), \
             patch.object(claude, "readonly_call", side_effect=self.call):
            self.assertEqual(4, claude.main(["scan"])["pendingCount"])
            self.assertEqual("empty", claude.main(["status"])["action"])
            start = claude.main(["start", "--limit", "3"])
            self.assertEqual([30102, 30103, 30101], start["issues"])
            self.rows.insert(0, issue(30105, 3))
            def submit(step, **changes):
                event = receipt(step, **changes)
                Path(step["input"]).write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
                return claude.main(["record", "--file", step["input"]])

            for ident in start["issues"]:
                step = claude.main(["next", "--batch", start["batch"]])
                self.assertEqual(ident, step["issue"])
                self.assertEqual([], step["history"])
                if ident == 30103:
                    step = submit(step, follow_up="核对符号")
                    self.assertEqual("investigate", step["action"])
                    step = submit(step, evidence=["日志:12", "符号:42"], classification="needs_reproduction")
                elif ident == 30101:
                    step = submit(step, classification="fix_recommended", root_cause="confirmed",
                                  conclusion="版本不匹配", gaps=[])
                    self.assertEqual("review", step["action"])
                    step = submit(step)
                else:
                    step = submit(step)
                self.assertEqual("next", step["action"])
            self.assertEqual("finished", claude.main(["resume"])["action"])
            report = claude.main(["report"])
            self.assertEqual({"missing_evidence": 1, "needs_reproduction": 1, "fix_recommended": 1},
                             report["counts"])
            directory = Path(report["directory"])
            file = directory / report["items"][0]["report"]
            self.assertIn("缺少日志", file.read_text(encoding="utf-8"))
            file.unlink()
            claude.main(["report"])
            self.assertTrue(file.is_file())
            self.assertEqual(3, len(list(directory.glob("*/report.json"))))
            self.assertEqual([30105, 30104], claude.main(["start"])["issues"])

    def test_offline_subprocess_uses_repo_cli_from_other_directory(self):
        (self.root / "AGENTS.md").touch()
        self.assertFalse((self.root / "Project-T3/.claude").exists())
        repo = self.home / "Unity agent"
        adapter = repo / "tools/jnpm-adapter"
        adapter.mkdir(parents=True)
        for source in Path(claude.__file__).parent.glob("*.py"):
            shutil.copyfile(source, adapter / source.name)
        cli = repo / ".agents/skills/jnpm-cli/scripts/jnpm.py"
        cli.parent.mkdir(parents=True)
        cli.write_text('''import json, os, sys
from pathlib import Path
assert Path.cwd() == Path(os.environ["JNPM_LOOP_WORKSPACE"]) / "Project-T3"
assert sys.argv[1] == "call"
responses = {"getCurrentUser": {"id": 77},
             "getIssuePriorities": [{"id": 3, "fullName": "高"}],
             "searchIssues": {"total": 1, "entities": [%r]}}
print(json.dumps({"ok": True, "data": responses[sys.argv[2]]}))
''' % issue(30222, 3), encoding="utf-8")
        env = dict(os.environ, USERPROFILE=str(self.home), HOME=str(self.home),
                   JNPM_LOOP_WORKSPACE=str(self.root))

        def run(*args):
            return json.loads(subprocess.check_output(
                [sys.executable, "-B", "-X", "utf8", str(adapter / "claude.py"), *args], env=env,
                cwd=self.home, encoding="utf-8", timeout=30))

        batch = run("start", "--limit", "1")["batch"]
        step = run("next", "--batch", batch)
        self.assertEqual(30222, step["issue"])
        self.assertTrue(Path(step["input"]).is_relative_to(self.directory))
        Path(step["input"]).write_text(json.dumps(receipt(step), ensure_ascii=False), encoding="utf-8")
        self.assertEqual("next", run("record", "--file", step["input"])["action"])
        self.assertEqual("finished", run("next", "--batch", batch)["action"])
        self.assertEqual({"missing_evidence": 1}, run("report")["counts"])

    def test_revision_and_review_are_bound_to_current_turn(self):
        first = self.first()
        second = self.loop.record(receipt(first, follow_up="核对符号"))
        self.assertEqual("investigate", second["action"])
        review = self.loop.record(receipt(second, root_cause="confirmed", classification="fix_recommended",
                                          gaps=[], evidence=["日志:12", "源码:18"]))
        self.assertEqual("review", review["action"])
        revision = self.loop.record(receipt(review, verdict="revise"))
        self.assertEqual("investigate", revision["action"])
        with self.assertRaises(ValueError):
            self.loop.record(receipt(review))
        last = self.loop.record(receipt(revision))
        self.assertEqual("review", last["action"])
        finished = self.loop.record(receipt(last, verdict="revise"))
        self.assertEqual("review_limit", finished["outcome"])
        self.assertEqual({"unresolved": 1}, self.loop.status(write=True)["counts"])

    def test_accepted_confirmed_result(self):
        review = self.loop.record(receipt(self.first(), root_cause="confirmed", classification="existing_fix"))
        self.assertEqual("reviewed", self.loop.record(receipt(review))["outcome"])
        self.assertEqual("confirmed", self.loop.status(write=True)["items"][0]["root_cause"])

    def test_no_progress_and_time_budget(self):
        turn = self.first()
        for i in range(3):
            turn = self.loop.record(receipt(turn, follow_up="继续核实"))
        self.assertEqual("no_progress", turn["outcome"])
        self.loop.advance(turn["batch"])
        step = self.first()
        with patch("claude.time.time", return_value=9999999999):
            done = self.loop.record(receipt(step, review_required=True))
        self.assertEqual("time_limit", done["outcome"])

    def test_four_round_limit(self):
        step = self.first()
        for i in range(4):
            step = self.loop.record(receipt(step, follow_up="继续核实", evidence=[f"文件:{i}"]))
        self.assertEqual("round_limit", step["outcome"])

    def test_invalid_report_never_advances(self):
        step = self.first()
        for bad in (dict(issue=42), dict(key="other"), dict(batch="unknown"), dict(turn="old"),
                    dict(children_complete=1), dict(action="review"), dict(evidence=""), dict(gaps=[]),
                    dict(review_required=True, verdict="accept"), dict(unexpected="raw comments"),
                    dict(classification="fix_recommended"), dict(review_required=None), dict(conclusion=" "),
                    dict(root_cause="confirmed", classification="fix_recommended", contradictions=["冲突"])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.loop.record(receipt(step, **bad))
        self.assertEqual(0, self.loop.status()["items"][0]["events"])
        self.loop.record(receipt(step))

    def test_interruption_requires_reconciliation_and_rotates_turn(self):
        step = self.loop.record(receipt(self.first(), follow_up="核对版本"))
        batch = step["batch"]
        restarted = claude.Loop(self.directory, self.root, self.call)
        for resume in (True, False):
            self.assertEqual("reconcile", restarted.advance(batch, resume=resume)["action"])
        with self.assertRaises(ValueError):
            restarted.start(1)
        with self.assertRaises(ValueError):
            restarted.advance(batch, resume=True, stopped="other")
        recovered = restarted.advance(batch, resume=True, stopped=step["turn"])
        self.assertEqual(step["history"], recovered["history"])
        with self.assertRaises(ValueError):
            self.loop.record(receipt(step))
        restarted.record(receipt(recovered))

    def test_failed_export_preserves_summary_and_recovers_without_redispatch(self):
        step = self.first()
        directory = Path(step["input"]).parent.parent
        summary = directory / "summary.md"
        before = summary.read_bytes()
        original = Path.replace

        def locked(source, target):
            if target == summary:
                raise PermissionError("locked")
            return original(source, target)

        with patch.object(Path, "replace", locked), patch("reports.time.sleep") as wait:
            with self.assertRaisesRegex(PermissionError, "locked"):
                self.loop.record(receipt(step))
            self.assertEqual(4, wait.call_count)
        self.assertEqual(before, summary.read_bytes())
        self.assertFalse(list(directory.glob("tmp*")))
        self.assertEqual("done", self.loop.status()["items"][0]["state"])
        self.assertEqual("finished", self.loop.advance(step["batch"], resume=True)["action"])
        self.assertIn("missing_evidence", summary.read_text(encoding="utf-8"))

    def test_parallel_claim_only_once(self):
        batch = self.loop.start()["batch"]
        with ThreadPoolExecutor(2) as pool:
            steps = list(pool.map(self.loop.advance, [batch, batch]))
        self.assertCountEqual(["investigate", "reconcile"], [s["action"] for s in steps])

    def test_withdrawal_and_return_never_substitute(self):
        batch = self.loop.start(2)["batch"]
        self.rows[1]["revertTimes"] = 1
        step = self.loop.advance(batch)
        self.assertEqual(30103, step["issue"])
        self.rows.pop(2)
        self.loop.scan()
        self.assertEqual("withdrawn", self.loop.record(receipt(step))["outcome"])
        self.assertEqual("finished", self.loop.advance(batch)["action"])
        self.assertEqual([30102], self.loop.start(1)["issues"])

    def test_targeted_retry_preserves_prior_report(self):
        with self.assertRaises(ValueError):
            self.loop.start(issue=99999)
        batch = self.loop.start(issue=30104)["batch"]
        step = self.loop.advance(batch)
        self.loop.record(receipt(step))
        self.loop.advance(batch)
        with self.assertRaises(ValueError):
            self.loop.start(issue=30104)
        retry = self.loop.start(issue=30104, retry=True)
        again = self.loop.advance(retry["batch"])
        self.assertEqual(2, again["generation"])
        self.assertNotEqual(step["key"], again["key"])
        self.assertEqual("done", self.loop.status(batch)["items"][0]["state"])

    def test_workspace_and_account_mismatch(self):
        step = self.first()
        other = self.root / "other"
        (other / "Project-T3").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "workspace changed"):
            claude.Loop(self.directory, other, self.call).status()
        self.owner = 88
        self.rows = []
        with self.assertRaisesRegex(ValueError, "account changed"):
            self.loop.advance(step["batch"])
        with self.assertRaises(ValueError):
            self.loop.start(0)
