"""Run the 26 read-only JNPM CLI commands without printing response payloads."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "jnpm_cli.py"
ISSUE_ID = 824388


def call(tool: str, args: dict) -> tuple[bool, object, dict]:
    process = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(CLI),
            "call",
            tool,
            "--args-json",
            json.dumps(args, ensure_ascii=False),
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    try:
        envelope = json.loads(process.stdout)
    except json.JSONDecodeError:
        return False, None, {
            "exit": process.returncode,
            "code": "NON_JSON_STDOUT",
        }
    if process.returncode == 0 and envelope.get("ok") is True:
        return True, envelope.get("data"), {"exit": 0, "code": ""}
    error = envelope.get("error") or {}
    return False, None, {
        "exit": process.returncode,
        "code": error.get("code", "UNKNOWN"),
    }


def user_group_id(current_user: object, users: object) -> int | None:
    candidates = []
    if isinstance(current_user, dict):
        candidates.append(current_user)
    if isinstance(users, list):
        current_id = current_user.get("id") if isinstance(current_user, dict) else None
        current_name = current_user.get("username") if isinstance(current_user, dict) else None
        for user in users:
            if not isinstance(user, dict):
                continue
            if (current_id is not None and user.get("id") == current_id) or (
                current_name and user.get("username") == current_name
            ):
                candidates.insert(0, user)
        candidates.extend(user for user in users if isinstance(user, dict))
    for user in candidates:
        groups = user.get("userGroups") or []
        for group in groups:
            if isinstance(group, dict) and type(group.get("id")) is int:
                return group["id"]
    return None


def main() -> int:
    outcomes: dict[str, dict] = {}

    ok, current_user, status = call("getCurrentUser", {})
    outcomes["getCurrentUser"] = {"ok": ok, **status}
    ok_users, users, status = call("getUsers", {})
    outcomes["getUsers"] = {"ok": ok_users, **status}

    username = ""
    if isinstance(current_user, dict):
        username = str(current_user.get("username") or current_user.get("fullName") or "")
    group_id = user_group_id(current_user, users)

    end_time = datetime.now()
    start_time = end_time - timedelta(days=30)
    start_text = start_time.strftime("%Y-%m-%d 00:00:00")
    end_text = end_time.strftime("%Y-%m-%d 23:59:59")
    version_name = "<< 当前版本 >>"

    calls = {
        "getProjects": {},
        "getVersions": {},
        "getIssueTypes": {},
        "getIssuePriorities": {},
        "searchIssues": {"limit": 1, "offset": 0},
        "getUserGroupMembers": {"group_id": group_id},
        "getIssue": {"issue_id": ISSUE_ID},
        "getIssueChildren": {"issue_id": ISSUE_ID, "recursive": True, "max_depth": 8},
        "getIssueVcsRecords": {"issue_id": ISSUE_ID, "limit": 100, "offset": 0},
        "getIssueComments": {"issue_id": ISSUE_ID, "page": 1, "page_size": 20},
        "getMyWeeklyReport": {},
        "getTeamVersionReport": {},
        "getTeamWorkloadForecast": {},
        "getTeamEstimationReport": {},
        "query_issues_overdue": {"reminder_type": "bug_need_test", "send_msg": False},
        "query_closed_demands": {
            "username": username,
            "start_time": start_text,
            "end_time": end_text,
        },
        "query_created_bugs": {
            "username": username,
            "start_time": start_text,
            "end_time": end_text,
        },
        "query_closed_bugs": {
            "username": username,
            "start_time": start_text,
            "end_time": end_text,
        },
        "query_finished_autonomous_tasks": {
            "username": username,
            "start_time": start_text,
            "end_time": end_text,
        },
        "query_closed_demands_by_version": {"version_name": version_name},
        "query_created_bugs_by_version": {"version_name": version_name},
        "query_closed_bugs_by_version": {"version_name": version_name},
        "query_pending_test_demands": {},
        "query_remaining_bugs": {},
    }

    for tool, args in calls.items():
        if any(value is None or value == "" for value in args.values()):
            outcomes[tool] = {"ok": False, "exit": 2, "code": "DERIVATION_FAILED"}
            continue
        ok, _data, status = call(tool, args)
        outcomes[tool] = {"ok": ok, **status}

    for tool in sorted(outcomes):
        status = outcomes[tool]
        label = "PASS" if status["ok"] else "FAIL"
        print(f"{label} {tool} exit={status['exit']} code={status['code']}")

    passed = sum(item["ok"] for item in outcomes.values())
    failed = len(outcomes) - passed
    print(f"SUMMARY total={len(outcomes)} passed={passed} failed={failed}")
    return 0 if failed == 0 and len(outcomes) == 26 else 1


if __name__ == "__main__":
    raise SystemExit(main())
