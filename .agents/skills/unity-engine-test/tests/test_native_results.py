import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from parse_native_results import parse
from summarize_results import summarize


def event(phase, state=0, name="Reader.Page", pid=10):
    return "##utp:" + json.dumps(dict(type="TestStatus", version=2, phase=phase,
                                     name=name, processId=pid, state=state)) + "\n"


class Results(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "console.log"
        self.good = event("Begin") + event("End", 4)
        self.end = "All Tests Finished\n"

    def check(self, lines, code=0, **kwargs):
        self.path.write_text(lines, encoding="utf-8")
        return parse(self.path, code, "Reader", **kwargs)["status"]

    def test_repeats(self):
        self.assertEqual(self.check(self.good * 2 + self.end, repeat=2), "PASS")
        self.assertEqual(self.check(self.good + self.end, repeat=2), "INCONCLUSIVE")

    def test_exit_zero_does_not_mask_failure(self):
        self.assertEqual(self.check(event("Begin") + event("End", 5) + self.end), "FAIL")

    def test_empty_truncated_malformed_and_mixed_logs(self):
        for lines in ("", self.end, self.good, self.good + "##utp:bad\n" + self.end,
                      self.good + "1 failures!\n" + self.end,
                      event("End", 4) + self.end, self.good + event("Begin") + self.end,
                      event("Begin") + event("End", 3) + self.end, self.good + self.end * 2,
                      event("Begin") + event("End", 4, pid=11) + self.end):
            with self.subTest(lines=lines):
                self.assertEqual(self.check(lines), "INCONCLUSIVE")

    def test_wrong_pid_exit_or_filter(self):
        for kwargs in (dict(pid=1), dict(code=2), dict(expected=["Reader.Missing"])):
            self.assertEqual(self.check(self.good + self.end, **kwargs), "INCONCLUSIVE")
        self.assertEqual(self.check(self.good.replace("Reader", "Writer") + self.end), "INCONCLUSIVE")

    def test_coverage_requires_evidence_and_consistent_candidate(self):
        plan = dict(candidate_sha256="a", required=["native"], optional=["scene"])
        report = dict(case="native", status="PASS", candidate_sha256="a", evidence=str(self.path))
        with self.assertRaises(ValueError):
            summarize(plan, [report], "a")
        self.path.write_text("observed")
        result = summarize(plan, [report], "a")
        self.assertTrue(result["required_pass"])
        self.assertEqual(result["uncovered_optional"], ["scene"])
        for bad in ([report, report], [dict(report, case="other")], [dict(report, candidate_sha256="b")]):
            with self.assertRaises(ValueError):
                summarize(plan, bad, "a")
        with self.assertRaises(ValueError):
            summarize(plan, [], "b")

    def test_missing_or_unsuccessful_required_items_block(self):
        plan = dict(candidate_sha256="a", required=["scene"])
        self.assertFalse(summarize(plan, [], "a")["required_pass"])
        for status in ("FAIL", "INCONCLUSIVE", "BLOCKED", "NOT_RUN"):
            report = dict(case="scene", status=status, candidate_sha256="a")
            self.assertFalse(summarize(plan, [report], "a")["required_pass"])
