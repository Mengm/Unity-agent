import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter import Queue, Receipt, transaction
from connectors import OrcaBot, search_issues
from mock_bot import MockBot

SAMPLE = json.loads((ROOT / "sample.json").read_text(encoding="utf-8"))


def snapshot(revision=1, ids=(1, 2, 3)):
    rows = [dict(SAMPLE["entities"][i-1]) for i in ids]
    return dict(SAMPLE, revision=revision, entities=rows, total=len(rows))


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "模拟 adapter"
        self.root.mkdir()
        self.queue = Queue(self.root / "queue.sqlite")
        self.bot = MockBot(self.root / "mock.sqlite")

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "main.py"),
                               "--state", str(self.root), *args], cwd=self.root,
                              capture_output=True, text=True, encoding="utf-8", timeout=30)

    def chats(self):
        with transaction(self.bot.path) as db:
            return [dict(r) for r in db.execute("SELECT * FROM chats ORDER BY rowid")]

    def test_priority_and_barrier(self):
        self.queue.scan(snapshot())
        for phase in ["running", "running", "running", "reporting", "done"]:
            self.assertEqual(phase, self.queue.step(self.bot))
            self.assertEqual([99000002], [r["issue"] for r in self.chats()])
        self.assertEqual("running", self.queue.step(self.bot))
        self.assertEqual(99000001, self.chats()[1]["issue"])
        self.assertIn("只读", self.chats()[0]["prompt"])
        self.assertNotIn("99000001", self.chats()[0]["prompt"])

    def test_duplicate_scans_and_reentry(self):
        self.assertEqual(3, self.queue.scan(snapshot(1, (1, 2, 3, 2))))
        self.assertEqual(0, self.queue.scan(snapshot(1)))
        self.assertEqual(0, self.queue.scan(snapshot(2)))
        self.assertEqual(0, self.cli("run").returncode)
        self.assertEqual(0, self.queue.scan(snapshot(3)))
        self.queue.scan(snapshot(4, (2, 3)))
        batch = snapshot(5)
        batch["entities"][1]["revertTimes"] = 1
        self.assertEqual(2, self.queue.scan(batch))
        self.assertEqual([2, 2], [j["generation"] for j in self.queue.jobs()[-2:]])
        self.assertEqual(0, self.queue.scan(batch))

    def test_incomplete_stale_or_conflicting_scans_are_atomic(self):
        self.queue.scan(snapshot(4))
        before = self.queue.jobs()
        bad = snapshot(5, (1, 1))
        bad["entities"][1]["priority"] = 3
        for data in [snapshot(3, ()), snapshot(4, (1,)), dict(snapshot(5), total=5),
                     dict(snapshot(5, ()), assignee=9), bad]:
            with self.assertRaises(ValueError):
                self.queue.scan(data)
            self.assertEqual(before, self.queue.jobs())
        for field in ("assignee", "project", "type", "state"):
            data = snapshot(5)
            data["entities"][1][field] = {"id": 42}
            with self.assertRaises(ValueError):
                self.queue.scan(data)
        self.assertEqual(before, self.queue.jobs())

    def test_withdrawn_active_still_blocks(self):
        self.queue.scan(snapshot())
        self.queue.step(self.bot)
        self.queue.scan(snapshot(2, (3,)))
        self.assertEqual(["withdrawn", "running", "pending"], [j["state"] for j in self.queue.jobs()])
        self.queue.scan(snapshot(3))
        self.assertEqual("running", self.queue.step(self.bot))
        self.assertEqual(1, len(self.chats()))

    def test_unknown_delivery_does_not_release_or_resend(self):
        self.queue.scan(snapshot())
        bot = Mock(channel="mock")
        bot.send.side_effect = TimeoutError
        bot.recover.return_value = None
        for _ in range(3):
            self.assertEqual("blocked", Queue(self.queue.path).step(bot))
        bot.send.assert_called_once()
        self.assertEqual("unknown", self.queue.jobs()[1]["state"])
        bot.recover.return_value = Receipt(self.queue.jobs()[1]["key"], 99000002, "original")
        self.assertEqual("running", self.queue.step(bot))
        self.assertEqual("original", self.queue.jobs()[1]["chat"])

    def test_untrusted_or_partial_receipt(self):
        self.queue.scan(snapshot())
        self.queue.step(self.bot)
        job = self.queue.jobs()[1]
        done = Receipt(job["key"], job["issue"], job["chat"], "report", True)
        bot = Mock(channel="mock")
        for change in [dict(key="other"), dict(issue=42), dict(chat="other")]:
            bot.read.return_value = replace(done, **change)
            with self.assertRaises(ValueError):
                self.queue.step(bot)
        for change in [dict(report=" "),
                       dict(settled=False), dict(settled="false")]:
            bot.read.return_value = replace(done, **change)
            self.assertNotEqual("done", self.queue.step(bot))
        bot.read.return_value = None
        self.assertEqual("blocked", self.queue.step(bot))
        bot.read.return_value = done
        self.assertEqual("done", self.queue.step(bot))
        self.assertEqual("report", self.queue.jobs()[1]["report"])
        bot.send.assert_not_called()

    def test_process_crash_on_either_side_of_handoff(self):
        for sent in (False, True):
            with self.subTest(sent=sent):
                q = Queue(self.root / f"{sent}.sqlite")
                q.scan(snapshot())
                code = """
import os, sys
from adapter import Queue
from mock_bot import MockBot
class Crash(MockBot):
    def send(self, *args):
        if sys.argv[3] == "True":
            super().send(*args)
        os._exit(33)
Queue(sys.argv[1]).step(Crash(sys.argv[2]))
"""
                proc = subprocess.run([sys.executable, "-B", "-c", code, str(q.path),
                                       str(self.bot.path), str(sent)], cwd=ROOT, timeout=20)
                self.assertEqual(33, proc.returncode)
                original = q.jobs()[1]
                self.assertEqual("dispatching", original["state"])
                self.assertEqual("running", Queue(q.path).step(MockBot(self.bot.path)))
                self.assertEqual(1, sum(r["key"] == original["key"] for r in self.chats()))
                self.assertEqual("mock-" + original["key"], q.jobs()[1]["chat"])

    def test_concurrent_processes_share_one_lane(self):
        with ThreadPoolExecutor(6) as pool:
            scans = list(pool.map(lambda _: self.cli("scan", str(ROOT / "sample.json")), range(6)))
            for p in scans:
                self.assertEqual(0, p.returncode, p.stderr)
            self.assertEqual(3, sum(json.loads(p.stdout)["added"] for p in scans))
            runs = list(pool.map(lambda _: self.cli("run"), range(6)))
            for p in runs:
                self.assertIn(p.returncode, (0, 2), p.stderr)
        self.assertEqual([99000002, 99000001, 99000003], [c["issue"] for c in self.chats()])
        self.assertEqual(["done"] * 3, [j["state"] for j in self.queue.jobs()])
        with transaction(self.queue.path) as db:
            events = [(r["job"], r["state"]) for r in db.execute(
                "SELECT * FROM events WHERE state IN ('dispatching','done') ORDER BY seq")]
        self.assertEqual([(n, s) for n in (2, 1, 3) for s in ("dispatching", "done")], events)

    def test_database_rejects_two_active_jobs(self):
        self.queue.scan(snapshot())
        with self.assertRaises(sqlite3.IntegrityError), transaction(self.queue.path) as db:
            db.execute("UPDATE jobs SET state='dispatching'")

    def test_no_live_mode(self):
        self.assertNotEqual(0, self.cli("run", "--live").returncode)
        self.assertEqual([], self.chats())

    def test_jnpm_pages_are_read_only(self):
        rows = snapshot()["entities"]
        def search(argv):
            self.assertEqual(["call", "searchIssues", "--args-json"], argv[:3])
            args = json.loads(argv[3])
            self.assertEqual(("90000001", "19", "14"),
                             (args["assignees"], args["type_ids"], args["state_ids"]))
            offset = args["offset"]
            return {"ok": True, "data": {"total": 3, "entities": rows[offset:offset + 2]}}
        self.assertEqual(3, self.queue.scan(search_issues(search, 90000001, 1)))
        for batch in [[], [rows[0]]]:
            broken = Mock(side_effect=[search(["call", "searchIssues", "--args-json",
                '{"offset":0,"assignees":"90000001","type_ids":"19","state_ids":"14"}']),
                {"ok": True, "data": {"total": 3, "entities": batch}}])
            with self.assertRaises(ValueError):
                search_issues(broken, 90000001, 2)

    def test_orca_handoff_with_late_children_and_lost_response(self):
        self.queue.scan(snapshot())
        runner = Mock(side_effect=TimeoutError)
        store = {}
        bot = OrcaBot(runner, store.get)
        self.assertEqual("blocked", self.queue.step(bot))
        job = self.queue.jobs()[1]
        key = job["key"]
        argv = runner.call_args.args[0]
        self.assertIn("bot:Unity任务协调官", argv)
        self.assertIn(key, argv[argv.index("--subject")+1])
        self.assertNotIn("99000001", " ".join(argv))
        self.assertEqual("blocked", Queue(self.queue.path).step(bot))
        with self.assertRaises(ValueError):
            self.queue.step(self.bot)
        store[key] = dict(key=key, issue=job["issue"], chat="fixture-chat",
                          report="fixture",
                          final=True, published=False, children_complete=True,
                          children=["done", "running"])
        self.assertEqual("reporting", self.queue.step(bot))
        store[key]["children"][1] = "done"
        self.assertEqual("reporting", self.queue.step(bot))
        store[key]["published"] = True
        self.assertEqual("done", self.queue.step(bot))
        runner.assert_called_once()


if __name__ == "__main__":
    unittest.main()
