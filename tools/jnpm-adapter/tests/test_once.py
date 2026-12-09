import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapter import Queue, transaction
from once import claim, execute, verify
from adapter import brief
from receipts import PREFIX
from orca_sim import fixtures


def final_body(tag, **changes):
    data = dict(conclusion="同一症状", evidence="两份日志", limitations="缺少转储",
                root_cause="unconfirmed", next_steps="补充原件", children_complete=True)
    return "FINAL-" + tag + " " + json.dumps(dict(data, **changes))


class OneTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "one.sqlite"
        self.q = Queue(self.path)
        self.q.scan(fixtures())
        with transaction(self.path) as db:
            db.execute("INSERT INTO binding VALUES(1,'jnpm-dry-run:5029:77')")
        self.key = self.q.pending()[0]["key"]
        self.tag = "JNPM-1-" + self.key
        self.call = Mock(return_value={"terminal": dict(handle="term_t", incarnationId="version")})
        self.sender = "term_t"
        self.coord, self.inv, self.rev = [PREFIX + x for x in ("c", "i", "r")]

    def mail(self, prompt):
        def msg(n, src, dest, kind, title, text, thread=None):
            return dict(id=str(n), sequence=n, from_handle=src, to_handle=dest, type=kind,
                        subject=title, body=text, thread_id=thread, created_at="now")
        return [msg(1, self.sender, self.coord, "handoff", self.tag, prompt),
                msg(2, self.coord, self.inv, "question", "context", "request"),
                msg(3, self.inv, self.coord, "status", "Re", "observations", "2"),
                msg(4, self.coord, self.rev, "question", "follow up", "review"),
                msg(5, self.rev, self.coord, "status", "Re", "additional details", "4"),
                msg(6, self.coord, self.sender, "status", "Re", final_body(self.tag), "1")]

    def test_only_current_head_and_owner(self):
        for owner, key in [(78, self.key), (77, "bad"), (77, self.q.pending()[1]["key"])]:
            with self.assertRaises(ValueError):
                claim(self.path, owner, key, self.call)
        self.call.assert_not_called()

    def test_restart_and_concurrent_claim_dont_resend(self):
        a, _, first = claim(self.path, 77, self.key, self.call)
        b, _, second = claim(self.path, 77, self.key, self.call)
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(a, b)
        self.call.assert_called_once()
        with self.assertRaises(ValueError):
            claim(self.path, 77, self.q.pending()[0]["key"], self.call)

    def inspect(self, rows, active=(), chat=None):
        box = Mock(sender=self.sender, spec=["sender", "messages", "ended"])
        box.messages.return_value = list(reversed(rows))
        box.ended.side_effect = lambda h: h not in active
        prompt = brief(self.key, 1, 77)
        return verify(box, self.tag, prompt, chat)

    def test_chat_report_precedes_single_adapter_receipt(self):
        prompt = brief(self.key, 1, 77)
        self.assertLess(prompt.index("先在当前协调官聊天"), prompt.index("再用 orchestration reply"))
        self.assertIn("用户可见的中文报告，以 JNPM #1 开头", prompt)
        self.assertIn("不用 NO_REPLY", prompt)
        self.assertIn("原 handoff 发送一次 JSON 回执", prompt)
        self.assertEqual(1, prompt.count("FINAL-" + self.tag))
        rows = self.mail(prompt)
        final = rows[-1]
        rows[-1] = dict(final, body="JNPM #1 根因未确认，缺少原始转储。")
        self.assertEqual("running", self.inspect(rows)[0])
        rows.append(dict(final, id="7", sequence=7))
        self.assertEqual("done", self.inspect(rows)[0])

    def test_no_fixed_roles_or_review(self):
        prompt = brief(self.key, 1, 77)
        for name in ("Engine", "Bugfix", "Performance", "Crash", "只读", "回写"):
            self.assertIn(name, prompt)
        for term in ("CodeReview", "工程师", "FINDING-", "CHECK-", "两次派工"):
            self.assertNotIn(term, prompt)
        rows = self.mail(prompt)
        for path in ([rows[0], rows[-1]], rows[:3] + rows[-1:], rows):
            state, _, proof = self.inspect(path)
            self.assertEqual("done", state)
            self.assertEqual("unconfirmed", proof["result_data"]["root_cause"])
            self.assertEqual(len(path), len(proof["messages"]))

    def test_nested_and_reused_chats_wait_for_everyone(self):
        rows = self.mail(brief(self.key, 1, 77))
        rows[3]["from_handle"] = rows[4]["to_handle"] = self.inv
        rows[3]["sequence"], rows[2]["sequence"] = 3, 4
        for active in (self.coord, self.inv, self.rev):
            self.assertEqual("reporting", self.inspect(rows, [active])[0])
        self.assertEqual("done", self.inspect(rows)[0])
        rows = self.mail(brief(self.key, 1, 77))
        rows[3]["to_handle"] = rows[4]["from_handle"] = self.inv
        self.assertEqual(2, len(self.inspect(rows)[2]["participants"]))

    def test_unrelated_work_ignored_and_unknown_participant_fails_closed(self):
        rows = self.mail(brief(self.key, 1, 77))
        rows.append(dict(rows[1], sequence=8, id="extra", from_handle="orca_session_id:elsewhere"))
        self.assertEqual("done", self.inspect(rows)[0])
        rows[1]["to_handle"] = "unobservable"
        with self.assertRaises(ValueError):
            self.inspect(rows)

    def test_final_must_match_original_request_and_sender(self):
        rows = self.mail(brief(self.key, 1, 77))
        for delta in (dict(thread_id="other"), dict(from_handle=self.inv), dict(to_handle="else"),
                      dict(body="ended without answering"), dict(body=final_body("other")),
                      dict(type="question", from_handle="other")):
            self.assertEqual("running", self.inspect(rows[:-1] + [dict(rows[-1], **delta)])[0])
        self.assertEqual("unknown", self.inspect(rows[1:])[0])
        for invalid in (rows + [rows[-1]], [dict(rows[0], body="other")] + rows[1:],
                        rows[:-1] + [dict(rows[-1], sequence=3)],
                        rows + [dict(rows[1], id="new", sequence=7)]):
            with self.assertRaises(ValueError):
                self.inspect(invalid)
        with self.assertRaises(ValueError):
            self.inspect(rows, chat="other")

    def test_late_dispatch_during_final_verification_blocks(self):
        prompt = brief(self.key, 1, 77)
        rows = self.mail(prompt)
        box = Mock(sender=self.sender)
        box.ended.return_value = True
        box.messages.side_effect = [rows, rows + [dict(rows[1], sequence=7, id="late")]]
        with self.assertRaises(ValueError):
            verify(box, self.tag, prompt, "c")

    def test_reject_invalid_or_incomplete_report(self):
        rows = self.mail(brief(self.key, 1, 77))
        for body in ["FINAL-" + self.tag + " " + value for value in ("", "done", "{}", "[]")] + [
                final_body(self.tag, **change) for change in (
                    dict(children_complete=False), dict(children_complete=1), dict(evidence=" "),
                    dict(root_cause="maybe"), dict(next_steps=None), dict(conclusion=""))]:
            with self.assertRaises(ValueError):
                self.inspect(rows[:-1] + [dict(rows[-1], body=body)])

    def test_old_in_progress_prompt_can_finish_without_resend(self):
        prompt = "以下两次派工严格串行"
        rows = self.mail(prompt)
        rows[-1]["body"] = "FINAL-" + self.tag + " 原回执"
        box = Mock(sender=self.sender)
        box.messages.return_value = rows
        box.ended.return_value = True
        self.assertEqual("done", verify(box, self.tag, prompt, "c")[0])

    @patch("once.log")
    @patch("once.close_terminal")
    @patch("once.Mailbox")
    def test_exactly_one_even_on_completed_replay(self, mailbox, close, log):
        b = mailbox.return_value
        b.sender = self.sender
        b.ended.return_value = True
        b.messages.side_effect = lambda: self.mail(self.call.call_args.args[-1])
        a = execute(self.path, 77, self.key, self.call, 10)
        self.assertEqual(a["result"], "verified")
        self.assertEqual(6, len(a["messages"]))
        self.assertEqual(a, execute(self.path, 77, self.key, self.call, 10))
        self.assertEqual(1, sum(x.args[:2] == ("orchestration", "send") for x in self.call.call_args_list))
        close.assert_called_once()
        self.assertEqual(["done", "pending"], [j["state"] for j in self.q.jobs()])


if __name__ == "__main__":
    unittest.main()
