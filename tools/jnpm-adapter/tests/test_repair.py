import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import repair
from claude import Loop
from test_preview import issue


# Executed in a real temporary Git checkout. The verifier reads the actual source, not a canned result.
DRIVER = '''from pathlib import Path
import hashlib,json,re
source=Path("Clamp.cs").read_bytes()
limit=int(re.search(rb"limit = (\\d+);", source)[1])
sha=hashlib.sha256(source).hexdigest()
print(json.dumps(dict(source_sha256=sha, build="fixture-"+sha, evidence=f"limit={limit}",
                      original="PASS" if min(12,limit)==10 else "FAIL",
                      adjacent="PASS" if min(3,limit)==3 else "FAIL")))
'''


class RepairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.repo = root / "jnunity"
        self.repo.mkdir()
        (root / "Project-T3").mkdir()
        self.path = self.repo / "Clamp.cs"
        self.before = (b"class Clamp { const int limit = 11; public static int Apply(int n) "
                       b"{ return System.Math.Min(n, limit); } }\r\n")
        self.path.write_bytes(self.before)
        self.verify = root / "verify.py"
        self.verify.write_text(DRIVER, encoding="utf-8")
        for args in (["init", "-q", "-b", "fix/fixture"], ["add", "Clamp.cs"],
                     ["-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                      "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"]):
            subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.hooksPath=disabled", *args],
                           cwd=self.repo, check=True)
        self.rows = [issue(80001, 3)]
        self.loop = Loop(root / "local", root, self.call)
        self.plan = dict(cause="wrong limit", evidence="Clamp.cs:1", change="adjust limit", risk="small",
                         rollback="revert limit", original="12 → 10", adjacent="3 → 3",
                         edits=[dict(old="limit = 11", new="limit = 10")])
        self.verdict = dict(verdict="accept", notes="checked")
        self.calls = []
        for name, replacement in (("material", lambda *a: {"title": "fixture"}), ("invoke", self.invoke)):
            mock = patch.object(repair.worker, name, replacement)
            mock.start()
            self.addCleanup(mock.stop)

    def call(self, argv):
        return {"data": {"getCurrentUser": {"id": 77}, "getIssuePriorities": [{"id": 3, "fullName": "高"}],
                         "searchIssues": {"entities": self.rows, "total": len(self.rows)}}[argv[1]], "ok": True}

    def invoke(self, *args, roles):
        role, = roles
        self.calls.append(role)
        return (self.plan if role == "unity_developer" else self.verdict), [role]

    def fix(self, approval=None):
        return repair.fix(self.loop, "mock", 80001, "jnunity", "Clamp.cs", self.verify, approval)

    def test_approved_red_green_and_dual_review(self):
        plan = self.fix()
        self.assertEqual("needs_approval", plan["state"])
        self.assertEqual(self.before, self.path.read_bytes())
        result = self.fix(plan["approval"])
        self.assertEqual("locally_verified", result["state"])
        self.assertEqual("FAIL", result["baseline"]["original"])
        self.assertEqual("PASS", result["candidate"]["original"])
        self.assertEqual(self.before.replace(b"11", b"10"), self.path.read_bytes())
        self.assertEqual(["unity_developer", "unity_reviewer", "unity_reviewer", "unity_tester"], self.calls)
        self.assertEqual(result, json.loads((Path(result["directory"]) / "result.json").read_text(encoding="utf-8")))
        self.assertEqual(1, self.loop.scan()["pendingCount"])

    @unittest.skipUnless(shutil.which("dotnet"), "optional C# integration test requires a .NET SDK")
    def test_compile_and_execute_both_candidates(self):
        sdks = subprocess.check_output(["dotnet", "--list-sdks"], encoding="utf-8")
        majors = [int(s.split('.')[0]) for s in sdks.splitlines() if s and s[0].isdigit()]
        if not majors or max(majors) < 8:
            self.skipTest("requires .NET SDK 8+")
        self.verify.write_text('''import hashlib,json,os,subprocess,tempfile
from pathlib import Path
src = Path("Clamp.cs").read_bytes()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "Clamp.cs").write_bytes(src)
    (root / "Program.cs").write_text('System.Console.WriteLine($"{Clamp.Apply(12)} {Clamp.Apply(3)}");')
    (root / "NuGet.Config").write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    (root / "Probe.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
        '<OutputType>Exe</OutputType><TargetFramework>netSDK_MAJOR.0</TargetFramework></PropertyGroup></Project>')
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_CLI_HOME=tmp,
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1")
    subprocess.run(["dotnet", "build", "-o", "out"], cwd=root, env=env, check=True, capture_output=True)
    dll = root / "out/Probe.dll"
    observed = subprocess.check_output(["dotnet", str(dll)], cwd=root, env=env).decode().strip()
    original, adjacent = observed.split()
    print(json.dumps(dict(source_sha256=hashlib.sha256(src).hexdigest(),
        build=hashlib.sha256(dll.read_bytes()).hexdigest(), evidence=observed,
        original="PASS" if original=="10" else "FAIL", adjacent="PASS" if adjacent=="3" else "FAIL")))
'''.replace("SDK_MAJOR", str(max(majors))), encoding="utf-8")
        result = self.fix(self.fix()["approval"])
        self.assertEqual("locally_verified", result["state"])
        self.assertEqual("11 3", result["baseline"]["evidence"])
        self.assertEqual("10 3", result["candidate"]["evidence"])

    def test_verifier_change_invalidates_approval(self):
        plan = self.fix()
        self.verify.write_text("raise AssertionError()", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "approval"):
            self.fix(plan["approval"])
        self.assertEqual(self.before, self.path.read_bytes())

    def test_dirty_workspace_blocks_even_proposal(self):
        (self.repo / "other").touch()
        with self.assertRaisesRegex(ValueError, "working tree"):
            self.fix()
        self.assertFalse(self.calls)

    def test_reviewer_rejection_bounded(self):
        self.verdict["verdict"] = "revise"
        self.assertEqual("needs_revision", self.fix()["state"])
        self.assertEqual(4, len(self.calls))
        self.assertEqual(self.before, self.path.read_bytes())

    def test_no_baseline_failure_no_write_or_replay(self):
        self.verify.write_text(DRIVER.replace("==10", "==11"), encoding="utf-8")
        token = self.fix()["approval"]
        self.assertEqual("baseline_inconclusive", self.fix(token)["state"])
        self.assertEqual(self.before, self.path.read_bytes())
        with self.assertRaises(FileExistsError):
            self.fix(token)

    def test_reused_build_is_not_accepted(self):
        self.verify.write_text(DRIVER.replace('"fixture-"+sha', '"old-build"'), encoding="utf-8")
        result = self.fix(self.fix()["approval"])
        self.assertEqual("build_identity_unverified", result["state"])
        self.assertNotIn("unity_tester", self.calls)

    def test_candidate_drift_during_review(self):
        approval = self.fix()["approval"]
        def drift(*args, roles):
            self.path.write_bytes(b"external edit")
            return self.verdict, list(roles)
        with patch.object(repair.worker, "invoke", drift), self.assertRaisesRegex(ValueError, "candidate"):
            self.fix(approval)
        self.assertEqual(b"external edit", self.path.read_bytes())

    def test_untrusted_verifier_result_never_passes(self):
        self.verify.write_text(DRIVER.replace("source_sha256=sha", "source_sha256='other'"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "mismatched"):
            self.fix(self.fix()["approval"])
        self.assertEqual(self.before, self.path.read_bytes())

    def test_wrong_fix_never_passes(self):
        self.plan["edits"][0]["new"] = "limit = 9"
        result = self.fix(self.fix()["approval"])
        self.assertEqual("regression_failed", result["state"])
        self.assertNotIn("unity_tester", self.calls)

    def test_returned_issue_does_not_inherit_approval(self):
        token = self.fix()["approval"]
        self.rows[0]["revertTimes"] = 1
        with self.assertRaises(FileNotFoundError):
            self.fix(token)
        self.assertEqual(self.before, self.path.read_bytes())

    def test_ambiguous_edits_and_paths_blocked(self):
        self.plan["edits"][0]["old"] = " "
        with self.assertRaises(ValueError):
            self.fix()
        with self.assertRaises(ValueError):
            repair.target(self.loop.root, "jnunity", "../Clamp.cs", self.verify)
