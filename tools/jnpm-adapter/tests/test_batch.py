import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapter import Queue, transaction
from batch import reserve, run
from once import claim
from orca_sim import fixtures
import test_once


class BatchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "batch.sqlite"
        self.q = Queue(self.path)
        self.snapshot = fixtures()
        rows = self.snapshot["entities"]
        rows.append(dict(rows[1], id=3))
        self.snapshot["total"] = 3
        self.owner = self.snapshot["assignee"]
        self.q.scan(self.snapshot)
        with transaction(self.path) as db:
            db.execute("INSERT INTO binding VALUES(1,?)", (f"jnpm-dry-run:5029:{self.owner}",))
        self.keys = [j["key"] for j in self.q.pending()][:2]
        self.sent, self.closed = [], []
        self.missing = False
        self.box = self.enterContext(patch("once.Mailbox")).return_value
        self.box.ended.return_value = True
        self.enterContext(patch("once.close_terminal", side_effect=lambda c,s: self.closed.append(s["key"])))
        for name in ("once.log", "batch.log"):
            self.enterContext(patch(name))

    def call(self, *args):
        n = len(self.sent)
        if args[:2] == ("terminal", "create"):
            self.assertEqual(self.sent, self.closed)
            self.box.sender = f"term_{n}"
            return {"terminal": dict(handle=f"term_{n}", incarnationId="version")}
        self.assertEqual(args[:2], ("orchestration", "send"))
        self.sent.append(self.keys[n])
        self.sender = self.box.sender = args[3]
        self.coord, self.inv, self.rev = [f"orca_session_id:{x}{n}" for x in "cir"]
        self.tag = args[-3]
        self.rows = test_once.OneTest.mail(self, args[-1])
        for row in self.rows:
            row["sequence"] += 6*n
        self.box.messages.side_effect = lambda: self.rows[:-1] if self.missing else self.rows

    def start(self, refresh=None):
        return run(self.keys, self.call, 0, refresh or (lambda: {"database": self.path}))

    def test_two_then_stop_and_replay(self):
        result = self.start()
        self.assertEqual([1, 2], [r["issue"] for r in result["investigations"]])
        self.assertEqual(self.start(), result)
        self.assertEqual(self.keys, self.sent)
        self.assertEqual(self.keys, self.closed)
        self.assertEqual([3], [p["issue"] for p in self.q.pending()])

    def test_dynamic_paths_and_inflight_child_block_next_dispatch(self):
        # Use the actual batch/once functions. No real CLI, network, or user state.
        old_call = self.call
        def dispatch(*args):
            result = old_call(*args)
            if args[:2] == ("orchestration", "send"):
                if len(self.sent) == 1:
                    self.rows[3]["from_handle"] = self.rows[4]["to_handle"] = self.inv
                    self.rows[2]["sequence"], self.rows[3]["sequence"] = 4, 3
                else:
                    self.rows = [self.rows[0], self.rows[-1]]
            return result
        self.call = dispatch
        self.box.ended.side_effect = lambda handle: handle != self.rev
        with self.assertRaises(TimeoutError):
            self.start()
        self.assertEqual(self.keys[:1], self.sent)
        self.assertEqual(["reporting", "pending", "pending"], [j["state"] for j in self.q.jobs()])
        self.box.ended.side_effect = None
        result = self.start()
        self.assertEqual([3, 1], [len(r["participants"]) for r in result["investigations"]])
        self.assertEqual(self.keys, self.sent)
        self.assertEqual(self.keys, self.closed)
        self.assertEqual(self.start(), result)
        self.assertEqual(self.keys, self.sent)

    def test_missing_final_blocks_then_resume(self):
        self.missing = True
        with self.assertRaises(TimeoutError):
            self.start()
        self.assertEqual(self.keys[:1], self.sent)
        self.assertEqual([], self.closed)
        self.missing = False
        self.start()
        self.assertEqual(self.keys, self.sent)

    def test_manifest_and_single_exclusion(self):
        a,b = self.keys
        c = self.q.pending()[-1]["key"]
        for keys in ([a], [a,a], [b,a], [a,c]):
            with self.assertRaises(ValueError):
                reserve(self.path, self.owner, keys)
        reserve(self.path, self.owner, self.keys)
        with self.assertRaises(ValueError):
            reserve(self.path, self.owner, [a,c])
        with self.assertRaises(ValueError):
            claim(self.path, self.owner, a, self.call)
        with self.assertRaises(ValueError):
            claim(self.path, self.owner, b, self.call, batch=a)
        self.assertEqual([], self.sent)

    def test_invalid_final_never_releases_batch(self):
        old_call = self.call
        def dispatch(*args):
            result = old_call(*args)
            if args[:2] == ("orchestration", "send"):
                self.rows[-1]["body"] = test_once.final_body(self.tag, children_complete=False)
            return result
        self.call = dispatch
        for _ in range(2):
            with self.assertRaises(ValueError):
                self.start()
        self.assertEqual(self.keys[:1], self.sent)
        self.assertEqual([], self.closed)

    def test_second_withdrawn_no_substitute(self):
        def refresh():
            if self.sent:
                self.snapshot["entities"].pop(1)
                self.snapshot.update(total=2, revision=2)
                self.q.scan(self.snapshot)
            return {"database": self.path}
        with self.assertRaises(ValueError):
            self.start(refresh)
        self.assertEqual(self.keys[:1], self.sent)
        self.assertEqual([3], [p["issue"] for p in self.q.pending()])

    def test_crash_between_items(self):
        def refresh():
            if self.sent:
                raise OSError("read failed")
            return {"database": self.path}
        with self.assertRaises(OSError):
            self.start(refresh)
        self.assertEqual(self.keys[:1], self.closed)
        self.start()
        self.assertEqual(self.keys, self.sent)
