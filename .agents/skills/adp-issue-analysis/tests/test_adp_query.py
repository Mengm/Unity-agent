"""Offline CLI and transport tests. No real workflow credentials or network."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/adp_query.py"
SPEC = importlib.util.spec_from_file_location("adp_query", SCRIPT)
adp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adp)

UI = "https://workflow.jn.bytedance.net/adp/projects/t3/apps"
BUILD = "https://workflow.jn.bytedance.net/alfred/projects/t3/jobs/t3/pc/-/builds/42"
BASE = "/adp/v1/open-api/projects/apps"


class Credentials(unittest.TestCase):
    def test_skill_credential_file(self):
        helper = SCRIPT.parents[2] / "jnpm-cli/scripts/workflow_tokens.py"
        with tempfile.TemporaryDirectory() as folder:
            skills = Path(folder) / "skills"
            script = skills / "adp-issue-analysis/scripts/adp_query.py"
            script.parent.mkdir(parents=True)
            shutil.copyfile(SCRIPT, script)
            helper_copy = skills / "jnpm-cli/scripts/workflow_tokens.py"
            helper_copy.parent.mkdir(parents=True)
            shutil.copyfile(helper, helper_copy)
            (skills / "download-install-apk").mkdir()
            spec = importlib.util.spec_from_file_location("adp_query_fixture", script)
            fixture = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fixture)
            with self.assertRaises(fixture.Failure) as failure:
                fixture.token()
            self.assertEqual(failure.exception.status, "permission_denied")
            runpy.run_path(str(helper_copy))["save"]({"adp": "fixture-adp", "jnpm": "fixture-jnpm"})
            self.assertEqual(fixture.token(), "fixture-adp")
            record = skills / "download-install-apk/adp.credential.json"
            self.assertEqual(json.loads(record.read_text(encoding="utf-8"))["token"], "fixture-adp")


def app(number, version="0.0.40", package="0.0.36", hotfix=2):
    return dict(id=number, platformName="Windows", projectKey="t3", appVersion=version,
                packageVersion=package, hotfixVersion=hotfix, buildMetadata=str(100 + number),
                files=[dict(id=2, fullName="client.zip", size=32, url="https://private/file?secret"),
                       dict(id=3, fullName="deleted.zip", isDeleted=True)])


def query(version="0.0.40", package="0.0.36", hotfix=2):
    return ["search", "--platform", "Windows", "--app-version", version, "--package-version",
            package, "--hotfix-version", str(hotfix)]


class OfflineADP(unittest.TestCase):
    def setUp(self):
        self.token = self.enterContext(patch.object(adp, "token", return_value="fixture-secret"))
        self.connect = self.enterContext(patch.object(adp, "HTTPSConnection"))
        self.http = self.connect.return_value
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no execution")))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("no network")))

    def cli(self, argv, *responses, code=0):
        def response(data):
            status, body = 200, dict(errorCode=0, payload=data)
            if isinstance(data, tuple):
                status, body = data
            stream = io.BytesIO(json.dumps(body).encode())
            stream.status = status
            return stream

        self.http.reset_mock()
        self.http.getresponse.side_effect = [response(data) for data in responses]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(adp.main(argv), code)
        self.assertNotIn("secret", output.getvalue())
        self.assertNotIn("private", output.getvalue())
        self.assertEqual(self.http.request.call_count, len(responses))
        self.paths = []
        for call in self.connect.call_args_list:
            self.assertEqual(call.args, ("api.jn.bytedance.net",))
        for call in self.http.request.call_args_list:
            self.assertEqual(call.args[0], "GET")
            self.assertEqual(call.kwargs["headers"], {"PRIVATE-TOKEN": "fixture-secret"})
            self.assertRegex(call.args[1], "^" + BASE + r"(?:/\d+|\?offset=\d+&limit=\d+)$")
            self.paths.append(call.args[1])
        return json.loads(output.getvalue())

    def test_detail_and_files(self):
        detail = self.cli(["detail", "--app-id", "12"], app(12))["candidate"]
        self.assertEqual(self.paths, [BASE + "/12"])
        self.assertEqual(detail["app_id"], 12)
        self.assertEqual(detail["files"], [dict(id="2", full_name="client.zip", size="32")])
        files = self.cli(["files", "--url", UI + "/12"], app(12))
        self.assertEqual(files["files"], detail["files"])
        self.assertEqual(self.paths, [BASE + "/12"])

    def test_auxiliary_zips_cannot_stand_in_for_the_pc_package(self):
        name = "t3_publication_cn_demo_v0.0.40.101_default.zip"
        record = dict(app(1), majorVersion=0, minorVersion=0, patchVersion=40,
                      files=[dict(fullName=name, isDeleted=True), dict(fullName="missing_configs.zip")])
        result = self.cli(query(), dict(items=[dict(id=1)]), record)
        self.assertEqual(result["match_status"], "partial")
        entry, = result["candidates"]
        self.assertEqual(entry["pc_packages"], {"active": [], "deleted": [name]})
        self.assertIn("pc_package", entry["unverified_fields"])
        record["files"][0]["isDeleted"] = False
        result = self.cli(["files", "--app-id", "1"], record)
        self.assertEqual(result["pc_packages"], {"active": [name], "deleted": []})

    def test_only_supported_urls_and_options(self):
        for argv in (["search", "--url", UI + "/1"], ["detail", "--url", UI + "?query=1"],
                     ["search", "--url", UI + "?query=a&query=b"], ["search", "--url", UI + "?query=x&token=y"],
                     ["search", "--url", UI.replace("workflow.", "other.") + "?query=x"],
                     ["search", "--url", UI.replace("https:", "http:") + "?query=x"],
                     ["search", "--url", UI + "?query=x#y"], ["search", "--query", UI],
                     ["search", "--query", "x", "--max-pages", "11"], ["search"],
                     ["files", "--app-id", "0"], ["detail", "--app-id", "1/2"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                adp.main(argv)
        self.token.assert_not_called()
        self.connect.assert_not_called()

    def test_query_is_not_an_id_and_no_automatic_selection(self):
        result = self.cli(["search", "--url", UI + "?page=1&query=123", "--platform-id", "1"],
                          dict(items=[dict(id=2), dict(id=1), dict(id=123)]),
                          dict(app(2), buildMetadata="1232"), dict(app(1), buildMetadata="1231"), app(123))
        self.assertEqual(self.paths[0], BASE + "?offset=0&limit=10")
        self.assertEqual(result["match_status"], "ambiguous")
        self.assertEqual([x["build_metadata"] for x in result["candidates"]], ["1232", "1231"])
        result = self.cli(["search", "--url", UI + "?query=client%2Ezip"], dict(items=[dict(id=1)]), app(1))
        self.assertEqual(result["match_status"], "partial")

    def test_nested_openapi_metadata_and_deleted_history(self):
        record = dict(id=9, project={"name": "t3"}, platform=dict(id=1, name="StandaloneWindows64", fullName="Windows"),
                      majorVersion=0, minorVersion=0, patchVersion=41, buildMetadata="501",
                      customAttributes=[dict(name="stream_changelist_id", values=[502]),
                                        dict(name="stream_unity_changelist_id", values=[450]),
                                        dict(name="stream_res_changelist_id", values=[480])])
        page = dict(total=30, items=[dict(id=7, project={"name": "other"}),
                                     dict(id=8, project={"name": "t3"}, platform={"id": 2, "name": "Android"}),
                                     record])
        result = self.cli(["search", "--query", "501", "--platform", "WindowsPlayer", "--platform-id", "1",
                           "--page", "3", "--page-size", "3", "--max-pages", "1"], page,
                          dict(record, files=[dict(fullName="old.zip", isDeleted=True)]))
        self.assertEqual(self.paths, [BASE + "?offset=6&limit=3", BASE + "/9"])
        entry, = result["candidates"]
        self.assertEqual(entry["platform"], "Windows")
        self.assertEqual(entry["adp_version"], "0.0.41")
        self.assertEqual([entry[k] for k in ("project_cl", "unity_cl", "resource_cl")], ["502", "450", "480"])
        self.assertEqual(entry["files"], [])
        self.assertEqual(entry["deleted_packages"], ["old.zip"])
        self.assertEqual(entry["unverified_fields"], ["files"])
        self.assertEqual(result["coverage"]["rows_read"], 3)
        self.assertEqual(result["coverage"]["total_rows"], 30)
        self.assertEqual(result["match_status"], "partial")
        self.cli(["detail", "--app-id", "9"], dict(record, projectKey="other"), code=1)

    def test_separate_incident_versions_and_build_reference(self):
        for version, package, hotfix in [("0.0.40", "0.0.36", 2), ("0.0.46", "0.0.42", 0)]:
            with self.subTest(version=version):
                meta = dict(id=1, customAttributes=[dict(name="alfred_build_url", values=[
                    BUILD + "?token=secret", "https://private/secret"])])
                result = self.cli(query(version, package, hotfix), dict(items=[meta]),
                                  app(1, version, package, hotfix))
                self.assertEqual(result["match_status"], "exact")
                entry, = result["candidates"]
                self.assertEqual(entry["hotfix_version"], str(hotfix))
                self.assertEqual(entry["alfred_build_url"], BUILD)
                self.assertEqual(entry["alfred_identity"], {"job_path": "/t3/pc", "build_id": "42"})
                self.assertEqual(set(entry["matched_fields"]),
                                 {"project", "platform", "app_version", "package_version", "hotfix_version"})

    def test_unknown_versions_and_missing_files(self):
        record = dict(id=1, projectKey="t3", platform="Windows", majorVersion=0, minorVersion=0,
                      patchVersion=40, buildMetadata=2)
        result = self.cli(query(), dict(items=[record]), dict(id=1))
        self.assertEqual(result["match_status"], "partial")
        entry, = result["candidates"]
        self.assertIsNone(entry["hotfix_version"])
        self.assertEqual(entry["adp_version"], "0.0.40")
        self.assertTrue(entry["adp_version_matches_hint"])
        self.assertEqual(set(entry["unverified_fields"]), {"app_version", "package_version", "hotfix_version", "files"})
        self.assertFalse(self.cli(["files", "--app-id", "1"], dict(id=1))["files_reported"])

    def test_adp_http_200_auth_failure(self):
        for command in (query(), ["detail", "--app-id", "1"]):
            result = self.cli(command, (200, dict(errorCode=2005, errorMessage="secret")), code=1)
            self.assertEqual(result["status"], "permission_denied")

    def test_base_package_and_runtime_versions_are_independent(self):
        for current, base, hotfix in (("0.0.40", "0.0.36", 2), ("0.0.46", "0.0.42", 0)):
            record = dict(id=1, projectKey="t3", platform="Windows", majorVersion=0, minorVersion=0,
                          patchVersion=int(base.split(".")[-1]))
            detail = dict(id=1, files=[dict(fullName="client.zip")])
            result = self.cli(query(current, base, hotfix), dict(items=[record]), detail)
            entry, = result["candidates"]
            self.assertEqual(result["match_status"], "partial")
            self.assertFalse(entry["adp_version_matches_hint"])
            self.assertTrue(entry["adp_version_matches_package_hint"])
            self.assertEqual(entry["unverified_fields"], ["app_version", "package_version", "hotfix_version"])
            self.assertIsNone(entry["hotfix_version"])
            result = self.cli(["search", "--adp-version", base], dict(items=[record]), detail)
            self.assertEqual(result["match_status"], "partial")
            self.assertIn("adp_version", result["candidates"][0]["matched_fields"])
            result = self.cli(["search", "--adp-version", current], dict(items=[record]), detail)
            self.assertEqual(result["match_status"], "not_found")

    def test_alfred_jobs_without_project_prefix(self):
        short = BUILD.replace("/projects/t3", "")
        detail = dict(app(1), alfred_build_url=short + "?tab=artifacts")
        item = self.cli(["detail", "--app-id", "1"], detail)["candidate"]
        self.assertEqual(item["alfred_identity"], {"job_path": "/t3/pc", "build_id": "42"})
        self.assertEqual(item["alfred_build_url"], short)
        for invalid in [short.replace("/t3/", "/other/"), short.replace("/pc/", "/../"),
                        short.replace("/pc/", "/%2e%2e/")]:
            self.assertIsNone(adp.alfred_identity([invalid]))
        result = self.cli(query(), dict(items=[dict(id=1, alfred_build_url=BUILD.replace("42", "43"))]), detail)
        self.assertIsNone(result["candidates"][0]["alfred_identity"])
        self.assertEqual(result["match_status"], "partial")

    def test_disagreement_and_filename(self):
        result = self.cli(query() + ["--file-name", "client.zip"], dict(items=[dict(id=1, buildMetadata="99")]), app(1))
        self.assertEqual(result["match_status"], "partial")
        self.assertIn("build_metadata", result["candidates"][0]["conflicting_fields"])
        self.assertIn("file_name", result["candidates"][0]["matched_fields"])
        for extra in [["--file-name", "deleted.zip"], ["--build-metadata", "11"]]:
            result = self.cli(query() + extra, dict(items=[dict(id=1)]), app(1))
            self.assertEqual(result["match_status"], "not_found")

    def test_project_boundaries(self):
        outside = dict(app(1), projectKey="other")
        result = self.cli(query(), dict(items=[outside]))
        self.assertEqual(result["coverage"]["other_projects_skipped"], 1)
        self.assertEqual(len(self.paths), 1)
        for command in ("detail", "files"):
            result = self.cli([command, "--app-id", "1"], outside, code=1)
            self.assertNotIn("client.zip", str(result))
        result = self.cli(query(), dict(items=[dict(id=1, projectKey="t3")]), outside, code=1)
        self.assertEqual(result["status"], "tool_error")

    def test_file_flags_and_missing_zip(self):
        for flag in ("false", "0", 0, False):
            detail = app(1)
            detail["files"][0]["isDeleted"] = flag
            result = self.cli(query() + ["--file-name", "client.zip"], dict(items=[dict(id=1)]), detail)
            self.assertEqual(result["match_status"], "exact")
        detail["files"][0]["isDeleted"] = "unknown"
        self.assertEqual(self.cli(["files", "--app-id", "1"], detail, code=1)["status"], "tool_error")
        detail["files"] = [dict(fullName="build.log")]
        result = self.cli(query(), dict(items=[dict(id=1)]), detail)
        self.assertEqual(result["match_status"], "partial")
        self.assertIn("files", result["candidates"][0]["unverified_fields"])

    def test_inconsistent_pagination(self):
        argv = query() + ["--page-size", "1"]
        first = dict(items=[dict(id=1)], total=3)
        for second in [dict(items=[]), dict(items=[], total=1), first]:
            result = self.cli(argv, first, app(1), second, code=1)
            self.assertEqual(result["status"], "tool_error")
            self.assertFalse(result["coverage"]["complete"])
        self.cli(argv, dict(items=[dict(id=1)], total=0), code=1)
        self.cli(argv, dict(items=[dict(id=1)]), app(1), dict(items=[], total=0), code=1)

    def test_pagination_and_incomplete_scope(self):
        argv = query() + ["--page-size", "1"]
        first = dict(items=[dict(id=2)], total=2)
        second = dict(items=[dict(id=3)], total=2)
        result = self.cli(argv, first, app(2, hotfix=0), second, app(3))
        self.assertEqual(result["match_status"], "exact")
        self.assertEqual(result["coverage"]["pages_read"], 2)
        self.assertEqual(result["candidates"][0]["app_id"], 3)
        self.assertIn("offset=1&limit=1", self.paths[2])
        result = self.cli(argv + ["--max-pages", "1"], first, app(2, hotfix=0))
        self.assertEqual(result["match_status"], "incomplete")
        self.assertEqual(result["coverage"]["stop"], "page_limit")
        self.assertFalse(result["coverage"]["complete"])
        result = self.cli(argv + ["--page", "2"], second, app(3))
        self.assertEqual(result["match_status"], "partial")
        self.assertEqual(self.cli(query(), dict(items=[]))["match_status"], "not_found")

    def test_failures_are_not_empty_results(self):
        for status, response in [
            ("permission_denied", (401, {})), ("permission_denied", (403, {})),
            ("permission_denied", (200, dict(errorCode=403))),
            ("unsupported", (404, {})), ("tool_error", (500, {})), ("tool_error", (302, {})),
            ("tool_error", (200, dict(errorCode=42, message="secret", payload=dict(items=[])))),
            ("tool_error", (200, dict(payload={}))), ("tool_error", dict(items=[dict(id="bad")])),
            ("tool_error", dict(items=[], total=12)), ("tool_error", dict(items="bad")),
        ]:
            with self.subTest(status=status, response=response):
                result = self.cli(query(), response, code=1)
                self.assertFalse(result["ok"])
                self.assertEqual(result["status"], status)
                self.assertNotIn("candidates", result)
        self.assertEqual(self.cli(["detail", "--app-id", "1"], app(2), code=1)["status"], "tool_error")
        self.token.side_effect = adp.Failure("permission_denied", "unavailable")
        self.assertEqual(self.cli(query(), code=1)["status"], "permission_denied")


if __name__ == "__main__":
    unittest.main()
