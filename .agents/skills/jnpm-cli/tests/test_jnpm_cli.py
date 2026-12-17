from __future__ import annotations

import contextlib
import functools
import importlib.util
import inspect
import io
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = ROOT / "scripts" / "jnpm_cli.py"


def load_cli():
    spec = importlib.util.spec_from_file_location("jnpm_cli_under_test", CLI_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def required_args(func):
    values = {
        "issue_id": 1,
        "group_id": 1,
        "reminder_type": "bug_need_test",
        "username": "test-user",
        "start_time": "2026-01-01 00:00:00",
        "end_time": "2026-01-02 00:00:00",
        "version_name": "<< 当前版本 >>",
    }
    result = {}
    for name, param in inspect.signature(func).parameters.items():
        if param.default is inspect.Parameter.empty:
            result[name] = values[name]
    return result


class JnpmCliContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cli = load_cli()

    def run_cli(self, *args, stdin=None):
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(CLI_PATH), *args],
            cwd=ROOT,
            input=stdin,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_registry_has_33_explicit_commands(self):
        self.assertEqual(33, len(self.cli.PUBLIC_TOOL_FUNCTIONS))
        self.assertEqual(6, len(self.cli.WRITE_TOOL_NAMES))
        for name in self.cli.PUBLIC_TOOL_FUNCTIONS:
            schema = self.cli._tool_schema(name)
            self.assertEqual(name, schema["name"])
            self.assertFalse(schema["inputSchema"]["additionalProperties"])

    def test_every_read_command_dispatches_through_allowlist(self):
        originals = dict(self.cli.PUBLIC_TOOL_FUNCTIONS)
        try:
            for name in self.cli.READ_TOOLS:
                original = originals[name]

                @functools.wraps(original)
                def fake(**_kwargs):
                    return json.dumps({"tool": name}, ensure_ascii=False)

                self.cli.PUBLIC_TOOL_FUNCTIONS[name] = fake
                result = self.cli._call_tool(name, required_args(original), False, False)
                self.assertEqual(name, result["tool"])
        finally:
            self.cli.PUBLIC_TOOL_FUNCTIONS.clear()
            self.cli.PUBLIC_TOOL_FUNCTIONS.update(originals)

    def call_comments(self, payload, **params):
        args = json.dumps({"issue_id": 123, **params})
        stdout = io.StringIO()
        with mock.patch.object(self.cli, "_jnpm_request", return_value=payload) as request, mock.patch.object(
            sys, "argv", ["jnpm.py", "call", "getIssueComments", "--args-json", args]
        ), contextlib.redirect_stdout(stdout):
            code = self.cli.main()
        return code, json.loads(stdout.getvalue()), request

    def test_comments_page_locally_without_repeating_the_first_page(self):
        rows = [{"id": i} for i in (8, 3, 9, 2)]
        for page, size, expected in [(1, 2, rows[:2]), (2, 2, rows[2:]), (3, 2, []), (2, 3, rows[3:])]:
            with self.subTest(page=page, size=size):
                code, result, request = self.call_comments(rows, page=page, page_size=size)
                self.assertEqual(0, code)
                self.assertEqual({"ok": True, "data": expected, "total": 4}, result)
                request.assert_called_once_with(
                    "GET", "v1/open-api/projects/issues/123/comments",
                    params={"projectId": self.cli.JNPM_PROJECT_ID},
                )

    def test_comments_default_page_and_empty_list(self):
        for count in (0, 4, 21):
            rows = [{"id": i} for i in range(count)]
            code, result, _ = self.call_comments(rows)
            self.assertEqual(0, code)
            self.assertEqual({"ok": True, "data": rows[:20], "total": count}, result)

    def test_comments_invalid_page_does_not_query_jnpm(self):
        for key in ("page", "page_size"):
            for value in (0, -1, True):
                code, result, request = self.call_comments([], **{key: value})
                self.assertEqual(2, code)
                self.assertEqual("ARGUMENT_ERROR", result["error"]["code"])
                request.assert_not_called()

    def test_comments_api_error_or_unexpected_shape_is_not_an_empty_page(self):
        for payload in ({"error": "denied", "status": "error"}, None, {"total": 4}, [None]):
            code, result, _ = self.call_comments(payload)
            self.assertEqual(5, code)
            self.assertFalse(result["ok"])

    def test_every_write_command_has_non_mutating_dry_run(self):
        payloads = {
            "relateIssues": {"source_issue_id": 1, "target_issue_id": 2},
            "uploadAttachment": {"file_path": str(Path(__file__).resolve())},
            "addIssueComment": {"issue_id": 1, "content": "CLI dry-run"},
            "updateIssue": {"issue_id": 1, "title": "CLI dry-run"},
            "batchUpdateIssues": {"ids": [1, 2], "state_id": 1},
            "createIssue": {
                "title": "CLI dry-run",
                "description": "<p>dry-run</p>",
                "priority_id": 1,
                "assignee_id": 1,
                "estimate_time": 1.0,
            },
        }
        for name, args in payloads.items():
            result = self.cli._call_tool(name, args, False, False)
            self.assertTrue(result.get("dryRun") or result.get("dry_run"), name)

    def test_create_issue_forwards_estimate_time_to_safe_write_body(self):
        payload = {
            "title": "estimate-time",
            "description": "dry-run",
            "priority_id": 2,
            "assignee_id": 7416,
            "project_id": 5029,
            "creator_id": 6007,
            "estimate_time": 1.0,
        }
        with mock.patch.object(self.cli.jnpm_safe_write, "get_token", return_value="token"), mock.patch.object(
            self.cli.jnpm_safe_write, "resolve_version_id", return_value=3926
        ):
            result = self.cli.jnpm_safe_write.operation_create(
                payload, dry_run=True, allow_suspicious=False
            )
        self.assertIn("estimateTime", result["fields"])

    def test_update_issue_accepts_verifier_custom_attribute(self):
        payload = {
            "issue_id": 824670,
            "project_id": 5029,
            "custom_attributes": [
                {"name": "verifier", "values": [{"id": 7081}]},
            ],
        }
        result = self.cli.jnpm_safe_write.operation_update(
            payload, dry_run=True, allow_suspicious=False
        )
        self.assertIn("customAttributes", result["fields"])

    def test_unknown_tool_and_wrong_type_are_exit_2_json(self):
        unknown = self.run_cli("call", "notRegistered", "--args-json", "{}")
        self.assertEqual(2, unknown.returncode)
        self.assertEqual("ARGUMENT_ERROR", json.loads(unknown.stdout)["error"]["code"])

        wrong_type = self.run_cli(
            "call", "getIssue", "--args-json", '{"issue_id":"824388"}'
        )
        self.assertEqual(2, wrong_type.returncode)
        self.assertEqual("ARGUMENT_ERROR", json.loads(wrong_type.stdout)["error"]["code"])

    def test_stdin_and_args_file_are_supported(self):
        via_stdin = self.run_cli(
            "call", "updateIssue", "--stdin", stdin='{"issue_id":1,"title":"dry-run"}'
        )
        self.assertEqual(0, via_stdin.returncode)
        self.assertTrue(json.loads(via_stdin.stdout)["data"]["dry_run"])

        args_file = Path(__file__).with_name("temp_args.json")
        try:
            args_file.write_text('{"issue_id":1,"title":"dry-run"}\n', encoding="utf-8", newline="\n")
            via_file = self.run_cli(
                "call", "updateIssue", "--args-file", str(args_file)
            )
            self.assertEqual(0, via_file.returncode)
            self.assertTrue(json.loads(via_file.stdout)["data"]["dry_run"])
        finally:
            args_file.unlink(missing_ok=True)

    def test_confirm_write_reaches_only_the_write_executor(self):
        with mock.patch.object(self.cli, "_execute_write", return_value={"verified": True}) as execute:
            result = self.cli._call_tool(
                "updateIssue", {"issue_id": 1, "title": "x"}, True, False
            )
        self.assertTrue(result["verified"])
        execute.assert_called_once()

    def test_non_idempotent_post_is_never_retried(self):
        error = self.cli.jnpm_safe_write.requests.ConnectionError("lost response")
        with mock.patch.object(
            self.cli.jnpm_safe_write.requests, "request", side_effect=error
        ) as request:
            with self.assertRaises(self.cli.jnpm_safe_write.JnpmSafeWriteError):
                self.cli.jnpm_safe_write.request_json(
                    "POST", "/v1/open-api/projects/issues", token="test-token", body={}
                )
        request.assert_called_once()

    def test_legacy_read_only_get_retries_transient_5xx(self):
        legacy_utils = self.cli._legacy_module().jnpm_utils
        responses = [types.SimpleNamespace(status_code=503), types.SimpleNamespace(status_code=200)]
        with mock.patch.object(
            legacy_utils.requests, "request", side_effect=responses
        ) as request, mock.patch.object(legacy_utils.time, "sleep"):
            response = legacy_utils._get_with_retry("https://example.invalid", {})
        self.assertEqual(200, response.status_code)
        self.assertEqual(2, request.call_count)

    def test_readback_verifies_all_requested_fields(self):
        expected = {
            "title": "x",
            "stateId": 7,
            "versionId": 3,
            "priorityId": 2,
            "assigneeId": 9,
            "attachmentIds": [10, 11],
            "customAttributes": [{"name": "ca_5003", "values": [{"id": 9}]}],
        }
        issue = {
            "title": "x",
            "state": {"id": 7},
            "version": {"id": 3},
            "priority": {"id": 2},
            "assignee": {"id": 9},
            "attachments": [{"id": 10}, {"id": 11}],
            "customAttributes": [{"name": "ca_5003", "values": [{"id": 9}]}],
        }
        verified = self.cli.jnpm_safe_write.verify_issue_fields(issue, expected)
        self.assertEqual(set(expected), set(verified))
        issue["assignee"] = {"id": 99}
        with self.assertRaises(self.cli.jnpm_safe_write.JnpmReadbackError):
            self.cli.jnpm_safe_write.verify_issue_fields(issue, expected)

    def test_readback_failure_maps_to_exit_6(self):
        error = self.cli.jnpm_safe_write.JnpmReadbackError("update read-back failed")
        with mock.patch.object(self.cli.jnpm_safe_write, "run_payload", side_effect=error):
            with self.assertRaises(self.cli.PartialFailure) as raised:
                self.cli._execute_write(
                    "updateIssue", {"issue_id": 1, "title": "x"}, False
                )
        self.assertEqual(6, self.cli._error_code(raised.exception)[0])

    def test_unknown_mutation_result_maps_to_exit_6(self):
        error = self.cli.jnpm_safe_write.JnpmMutationUnknownError("response lost")
        with mock.patch.object(self.cli.jnpm_safe_write, "run_payload", side_effect=error):
            with self.assertRaises(self.cli.PartialFailure) as raised:
                self.cli._execute_write(
                    "addIssueComment", {"issue_id": 1, "content": "x"}, False
                )
        self.assertEqual(6, self.cli._error_code(raised.exception)[0])

    def test_attachment_response_loss_maps_to_exit_6(self):
        error = self.cli.requests.ConnectionError("lost response")
        with mock.patch.object(self.cli.project_config, "get_jnpm_token", return_value="token"), mock.patch.object(
            self.cli.requests, "post", side_effect=error
        ):
            with self.assertRaises(self.cli.jnpm_safe_write.JnpmMutationUnknownError) as raised:
                self.cli._call_tool(
                    "uploadAttachment", {"file_path": str(Path(__file__).resolve())}, True, False
                )
        self.assertEqual(6, self.cli._error_code(raised.exception)[0])

        interrupted = self.cli.requests.exceptions.ChunkedEncodingError("response interrupted")
        with mock.patch.object(self.cli.project_config, "get_jnpm_token", return_value="token"), mock.patch.object(
            self.cli.requests, "post", side_effect=interrupted
        ):
            with self.assertRaises(self.cli.jnpm_safe_write.JnpmMutationUnknownError) as raised:
                self.cli._call_tool(
                    "uploadAttachment", {"file_path": str(Path(__file__).resolve())}, True, False
                )
        self.assertEqual(6, self.cli._error_code(raised.exception)[0])

    def test_user_custom_attribute_is_normalized_to_object_values(self):
        normalized = self.cli.jnpm_safe_write.normalize_custom_attributes(
            [
                {"name": "ca_5003", "values": [9, {"id": 10}]},
                {"name": "verifier", "values": [7081]},
                {"name": "ca_5191", "values": [6007]},
            ]
        )
        self.assertEqual([{"id": 9}, {"id": 10}], normalized[0]["values"])
        self.assertEqual([{"id": 7081}], normalized[1]["values"])
        self.assertEqual([{"id": 6007}], normalized[2]["values"])

    def test_special_version_id_is_resolved_before_write(self):
        versions = {
            "payload": {
                "versions": [
                    {"id": 1, "fullName": "2026-08-14版本", "estimateStartTime": 1, "estimateEndTime": 2},
                    {"id": 2, "fullName": "2026-08-21版本", "estimateStartTime": 1, "estimateEndTime": 2},
                    {"id": 3, "fullName": "2026-08-28版本", "estimateStartTime": 1, "estimateEndTime": 2},
                ]
            }
        }
        with mock.patch.object(
            self.cli.jnpm_safe_write, "request_json", return_value=versions
        ), mock.patch.object(
            self.cli.jnpm_safe_write.time, "strftime", return_value="2026-08-21版本"
        ):
            self.assertEqual(2, self.cli.jnpm_safe_write.resolve_version_id(-1, 5029, "token"))
            self.assertEqual(1, self.cli.jnpm_safe_write.resolve_version_id(-2, 5029, "token"))
            self.assertEqual(3, self.cli.jnpm_safe_write.resolve_version_id(-3, 5029, "token"))

    def test_lark_http_rejection_raises(self):
        lark = self.cli._legacy_module().task_overdue.lark_utils
        response = types.SimpleNamespace(status_code=500)
        with mock.patch.object(lark.common_config, "ROBOT_TOKEN", "configured"), mock.patch.object(
            lark.requests, "request", return_value=response
        ):
            with self.assertRaises(RuntimeError):
                lark.send_card("title", "content", ["user"])

    def test_empty_batch_is_argument_error(self):
        with self.assertRaises(self.cli.CliArgumentError) as raised:
            self.cli._call_tool(
                "batchUpdateIssues", {"ids": [], "state_id": 7}, True, False
            )
        self.assertEqual(2, self.cli._error_code(raised.exception)[0])
        self.assertEqual(
            1,
            self.cli._tool_schema("batchUpdateIssues")["inputSchema"]["properties"]["ids"]["minItems"],
        )

    def test_conditional_send_reports_partial_success(self):
        def send(_config, result):
            if "failed-user" in result:
                raise RuntimeError("provider rejected")

        legacy = types.SimpleNamespace(
            task_overdue=types.SimpleNamespace(
                REMIND_CONFIGS={"bug_need_test": {}},
                send_remind_cards=send,
            )
        )
        result = json.dumps({"sent-user": [["a"]], "failed-user": [["b"]]})
        with mock.patch.object(self.cli, "query_issues_overdue", return_value=result), mock.patch.object(
            self.cli, "_legacy_module", return_value=legacy
        ):
            with self.assertRaises(self.cli.PartialFailure) as raised:
                self.cli._execute_overdue_send(
                    {"reminder_type": "bug_need_test", "username": "", "send_msg": True}
                )
        self.assertEqual(["sent-user"], raised.exception.details["sentUsers"])
        self.assertEqual("failed-user", raised.exception.details["failed"][0]["username"])

    def test_missing_requests_and_help_still_emit_json(self):
        missing = subprocess.run(
            [
                sys.executable,
                "-S",
                "-X",
                "utf8",
                str(CLI_PATH),
                "call",
                "getIssue",
                "--args-json",
                '{"issue_id":824388}',
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(3, missing.returncode)
        self.assertEqual("AUTH_OR_CONFIG_ERROR", json.loads(missing.stdout)["error"]["code"])

        help_result = self.run_cli("--help")
        self.assertEqual(0, help_result.returncode)
        self.assertTrue(json.loads(help_result.stdout)["ok"])

    def test_recursive_children_status_tracks_failures(self):
        root = {"subIssues": [{"id": 2}], "total": 1}
        failure = {"status": "error", "error": "network"}
        with mock.patch.object(self.cli, "_require_project_id"), mock.patch.object(
            self.cli, "_fetch_sub_issues", side_effect=[root, failure]
        ):
            result = json.loads(self.cli.getIssueChildren(1, recursive=True, max_depth=8))
        self.assertTrue(result["directComplete"])
        self.assertFalse(result["recursiveComplete"])
        self.assertEqual(2, result["expansionFailures"][0]["issueId"])


if __name__ == "__main__":
    unittest.main()
