#!/usr/bin/env python3
"""Create/reuse a Feishu group, add recipients, and bot-send native mentions."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any


if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


class WorkflowError(RuntimeError):
    def __init__(self, stage: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.stage = stage
        self.details = details


def find_lark_command() -> list[str]:
    appdata = os.environ.get("APPDATA")
    if appdata:
        run_js = Path(appdata) / "npm" / "node_modules" / "@larksuite" / "cli" / "scripts" / "run.js"
        node = shutil.which("node.exe") or shutil.which("node")
        try:
            if node and run_js.is_file():
                return [node, str(run_js)]
        except OSError:
            pass

    executable = shutil.which("lark-cli") or shutil.which("lark-cli.exe")
    if executable:
        return [executable]

    raise WorkflowError("setup", "lark-cli was not found in PATH or the standard npm location")


def run_lark(arguments: list[str], *, stdin_json: Any = None) -> dict[str, Any]:
    input_text = None if stdin_json is None else json.dumps(stdin_json, ensure_ascii=False, separators=(",", ":"))
    result = subprocess.run(
        [*find_lark_command(), *arguments],
        input=input_text,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )

    output = result.stdout.strip() or result.stderr.strip()
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as error:
        raise WorkflowError(
            "lark-cli",
            f"lark-cli returned non-JSON output (exit {result.returncode})",
            {"stdout": result.stdout, "stderr": result.stderr},
        ) from error

    if result.returncode != 0 or payload.get("ok") is False:
        error_data = payload.get("error", payload)
        raise WorkflowError("lark-cli", error_data.get("message", "lark-cli request failed"), error_data)
    return payload


def current_user() -> dict[str, str]:
    payload = run_lark(["auth", "status", "--json", "--verify"])
    user = payload.get("identities", {}).get("user", {})
    open_id = user.get("openId")
    if not payload.get("verified") or not open_id:
        raise WorkflowError("authentication", "Feishu user identity is not verified", user)
    return {"open_id": open_id, "name": user.get("userName") or open_id}


def normalized(value: str | None) -> str:
    return (value or "").strip().casefold()


def candidate_keys(user: dict[str, Any]) -> set[str]:
    values = {
        normalized(user.get("localized_name")),
        normalized(user.get("email")),
        normalized(user.get("enterprise_email")),
    }
    for email_key in ("email", "enterprise_email"):
        email = normalized(user.get(email_key))
        if "@" in email:
            values.add(email.split("@", 1)[0])
    return {value for value in values if value}


def resolve_recipient(query: str) -> dict[str, str]:
    if query.startswith("ou_"):
        arguments = ["contact", "+search-user", "--user-ids", query, "--as", "user", "--format", "json"]
    else:
        arguments = [
            "contact",
            "+search-user",
            "--query",
            query,
            "--exclude-external-users",
            "--page-size",
            "30",
            "--as",
            "user",
            "--format",
            "json",
        ]

    users = run_lark(arguments).get("data", {}).get("users", [])
    users = [user for user in users if user.get("is_activated", True) and not user.get("is_cross_tenant", False)]
    query_key = normalized(query)
    exact = [user for user in users if query_key in candidate_keys(user) or query_key == normalized(user.get("open_id"))]

    if len(exact) == 1:
        selected = exact[0]
    elif not exact and len(users) == 1:
        selected = users[0]
    elif not users:
        raise WorkflowError("resolve-recipient", f"No active internal Feishu user matched '{query}'")
    else:
        candidates = [
            {
                "name": user.get("localized_name"),
                "email": user.get("enterprise_email") or user.get("email"),
                "department": user.get("department"),
                "open_id": user.get("open_id"),
            }
            for user in (exact or users)
        ]
        raise WorkflowError("resolve-recipient", f"Recipient '{query}' is ambiguous", candidates)

    return {
        "query": query,
        "open_id": selected["open_id"],
        "name": selected.get("localized_name") or query,
        "email": selected.get("enterprise_email") or selected.get("email") or "",
        "department": selected.get("department") or "",
    }


def default_group_name(recipients: list[dict[str, str]]) -> str:
    suffix = "、".join(recipient["name"] for recipient in recipients)
    name = f"Codex 通知｜{suffix}"
    return name if len(name) <= 60 else name[:59] + "…"


def find_group(name: str) -> dict[str, Any] | None:
    payload = run_lark(
        [
            "im",
            "+chat-search",
            "--as",
            "bot",
            "--query",
            name,
            "--disable-search-by-user",
            "--is-manager",
            "--chat-modes",
            "group",
            "--search-types",
            "private",
            "--page-size",
            "100",
            "--format",
            "json",
        ]
    )
    matches = [
        chat
        for chat in payload.get("data", {}).get("chats", [])
        if chat.get("name") == name and chat.get("chat_status") == "normal"
    ]
    if len(matches) > 1:
        raise WorkflowError("find-group", f"Multiple reusable groups are named '{name}'", matches)
    return matches[0] if matches else None


def create_group(name: str, description: str, user_open_id: str, *, dry_run: bool) -> dict[str, Any]:
    arguments = [
        "im",
        "+chat-create",
        "--as",
        "bot",
        "--name",
        name,
        "--description",
        description,
        "--users",
        user_open_id,
        "--format",
        "json",
    ]
    if dry_run:
        arguments.append("--dry-run")
    return run_lark(arguments)


def add_recipients(chat_id: str, recipients: list[dict[str, str]]) -> None:
    payload = run_lark(
        [
            "im",
            "chat.members",
            "create",
            "--chat-id",
            chat_id,
            "--member-id-type",
            "open_id",
            "--succeed-type",
            "1",
            "--data",
            "-",
            "--as",
            "user",
        ],
        stdin_json={"id_list": [recipient["open_id"] for recipient in recipients]},
    )
    result = payload.get("data", {})
    failures = {
        key: result.get(key, [])
        for key in ("invalid_id_list", "not_existed_id_list", "pending_approval_id_list")
        if result.get(key)
    }
    if failures:
        raise WorkflowError("add-recipients", "Some recipients were not added; no message was sent", failures)


def post_content(recipients: list[dict[str, str]], message: str) -> str:
    mention_row: list[dict[str, str]] = []
    for index, recipient in enumerate(recipients):
        if index:
            mention_row.append({"tag": "text", "text": "、"})
        mention_row.append({"tag": "at", "user_id": recipient["open_id"]})
    mention_row.append({"tag": "text", "text": " 请查看以下消息："})
    payload = {"zh_cn": {"content": [mention_row, [{"tag": "md", "text": message}]]}}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def send_message(chat_id: str, recipients: list[dict[str, str]], message: str, *, dry_run: bool) -> dict[str, Any]:
    content = post_content(recipients, message)
    digest = hashlib.sha256(f"{chat_id}\n{content}".encode("utf-8")).hexdigest()[:24]
    arguments = [
        "im",
        "+messages-send",
        "--as",
        "bot",
        "--chat-id",
        chat_id,
        "--msg-type",
        "post",
        "--content",
        content,
        "--idempotency-key",
        f"codex-group-notify-{digest}",
    ]
    if dry_run:
        arguments.append("--dry-run")
    return run_lark(arguments)


def read_message(args: argparse.Namespace) -> str:
    if args.message is not None:
        return args.message.strip()
    if args.message_file == "-":
        return sys.stdin.read().strip()
    return Path(args.message_file).read_text(encoding="utf-8").strip()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipient", action="append", required=True, help="Name, email, or ou_ Open ID; repeatable")
    content = parser.add_mutually_exclusive_group(required=True)
    content.add_argument("--message", help="Message body; Markdown is supported")
    content.add_argument("--message-file", help="UTF-8 message file, or - for stdin")
    parser.add_argument("--group-name", help="Stable private group name; defaults to recipients")
    parser.add_argument("--description", default="Codex 自动创建：机器人通知群", help="Group description, max 100 characters")
    parser.add_argument("--chat-id", help="Reuse this explicit bot-managed group instead of searching by name")
    parser.add_argument("--force-new", action="store_true", help="Create a new group even when an exact reusable group exists")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Resolve and validate without creating, adding, or sending")
    mode.add_argument("--yes", action="store_true", help="Execute the authorized write operations")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    stage = "input"
    try:
        message = read_message(args)
        if not message:
            raise WorkflowError(stage, "Message content is empty")
        if len(args.description) > 100:
            raise WorkflowError(stage, "Group description exceeds 100 characters")

        stage = "authentication"
        me = current_user()
        stage = "resolve-recipients"
        recipients = [resolve_recipient(query) for query in args.recipient]
        unique = {recipient["open_id"]: recipient for recipient in recipients}
        recipients = list(unique.values())
        if me["open_id"] in unique:
            raise WorkflowError(stage, "The current user cannot also be a notification recipient")

        group_name = args.group_name or default_group_name(recipients)
        if not group_name or len(group_name) > 60:
            raise WorkflowError("input", "Group name must be between 1 and 60 characters")

        stage = "find-group"
        group = None if args.force_new or args.chat_id else find_group(group_name)
        if args.chat_id:
            group = {"chat_id": args.chat_id, "name": group_name}

        if args.dry_run:
            if group is None:
                create_group(group_name, args.description, me["open_id"], dry_run=True)
            preview_chat_id = group["chat_id"] if group else "oc_00000000000000000000000000000000"
            send_preview = send_message(preview_chat_id, recipients, message, dry_run=True)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "dry_run": True,
                        "current_user": me,
                        "recipients": recipients,
                        "group": {
                            "name": group_name,
                            "chat_id": group.get("chat_id") if group else None,
                            "action": "reuse" if group else "create",
                        },
                        "native_at_nodes": [recipient["open_id"] for recipient in recipients],
                        "message_preview": message,
                        "lark_preview": send_preview.get("data"),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        reused = group is not None
        if group is None:
            stage = "create-group"
            group = create_group(group_name, args.description, me["open_id"], dry_run=False).get("data", {})
        chat_id = group.get("chat_id")
        if not chat_id:
            raise WorkflowError(stage, "Group creation/search did not return chat_id", group)

        stage = "add-recipients"
        add_recipients(chat_id, recipients)
        stage = "send-message"
        sent = send_message(chat_id, recipients, message, dry_run=False).get("data", {})
        print(
            json.dumps(
                {
                    "ok": True,
                    "group": {"chat_id": chat_id, "name": group.get("name") or group_name, "reused": reused},
                    "recipients": recipients,
                    "message_id": sent.get("message_id"),
                    "create_time": sent.get("create_time"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except WorkflowError as error:
        print(
            json.dumps(
                {"ok": False, "stage": error.stage or stage, "error": str(error), "details": error.details},
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1
    except (OSError, UnicodeError) as error:
        print(json.dumps({"ok": False, "stage": stage, "error": str(error)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
