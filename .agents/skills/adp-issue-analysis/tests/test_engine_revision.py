"""Offline engine trace tests with synthetic ADP, Alfred and P4 records."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/trace_engine_revision.py"
SPEC = importlib.util.spec_from_file_location("trace_engine_revision", SCRIPT)
trace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trace)
SHA = "1" * 40
OTHER = "2" * 40


def change(cl, os="windows", revision=SHA):
    desc = (f"#misc unity build by jenkins. git branch:release, git revision:{revision}, "
            f"Build: jenkins-jne-unity_build-{os}_2022-8")
    return dict(change=cl, desc=desc)


class Trace(unittest.TestCase):
    def setUp(self):
        self.target = "StandaloneWindows64"
        self.app = dict(app_id=1, project="t3", platform_name=self.target, branch="stable", adp_version="1.2.3",
                        project_cl="100", unity_cl="90", conflicting_fields=[],
                        alfred_identity=dict(job_path="/t3/pkg/" + self.target, build_id="7"))
        self.params = {"buildInfo-engineBranchName": "", "buildInfo-realBranchKey": "stable"}
        self.tags = ["/adp/projects/t3/apps/1", "P4版本: 100"]
        self.logs = {"5": r"p4.exe sync workspace\p4\...@100", "6": r"workspace\p4\unity\WindowsEditor\Unity.exe",
                     "21": f"checkout {OTHER}\nGIT_REVISION={SHA}", "38": f"git revision:{SHA}"}
        self.host = "windows"
        self.history = [change("90", "mac", OTHER), change("80")]
        self.root = "//UnityBuild/release/"
        self.files = [dict(depotFile=self.root + trace.EDITORS["windows"], change="80"),
                      dict(depotFile=self.root + trace.TARGETS[self.target][1].replace("*", "dev"), change="80")]
        self.enterContext(patch.object(trace.adp_query, "execute", return_value=dict(ok=True, candidate=self.app)))
        self.enterContext(patch.object(trace, "alfred", side_effect=self.alfred))
        self.depot = self.enterContext(patch.object(trace, "p4", side_effect=self.p4))

    def alfred(self, path):
        if path.endswith("/raw-log"):
            return self.logs[path.split("/")[-2]]
        if path.endswith("/builds/7"):
            job, number = self.app["alfred_identity"]["job_path"], "7"
            nodes = {"更新P4": 5, "Unity打包": 6}
        else:
            job, number = "/jne/unity_build/" + self.host + "_2022", "8"
            nodes = {"更新unitysrc": 21, "提交P4 workspace": 38}
        stages = [dict(id=i, text=name, status="SUCCESS") for name, i in nodes.items()]
        data = dict(__STAGES__=stages, __TAGS__=self.tags, __PARAMETERS__=self.params)
        return json.dumps(dict(payload=dict(job=dict(name=job), buildId=number, status="SUCCEEDED", payload=data)))

    def p4(self, command, *args):
        if command == "stream":
            self.assertEqual(args, ("-o", "//T3/stable@100"))
            return [dict(Stream="//T3/stable", Paths1="import unity/... //UnityBuild/release/...")]
        if command == "files":
            return self.files
        self.assertEqual(command, "changes")
        if args[-1].endswith("@=80"):
            return [change("80")]
        return self.history

    def check_blocked(self):
        row = trace.trace(1)
        self.assertEqual(row["status"], "ambiguous", row)
        self.assertNotIn("git_revision", row)

    def test_mac_head_different_sha(self):
        row = trace.trace(1)
        self.assertEqual(row["status"], "verified")
        self.assertEqual(row["git_revision"], SHA)
        self.assertFalse(row["stream_history"][0]["same_revision"])
        self.assertEqual(row["stage_nodes"]["更新unitysrc"], 21)
        self.assertEqual(row["snapshot_cl"], "100")

    def test_release_writable_import_still_rejects_pins_and_overlays(self):
        spec = dict(Stream="//T3/release", Paths1="import+ unity/... //UnityBuild/T3-release/...")
        self.depot.side_effect = None
        self.depot.return_value = [spec]
        self.assertEqual(trace.historical_stream("release", "100"), "T3-release")
        self.depot.assert_called_once_with("stream", "-o", "//T3/release@100")
        for extra in (dict(Paths1=spec["Paths1"] + "@90"), dict(Paths2="exclude unity/WindowsEditor/...")):
            self.depot.return_value = [dict(spec, **extra)]
            with self.assertRaises(trace.adp_query.Failure):
                trace.historical_stream("release", "100")

    def test_intervening_change_queries_exact_file_cl(self):
        self.history[1] = dict(change="89", desc="misc")
        self.assertEqual(trace.trace(1)["git_revision"], SHA)
        self.assertEqual(self.depot.call_args.args[-1], self.root + "...@=80")

    def test_follow_copy_from_preserves_binary_identity(self):
        self.history[1]["desc"] = "copied release"

        def layer(stream, cl, source=None):
            rows = []
            for f in self.files:
                path = f["depotFile"][len(self.root):]
                row = dict(depotFile="//UnityBuild/" + stream + "/" + path, digest0=path,
                           change0=cl, rev0="3", desc0="copied" if source else change(cl)["desc"])
                row["how0,0"] = "copy into"
                if source:
                    row.update({"how0,1": "copy from", "file0,1": "//UnityBuild/" + source + "/" + path,
                                "erev0,1": "#3"})
                rows.append(row)
            return rows

        release, stage, original = layer("release", "80", "stage"), layer("stage", "70", "test"), layer("test", "60")
        def replay():
            self.depot.side_effect = [self.p4("stream", "-o", "//T3/stable@100"), self.files,
                                      self.history, release, stage, original]
            return trace.trace(1)

        row = replay()
        self.assertEqual(row["status"], "verified")
        self.assertEqual((row["platform_cl"], row["upload_cl"]), ("80", "60"))
        self.assertEqual([h["cl"] for h in row["file_history"]], ["80", "70", "60"])
        original[-1]["digest0"] = "modified"
        self.assertNotIn("git_revision", replay())
        stage[0]["how0,1"] = "merge from"
        self.assertEqual(replay()["status"], "ambiguous")

    def test_override_uses_engine_snapshot(self):
        self.params["buildInfo-engineBranchName"] = "release"
        self.logs["5"] += r" //UnityBuild/release\n p4 sync workspace\UnityBuild\...@90"
        self.logs["6"] = r"workspace\p4\..\UnityBuild\WindowsEditor\Unity.exe"
        self.assertEqual(trace.trace(1)["status"], "verified")
        self.assertEqual(self.depot.call_args_list[0].args[2], self.root + "WindowsEditor/Unity.exe@90")
        self.logs["5"] = self.logs["5"].replace("@90", "@89")
        self.check_blocked()

    def test_mixed_variants(self):
        self.files.append(dict(depotFile=self.files[-1]["depotFile"].replace("_dev/", "_release/"), change="75"))
        self.check_blocked()

    def test_mismatched_editor(self):
        self.files[0]["change"] = "70"
        self.check_blocked()

    def test_foreign_app_or_cl(self):
        self.tags.append("/adp/projects/t3/apps/10")
        self.check_blocked()
        self.depot.assert_not_called()

    def test_conflicting_log(self):
        self.logs["38"] += "\ngit revision:" + OTHER
        self.check_blocked()

    def test_pipeline_revision_is_not_engine_evidence(self):
        self.logs["21"] = f"PIPELINE_GIT_REVISION={SHA}"
        self.check_blocked()

    def test_expired_logs(self):
        self.logs = dict.fromkeys(self.logs)
        row = trace.trace(1)
        self.assertEqual(row["git_revision"], SHA)
        self.assertEqual(row["status"], "p4_only")
        self.assertEqual(len(row["missing_logs"]), 4)

    def test_target_specific_files_and_upload_job(self):
        for target, host in (("Android", "windows"), ("iOS", "mac"), ("StandaloneOSX", "mac"),
                             ("StandaloneLinux64", "linux")):
            with self.subTest(platform=target):
                self.host = host
                self.app.update(platform_name=target)
                self.app["alfred_identity"]["job_path"] = "/t3/pkg/" + target
                self.history = [change("90", host), change("80", "mac")]
                self.logs["6"] = "/p4/unity/" + trace.EDITORS[host]
                self.files = [dict(depotFile=self.root + f.replace("*", "test"), change="90")
                              for f in (trace.EDITORS[host], trace.TARGETS[target][1])]
                self.assertEqual(trace.trace(1)["status"], "verified")

    def test_batch_isolates_failure(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), patch.object(trace.adp_query, "execute", side_effect=[
            dict(ok=False, status="permission_denied", error="ADP access denied"), dict(ok=True, candidate=self.app)
        ]):
            self.assertEqual(trace.main(["--app-id", "2", "1"]), 1)
        self.assertEqual([r["status"] for r in json.loads(output.getvalue())], ["permission_denied", "verified"])


class Transport(unittest.TestCase):
    def test_only_stage_404_is_optional(self):
        response = subprocess.CompletedProcess([], 1, "", "HTTP 404")
        with patch.object(trace, "run", return_value=response):
            self.assertIsNone(trace.alfred("/nodes/1/raw-log"))
            with self.assertRaises(trace.adp_query.Failure):
                trace.alfred("/builds/1")
            response.stderr = "HTTP 403"
            with self.assertRaises(trace.adp_query.Failure) as denied:
                trace.alfred("/nodes/1/raw-log")
            self.assertEqual(denied.exception.status, "permission_denied")


if __name__ == "__main__":
    unittest.main()
