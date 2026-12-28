import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify  # noqa: E402

NUNIT_PASS = '<test-run total="3" passed="3" failed="0" skipped="0" />'
NUNIT_FAIL = '<test-run total="3" passed="2" failed="1" skipped="0" />'


def fake_proc(code=0, out="", err=""):
    return SimpleNamespace(returncode=code, stdout=out, stderr=err)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name).resolve()
        self.root = self.workspace / ".validation"
        self.root.mkdir()
        (self.workspace / "scripts").mkdir()
        (self.workspace / "tools").mkdir()
        (self.workspace / "scripts" / "run-test.ps1").write_text("# dummy", encoding="utf-8")
        (self.workspace / "tools" / "jn-build-test.ps1").write_text("# dummy", encoding="utf-8")

    def call(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = verify.main(["--root", str(self.root), *argv])
        return code, out.getvalue()

    def result(self, task, check):
        return json.loads((self.root / task / check / "result.json").read_text(encoding="utf-8"))

    def write_result_file(self, task, check, status, evidence=True, candidate=None):
        folder = self.root / task / check
        folder.mkdir(parents=True, exist_ok=True)
        item = {"schema": verify.SCHEMA, "check_id": check, "type": "native", "status": status,
                "candidate": candidate, "evidence": [{"kind": "log", "path": str(folder)}] if evidence else []}
        (folder / "result.json").write_text(json.dumps(item), encoding="utf-8")


class CandidateTests(Base):
    def git(self, *args):
        proc = subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)
        return proc.stdout

    def setUp(self):
        super().setUp()
        self.repo = self.workspace / "repo"
        self.repo.mkdir()
        (self.repo / "a.txt").write_text("base")
        self.git("init", "-q")
        self.git("add", "a.txt")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")

    def test_create_then_check_detects_changes(self):
        code, out = self.call("candidate", "create", "--task", "t1", "--repo", f"git:{self.repo}")
        self.assertEqual(code, 0, out)
        manifest = json.loads((self.root / "t1" / "candidate.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["state"]["repos"][0]["head"], self.git("rev-parse", "HEAD").decode().strip())
        code, _ = self.call("candidate", "check", "--task", "t1")
        self.assertEqual(code, 0)
        (self.repo / "a.txt").write_text("changed")
        code, out = self.call("candidate", "check", "--task", "t1")
        self.assertEqual(code, 1, out)

    def test_missing_manifest_is_usage_error(self):
        code, _ = self.call("candidate", "check", "--task", "absent")
        self.assertEqual(code, 4)


class AssertLogTests(Base):
    def setUp(self):
        super().setUp()
        self.log = self.workspace / "session.log"
        self.log.write_text("line one\nAll tests passed: 12\nwarning: deprecated\n", encoding="utf-8")

    def test_pattern_pass(self):
        code, out = self.call("assert", "log", "--task", "t", "--check", "l1",
                              "--file", str(self.log), "--pattern", r"tests passed: \d+")
        self.assertEqual(code, 0, out)
        item = self.result("t", "l1")
        self.assertEqual(item["status"], "PASS")
        self.assertEqual(item["assertions"][0]["matched"], 1)
        self.assertEqual(item["assertions"][0]["lines"][0]["line"], 2)

    def test_pattern_missing_fails(self):
        code, _ = self.call("assert", "log", "--task", "t", "--check", "l2",
                            "--file", str(self.log), "--pattern", "never-there")
        self.assertEqual(code, 1)
        self.assertEqual(self.result("t", "l2")["status"], "FAIL")

    def test_forbid_matched_fails_and_min_count(self):
        code, _ = self.call("assert", "log", "--task", "t", "--check", "l3", "--file", str(self.log),
                            "--pattern", "e", "--min-count", "2", "--forbid", "(?i)warning")
        self.assertEqual(code, 1)
        item = self.result("t", "l3")
        kinds = {a["kind"]: a for a in item["assertions"]}
        self.assertFalse(kinds["forbid"]["ok"])
        self.assertTrue(kinds["require"]["ok"])

    def test_ignore_case(self):
        code, _ = self.call("assert", "log", "--task", "t", "--check", "l4", "--file", str(self.log),
                            "--pattern", "WARNING", "--ignore-case")
        self.assertEqual(code, 0)

    def test_missing_file_blocked(self):
        code, _ = self.call("assert", "log", "--task", "t", "--check", "l5",
                            "--file", str(self.workspace / "missing.log"), "--pattern", "x")
        self.assertEqual(code, 2)
        self.assertEqual(self.result("t", "l5")["status"], "BLOCKED")

    def test_no_patterns_is_usage_error(self):
        code, _ = self.call("assert", "log", "--task", "t", "--check", "l6", "--file", str(self.log))
        self.assertEqual(code, 4)


class RunTests(Base):
    def test_native_pass(self):
        with patch.object(verify, "run_process", return_value=fake_proc(0, "ok")) as runner:
            code, out = self.call("run", "native", "--task", "t", "--check", "n1", "--filter", "Suite.")
        self.assertEqual(code, 0, out)
        cmd = runner.call_args[0][0]
        self.assertIn("run-test.ps1", cmd[5])
        self.assertIn("Native", cmd)
        item = self.result("t", "n1")
        self.assertEqual(item["status"], "PASS")
        self.assertEqual(item["type"], "native")
        self.assertIsNone(item["candidate"])
        self.assertTrue(Path(item["evidence"][0]["path"]).is_file())

    def test_native_busy_is_blocked(self):
        with patch.object(verify, "run_process",
                          return_value=fake_proc(1, "", "Project busy: Temp\\UnityLockfile exists")):
            code, _ = self.call("run", "native", "--task", "t", "--check", "n2", "--filter", "Suite.")
        self.assertEqual(code, 2)
        self.assertEqual(self.result("t", "n2")["status"], "BLOCKED")

    def test_native_error_is_fail(self):
        with patch.object(verify, "run_process",
                          return_value=fake_proc(2, "error C2512: no appropriate constructor\n")):
            code, _ = self.call("run", "native", "--task", "t", "--check", "n3", "--filter", "Suite.")
        self.assertEqual(code, 1)
        item = self.result("t", "n3")
        self.assertEqual(item["status"], "FAIL")
        self.assertIn("C2512", item["issues"][0])

    def test_timeout_is_inconclusive(self):
        with patch.object(verify, "run_process",
                          side_effect=subprocess.TimeoutExpired(["cmd"], 1)):
            code, _ = self.call("run", "native", "--task", "t", "--check", "n4", "--filter", "Suite.")
        self.assertEqual(code, 3)
        self.assertEqual(self.result("t", "n4")["status"], "INCONCLUSIVE")

    def test_editmode_reads_nunit_xml(self):
        def runner(cmd, cwd=None, timeout=None):
            target = Path(cmd[cmd.index("-Results") + 1])
            target.write_text(NUNIT_PASS, encoding="utf-8")
            return fake_proc(0, "ok")

        with patch.object(verify, "run_process", side_effect=runner):
            code, _ = self.call("run", "editmode", "--task", "t", "--check", "e1", "--filter", "T.")
        self.assertEqual(code, 0)
        item = self.result("t", "e1")
        self.assertEqual(item["status"], "PASS")
        self.assertEqual(item["totals"]["failed"], 0)

    def test_editmode_failed_xml_and_missing_xml(self):
        def fail_runner(cmd, cwd=None, timeout=None):
            Path(cmd[cmd.index("-Results") + 1]).write_text(NUNIT_FAIL, encoding="utf-8")
            return fake_proc(0, "ok")

        with patch.object(verify, "run_process", side_effect=fail_runner):
            code, _ = self.call("run", "editmode", "--task", "t", "--check", "e2", "--filter", "T.")
        self.assertEqual(code, 1)
        self.assertEqual(self.result("t", "e2")["status"], "FAIL")

        with patch.object(verify, "run_process", return_value=fake_proc(0, "ok")):
            code, _ = self.call("run", "editmode", "--task", "t", "--check", "e3", "--filter", "T.")
        self.assertEqual(code, 3)
        self.assertEqual(self.result("t", "e3")["status"], "INCONCLUSIVE")

    def test_build_pass_and_missing_script(self):
        with patch.object(verify, "run_process", return_value=fake_proc(0, "build ok")) as runner:
            code, _ = self.call("run", "build", "--task", "t", "--check", "b1")
        self.assertEqual(code, 0)
        self.assertEqual(self.result("t", "b1")["type"], "build")
        cmd = runner.call_args[0][0]
        self.assertTrue(cmd[5].endswith("jn-build-test.ps1"))
        self.assertIn("-Workspace", cmd)
        with patch.object(verify, "script_path", return_value=self.workspace / "missing.ps1"):
            code, _ = self.call("run", "build", "--task", "t", "--check", "b2")
        self.assertEqual(code, 2)

    def test_scripts_live_in_skill_directory(self):
        self.assertTrue(verify.script_path("run-test.ps1").is_file())
        self.assertTrue(verify.script_path("jn-build-test.ps1").is_file())
        self.assertTrue(verify.script_path("t3-env.ps1").is_file())
        self.assertEqual(verify.script_path("run-test.ps1").parent, verify.script_path("verify.py").parent)


class EnvTests(Base):
    def test_manifest_override_and_restore(self):
        with patch.object(verify, "run_process", return_value=fake_proc(0, "Manifest updated.")) as runner:
            code, _ = self.call("env", "manifest", "--task", "t", "--check", "m1",
                                "--override", "pkg.a=dir-a", "--override", "pkg.b=dir-b")
        self.assertEqual(code, 0)
        cmd = runner.call_args[0][0]
        self.assertTrue(any(part.endswith("t3-env.ps1") for part in cmd))
        self.assertIn("pkg.a=dir-a;pkg.b=dir-b", cmd)
        self.assertEqual(self.result("t", "m1")["type"], "env-manifest")
        with patch.object(verify, "run_process", return_value=fake_proc(0, "Restored.")) as runner:
            code, _ = self.call("env", "manifest", "--task", "t", "--check", "m2", "--restore")
        self.assertEqual(code, 0)
        self.assertIn("-Restore", runner.call_args[0][0])

    def test_manifest_busy_is_blocked(self):
        with patch.object(verify, "run_process",
                          return_value=fake_proc(1, "", "Project busy: lock exists")):
            code, _ = self.call("env", "manifest", "--task", "t", "--check", "m3", "--restore")
        self.assertEqual(code, 2)

    def test_launch_writes_result(self):
        with patch.object(verify, "run_process", return_value=fake_proc(0, "Engine: x")) as runner:
            code, _ = self.call("env", "launch", "--task", "t", "--check", "l1",
                                "--engine", "Unity.exe", "--gfx", "vulkan", "--mode", "batch")
        self.assertEqual(code, 0)
        cmd = runner.call_args[0][0]
        self.assertIn("vulkan", cmd)
        self.assertIn("batch", cmd)
        self.assertEqual(self.result("t", "l1")["type"], "env-launch")


class JudgeTests(Base):
    def plan(self, **data):
        path = self.workspace / "plan.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_all_pass_with_candidate_and_review(self):
        self.write_result_file("t", "c1", "PASS", candidate="cid")
        (self.root / "t" / "review.json").write_text(json.dumps({
            "author": "a", "verifier": "b", "verdict": "PASS",
            "evidence": [{"kind": "report", "path": "x"}]}), encoding="utf-8")
        with patch.object(verify, "candidate_check", return_value=("cid", True)):
            code, out = self.call("judge", "--task", "t",
                                  "--plan", self.plan(required=["c1"], require_review=True))
        self.assertEqual(code, 0, out)

    def test_review_by_author_inconclusive(self):
        self.write_result_file("t", "c1", "PASS", candidate="cid")
        (self.root / "t" / "review.json").write_text(json.dumps({
            "author": "a", "verifier": "a", "verdict": "PASS",
            "evidence": [{"kind": "report", "path": "x"}]}), encoding="utf-8")
        with patch.object(verify, "candidate_check", return_value=("cid", True)):
            code, out = self.call("judge", "--task", "t",
                                  "--plan", self.plan(required=["c1"], require_review=True))
        self.assertEqual(code, 3, out)
        self.assertIn("verifier must differ from author", " ".join(self.result("t", "judge")["issues"]))

    def test_missing_check_and_extra_evidence(self):
        with patch.object(verify, "candidate_check", return_value=("cid", True)):
            code, _ = self.call("judge", "--task", "t", "--plan", self.plan(required=["c1"]))
        self.assertEqual(code, 3)

    def test_pass_without_evidence_inconclusive(self):
        self.write_result_file("t", "c1", "PASS", evidence=False, candidate="cid")
        with patch.object(verify, "candidate_check", return_value=("cid", True)):
            code, _ = self.call("judge", "--task", "t", "--plan", self.plan(required=["c1"]))
        self.assertEqual(code, 3)

    def test_candidate_mismatch_inconclusive(self):
        self.write_result_file("t", "c1", "PASS", candidate="old")
        with patch.object(verify, "candidate_check", return_value=("cid", True)):
            code, _ = self.call("judge", "--task", "t", "--plan", self.plan(required=["c1"]))
        self.assertEqual(code, 3)

    def test_candidate_changed_and_optional_failed(self):
        self.write_result_file("t", "c1", "PASS", candidate="cid")
        self.write_result_file("t", "c2", "FAIL", candidate="cid")
        with patch.object(verify, "candidate_check", return_value=("cid", False)):
            code, _ = self.call("judge", "--task", "t",
                                "--plan", self.plan(required=["c1"], optional=["c2"]))
        self.assertEqual(code, 3)

    def test_required_fail(self):
        self.write_result_file("t", "c1", "FAIL", candidate="cid")
        with patch.object(verify, "candidate_check", return_value=("cid", True)):
            code, _ = self.call("judge", "--task", "t", "--plan", self.plan(required=["c1"]))
        self.assertEqual(code, 1)


class ReportTests(Base):
    def test_report_lists_blocking(self):
        self.write_result_file("t", "c1", "PASS")
        self.write_result_file("t", "c2", "FAIL")
        code, out = self.call("report", "--task", "t", "--markdown")
        self.assertEqual(code, 3)
        self.assertIn("**c2**", out)
        report = json.loads((self.root / "t" / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["counts"]["FAIL"], 1)

    def test_report_all_pass(self):
        self.write_result_file("t", "c1", "PASS")
        code, _ = self.call("report", "--task", "t")
        self.assertEqual(code, 0)


class SchemaTests(Base):
    def test_needs_human_requires_reason_and_request(self):
        with self.assertRaises(ValueError):
            verify.write_result(self.root, "t", "h1", "visual", "NEEDS_HUMAN", human_reason="bogus",
                                human_request="look")
        with self.assertRaises(ValueError):
            verify.write_result(self.root, "t", "h2", "visual", "NEEDS_HUMAN", human_reason="visual")
        out = io.StringIO()
        with redirect_stdout(out):
            code = verify.write_result(self.root, "t", "h3", "visual", "NEEDS_HUMAN",
                                       human_reason="visual", human_request="look at frame 120")
        self.assertEqual(code, 3)
        self.assertEqual(self.result("t", "h3")["human_reason"], "visual")

    def test_unknown_status_rejected(self):
        with self.assertRaises(ValueError):
            verify.write_result(self.root, "t", "x", "native", "OK")

    def test_usage_error_exits_4(self):
        with self.assertRaises(SystemExit) as raised:
            self.call("nonexistent-command")
        self.assertEqual(raised.exception.code, 4)


class ProcessTests(Base):
    def test_lock_blocks_and_clean_passes(self):
        lock = self.workspace / "UnityLockfile"
        with patch.object(verify, "run_process", return_value=fake_proc(0, "")):
            code, _ = self.call("process", "clean", "--task", "t", "--check", "p1",
                                "--lock", str(lock))
            self.assertEqual(code, 0)
            lock.write_text("busy", encoding="utf-8")
            code, _ = self.call("process", "clean", "--task", "t", "--check", "p2",
                                "--lock", str(lock))
            self.assertEqual(code, 2)

    def test_running_process_blocks(self):
        lock = self.workspace / "absent.lock"
        with patch.object(verify, "run_process", return_value=fake_proc(0, "Unity:1234\n")):
            code, _ = self.call("process", "clean", "--task", "t", "--check", "p3",
                                "--lock", str(lock))
        self.assertEqual(code, 2)
        self.assertEqual(self.result("t", "p3")["running"], ["Unity:1234"])


if __name__ == "__main__":
    unittest.main()
