"""Replay the local Orca CLI contract with no subprocess or network."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapter import Queue, Receipt
from test_once import final_body
from orca_sim import (COORD, PREFIX, Simulation, close_owned, fixtures,
                      instructions, run_queue, sender_for, subject)


class SimulationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "orca-sim.sqlite"
        self.queue = Queue(path)
        self.queue.scan(fixtures())
        self.sender = "term_test"
        self.coord = PREFIX + "coord"
        self.child = PREFIX + "child"
        self.key = self.queue.jobs()[0]["key"]
        tag = subject(self.key, 1)
        self.bot = Simulation(Mock(side_effect=self.cli), self.sender, path)
        self.requests = []
        self.active = set()

        def msg(n, origin, to, kind, title, body, thread=None):
            return dict(id=str(n), sequence=n, created_at="test", from_handle=origin,
                        to_handle=to, type=kind, subject=title, body=body, thread_id=thread)
        self.rows = [
            msg(1, self.sender, self.coord, "handoff", tag, instructions(self.key, 1)),
            msg(2, self.coord, self.child, "question", "REVIEW-" + tag, "review"),
            msg(3, self.child, self.coord, "status", "Re", "ended without answering", "2"),
            msg(4, self.child, self.coord, "status", "Re", f"CHECK-{tag} 9 checked", "2"),
            msg(5, self.coord, self.sender, "status", "Re", final_body(tag, conclusion="9"), "1")]

    def cli(self, *args):
        if args[:2] == ("orchestration", "send"):
            self.requests.append(args)
            return {}
        if args[:2] == ("orchestration", "inbox"):
            return {"messages": self.rows}
        if args[:2] == ("agent", "read"):
            return {"orcaSessionId": args[2].removeprefix(PREFIX),
                    "state": "working" if args[2] in self.active else "done"}
        self.fail(str(args))

    def test_real_route_ignores_untrusted_prompt_and_unknown_case(self):
        self.bot.send(self.key, 1, "UNTRUSTED JNPM #123456")
        self.assertEqual(1, len(self.requests))
        cmd = self.requests[0]
        self.assertNotIn("UNTRUSTED", str(cmd))
        self.assertIn("bot:" + COORD, cmd)
        self.assertEqual(instructions(self.key, 1), cmd[cmd.index("--body") + 1])
        for key, issue in [(self.key, 123456), ("malformed", 1)]:
            with self.assertRaises(ValueError):
                self.bot.send(key, issue, "ignored")
        self.assertEqual(1, len(self.requests))

    def test_false_status_and_active_participants_do_not_release(self):
        final = self.rows.pop()
        self.assertEqual("running", self.queue.step(self.bot))
        self.rows.append(final)
        for who in (self.child, self.coord):
            self.active = {who}
            self.assertEqual("running", self.queue.step(self.bot))
            self.assertEqual("pending", self.queue.jobs()[1]["state"])
        self.active.clear()
        self.assertEqual("done", self.queue.step(self.bot))
        self.assertEqual(1, len(self.requests))

    def test_wrong_sender_thread_answer_and_order_block(self):
        final = self.rows[-1]
        for change in (dict(from_handle=self.child), dict(thread_id="other")):
            self.rows[-1] = dict(final, **change)
            self.assertEqual("running", self.queue.step(self.bot))
        for change in (dict(body=final_body(subject(self.key, 1), conclusion="12")), dict(sequence=3)):
            self.rows[-1] = dict(final, **change)
            with self.assertRaises(ValueError):
                self.queue.step(self.bot)
        self.assertEqual(1, len(self.requests))

    def test_missing_original_cannot_complete(self):
        self.rows.clear()
        self.assertEqual("blocked", self.queue.step(self.bot))
        self.assertEqual(1, len(self.requests))

    def test_duplicate_handoff_requires_reconciliation(self):
        self.rows.append(dict(self.rows[0], id="extra"))
        with self.assertRaises(ValueError):
            self.queue.step(self.bot)
        self.rows.pop()
        self.assertEqual(1, len(self.requests))
        self.assertEqual("done", self.queue.step(self.bot))

    def test_crash_after_send_recovers_without_resend(self):
        self.bot.call.side_effect = RuntimeError("interrupted after send")
        with self.assertRaises(RuntimeError):
            self.queue.step(self.bot)
        self.assertEqual("dispatching", self.queue.jobs()[0]["state"])
        self.bot.call.side_effect = self.cli
        self.assertEqual("done", Queue(self.queue.path).step(self.bot))
        self.assertFalse(self.requests)
        self.assertEqual(0, self.queue.scan(fixtures()))
        with self.assertRaises(ValueError):
            self.bot.audit(self.queue.jobs())

    def test_wait_is_non_consuming_and_scoped(self):
        self.bot.call.side_effect = None
        self.bot.call.return_value = {"messages": []}
        self.assertEqual([], self.bot.wait(1.5))
        self.bot.call.assert_called_once_with("orchestration", "check", "--terminal",
                                              self.sender, "--peek", "--wait",
                                              "--timeout-ms", "1500")

    @patch("orca_sim.log")
    def test_run_drains_in_order_with_duplicate_wakes_and_replay(self, _):
        order = []
        bot = Mock(channel="test")

        def send(key, issue, prompt):
            order.append(("send", issue))
            return Receipt(key, issue, str(issue))

        def read(key, chat):
            issue = int(chat)
            done = order[-1] == ("read", issue)
            order.append(("read", issue))
            return Receipt(key, issue, chat, "result", done)

        bot.send.side_effect = send
        bot.read.side_effect = read
        bot.wait.return_value = [{"id": "old-notification"}]
        bot.audit.return_value = "verified"
        self.assertEqual("verified", run_queue(self.queue, bot, 60, sleep=lambda _: None))
        self.assertEqual([("send", 1), ("read", 1), ("read", 1),
                          ("send", 2), ("read", 2), ("read", 2)], order)
        self.assertEqual("verified", run_queue(Queue(self.queue.path), bot, 60))
        self.assertEqual(2, bot.send.call_count)
        self.assertEqual(4, bot.wait.call_count)

    @patch("orca_sim.log")
    def test_timeout_holds_lane_and_restart_uses_original_claim(self, _):
        now = [0]
        bot = Mock(channel="test")
        bot.send.side_effect = TimeoutError
        bot.recover.return_value = None
        def wait(seconds):
            now[0] += seconds
            return []
        bot.wait.side_effect = wait
        for _ in range(2):
            with self.assertRaises(TimeoutError):
                run_queue(Queue(self.queue.path), bot, 25, clock=lambda: now[0])
        bot.send.assert_called_once()
        self.assertEqual(["unknown", "pending"], [j["state"] for j in self.queue.jobs()])
        self.assertEqual(50, now[0])

    def test_terminal_ownership_and_reuse(self):
        call = Mock()
        call.return_value = {"terminal": {"handle": self.sender, "incarnationId": "original"}}
        path = self.queue.path
        self.assertEqual(self.sender, sender_for(path, call, None, "run"))
        title = call.call_args.args[-1]
        self.assertEqual(self.sender, sender_for(path, call, None, "run"))
        call.assert_called_once()
        with self.assertRaises(ValueError):
            sender_for(path, call, "term_other", "run")
        term = dict(handle=self.sender, title=title, incarnationId="changed")
        call.return_value = {"terminals": [term]}
        with self.assertRaises(ValueError):
            close_owned(path, call)
        self.assertEqual(("terminal", "list"), call.call_args.args[:2])
        term["incarnationId"] = "original"
        close_owned(path, call)
        call.assert_called_with("terminal", "close", "--terminal", self.sender)
        call.reset_mock()
        close_owned(path, call)
        call.assert_not_called()

    def test_never_close_user_supplied_terminal(self):
        call = Mock()
        sender_for(self.queue.path, call, self.sender, "run")
        close_owned(self.queue.path, call)
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
