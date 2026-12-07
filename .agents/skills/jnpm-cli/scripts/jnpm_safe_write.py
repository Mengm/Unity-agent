# -*- coding: utf-8 -*-
"""UTF-8 safe JNPM write helper.

Pass UTF-8 JSON to jnpm_cli.py with --args-file. Writes require confirmation
at the CLI boundary and are followed by read-back verification.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from jnpm_mcp import common_config, project_config  # noqa: E402

try:
    import requests

    HAS_REQUESTS = True
except ImportError:  # pragma: no cover - fallback for stripped envs
    HAS_REQUESTS = False
    requests = None


class JnpmSafeWriteError(Exception):
    pass


class JnpmReadbackError(JnpmSafeWriteError):
    """Mutation succeeded, but its read-back could not be fully verified."""


class JnpmMutationUnknownError(JnpmSafeWriteError):
    """A write was sent, but the client cannot determine whether it committed."""


TEXT_FIELDS = {
    "title",
    "description",
    "content",
    "changeDescription",
}

FIELD_MAP = {
    "state_id": "stateId",
    "type_id": "typeId",
    "version_id": "versionId",
    "priority_id": "priorityId",
    "assignee_id": "assigneeId",
    "creator_id": "creatorId",
    "project_id": "projectId",
    "estimate_time": "estimateTime",
    "estimate_finish_time": "estimateFinishTime",
    "attachment_ids": "attachmentIds",
    "custom_attributes": "customAttributes",
    "change_description": "changeDescription",
}

SUSPICIOUS_MARKERS = (
    "???",
    "\ufffd",
    "鏂",
    "鎬",
    "涓",
    "鈥",
    "銆",
    "鐨",
    "鍗",
    "闂",
    "浣",
)

MONSTER_REPRO_AUTOMATION_MARKERS = (
    "config.json",
    "baseline",
    "fresh monster",
    "result.json",
    "report.html",
    "sha256",
    "filter-case",
    "filter-skill",
    "preflight-only",
)


def load_payload(path: Path) -> Dict[str, Any]:
    raw = path.read_bytes()
    if b"\r\n" in raw:
        raise JnpmSafeWriteError(f"{path} uses CRLF; save it as UTF-8 LF JSON")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise JnpmSafeWriteError(f"{path} is not UTF-8 JSON: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise JnpmSafeWriteError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise JnpmSafeWriteError("top-level JSON must be an object")
    return data


def iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for child in value.values():
            yield from iter_strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_strings(child)


def reject_suspicious_text(payload: Mapping[str, Any], allow: bool = False) -> None:
    if allow:
        return
    for text in iter_strings(payload):
        for marker in SUSPICIOUS_MARKERS:
            if marker in text:
                sample = text[:120].replace("\n", "\\n")
                raise JnpmSafeWriteError(
                    f"suspicious text marker {marker!r} found before write: {sample!r}"
                )


def _plain_html(value: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", value, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def validate_monster_issue_description(payload: Mapping[str, Any]) -> None:
    title = str(payload.get("title") or "")
    if "【怪物】" not in title:
        return

    description = str(payload.get("description") or "")
    header = re.search(r"<h3>\s*复现(?:步骤|方法)\s*:?[：]?\s*</h3>", description, re.IGNORECASE)
    if not header:
        raise JnpmSafeWriteError("monster issue description requires an HTML 复现步骤 section")
    next_header = re.search(r"<h3>", description[header.end():], re.IGNORECASE)
    section_end = header.end() + next_header.start() if next_header else len(description)
    section = description[header.end():section_end]
    steps = [_plain_html(item) for item in re.findall(r"<li[^>]*>(.*?)</li>", section, re.IGNORECASE | re.DOTALL)]
    steps = [step for step in steps if step]
    if len(steps) < 3:
        raise JnpmSafeWriteError("monster issue 复现步骤 requires at least 3 human-executable steps")

    invalid_steps = []
    for step in steps:
        lowered = step.lower()
        has_marker = any(marker in lowered for marker in MONSTER_REPRO_AUTOMATION_MARKERS)
        has_internal_case = bool(re.search(r"\b\d+_[a-z][a-z0-9_]{4,}\b", lowered))
        if has_marker or has_internal_case:
            invalid_steps.append(step)
    if invalid_steps:
        raise JnpmSafeWriteError(
            "monster issue human repro contains automation-only content; "
            "move it to 补充信息/自动化精确复现: " + " | ".join(invalid_steps)
        )


def get_token() -> str:
    try:
        return project_config.get_jnpm_token()
    except RuntimeError as exc:
        raise JnpmSafeWriteError(str(exc)) from exc


def has_user_token() -> bool:
    return bool(project_config.get_jnpm_token())


def get_current_user_id(token: str) -> Optional[int]:
    try:
        data = request_json("GET", "/v1/open-api/users/current", token=token, timeout=10, max_retries=0)
        user = unwrap(data)
    except Exception:
        return None
    if isinstance(user, Mapping) and user.get("id"):
        return int(user["id"])
    return None


def get_lark_current_user_keys() -> List[str]:
    lark_cli = shutil.which("lark-cli.cmd") or shutil.which("lark-cli")
    if not lark_cli:
        return []
    try:
        proc = subprocess.run(
            [
                lark_cli,
                "contact",
                "+search-user",
                "--user-ids",
                "me",
                "--as",
                "user",
                "--format",
                "json",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except Exception:
        return []
    if proc.returncode != 0:
        return []
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []
    users = (payload.get("data") or {}).get("users") or []
    if not users:
        return []
    user = users[0]
    keys: List[str] = []
    for field in ("email", "enterprise_email"):
        email = str(user.get(field) or "").strip()
        if email:
            keys.append(email)
            keys.append(email.split("@", 1)[0])
    for field in ("name", "localized_name", "en_name"):
        value = str(user.get(field) or "").strip()
        if value:
            keys.append(value)
    seen = set()
    result: List[str] = []
    for key in keys:
        if key and key not in seen:
            seen.add(key)
            result.append(key)
    return result


def get_jnpm_user_id_by_keys(token: str, keys: Iterable[str]) -> Optional[int]:
    wanted = {str(key).strip().lower() for key in keys if str(key).strip()}
    if not wanted:
        return None
    try:
        data = request_json("GET", "/v1/open-api/users?limit=9999", token=token, timeout=20)
        payload = unwrap(data)
    except Exception:
        return None
    users = payload.get("users") if isinstance(payload, Mapping) else []
    for user in users or []:
        candidates = {
            str(user.get("username") or "").strip().lower(),
            str(user.get("fullName") or "").strip().lower(),
            str(user.get("name") or "").strip().lower(),
            str(user.get("email") or "").strip().lower(),
        }
        if wanted & candidates and user.get("id"):
            return int(user["id"])
    return None


def get_lark_current_jnpm_user_id(token: str) -> Optional[int]:
    return get_jnpm_user_id_by_keys(token, get_lark_current_user_keys())


def get_project_id(payload: Mapping[str, Any]) -> int:
    return int(payload.get("project_id") or payload.get("projectId") or project_config.PROJECT_ID)


def validate_script_animation_context(payload: Mapping[str, Any]) -> None:
    """Block script-animation JNPM writes that lack Feishu/zqklq9 context proof."""
    title = str(payload.get("title") or "")
    description = str(payload.get("description") or "")
    if "【脚本动画】" not in title and "脚本动画" not in description:
        return
    source = str(
        payload.get("script_animation_context_source")
        or payload.get("context_source")
        or payload.get("zqklq9_source")
        or ""
    )
    combined = f"{source}\n{description}"
    if not ("zqklq9" in combined or "飞书脚本动画进度总览" in combined):
        raise JnpmSafeWriteError(
            "script-animation issue write requires Feishu/zqklq9 context source; "
            "do not infer repro steps locally"
        )


def api_base() -> str:
    return common_config.JNPM_URL.rstrip("/")


def frontend_issue_url(issue_id: Any) -> str:
    prefix = getattr(common_config, "ISSUE_URL_PREFIX", "https://jn-pm.bytedance.net/projects/issues/")
    return prefix.rstrip("/") + f"/{issue_id}"


def request_json(
    method: str,
    path: str,
    *,
    token: str,
    params: Optional[Mapping[str, Any]] = None,
    body: Optional[Mapping[str, Any]] = None,
    timeout: int = 20,
    max_retries: Optional[int] = None,
) -> Dict[str, Any]:
    is_write = method.upper() != "GET"
    if max_retries is None:
        # Writes are never retried blindly: the server may have committed the
        # mutation even when the response was lost.
        max_retries = 2 if method.upper() == "GET" else 0
    url = api_base() + path
    headers = {
        "PRIVATE-TOKEN": token,
        "Content-Type": "application/json; charset=UTF-8",
    }
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")

    attempt = 0
    while True:
        try:
            if not HAS_REQUESTS:
                raise JnpmSafeWriteError("Install requests before calling JNPM")
            response = requests.request(
                method, url, params=params, data=data, headers=headers,
                timeout=timeout, allow_redirects=False,
            )
            status = response.status_code
            text = response.text

            if 500 <= status < 600 and attempt < max_retries:
                time.sleep(2**attempt)
                attempt += 1
                continue
            if status < 200 or status >= 300:
                if is_write and status >= 500:
                    raise JnpmMutationUnknownError(
                        f"JNPM HTTP {status} after write request; mutation state is unknown"
                    )
                raise JnpmSafeWriteError(f"JNPM HTTP {status}")
            try:
                payload = json.loads(text) if text else {}
            except json.JSONDecodeError as exc:
                if is_write:
                    raise JnpmMutationUnknownError(
                        "write received a success HTTP status but response was not JSON"
                    ) from exc
                raise JnpmSafeWriteError("JNPM response is not JSON") from exc
            code = payload.get("errorCode", 0)
            if code != 0:
                raise JnpmSafeWriteError(
                    f"JNPM errorCode={code}: {payload.get('errorMessage') or payload.get('message')}"
                )
            return payload
        except JnpmSafeWriteError:
            raise
        except Exception as exc:
            if is_write:
                raise JnpmMutationUnknownError(
                    f"write response was lost; mutation state is unknown: {type(exc).__name__}: {exc}"
                ) from exc
            if attempt >= max_retries:
                raise JnpmSafeWriteError(f"network error: {type(exc).__name__}: {exc}") from exc
            time.sleep(2**attempt)
            attempt += 1


def unwrap(data: Mapping[str, Any]) -> Any:
    return data.get("payload", data)


def normalize_write_fields(payload: Mapping[str, Any], allowed: Iterable[str]) -> Dict[str, Any]:
    allowed_set = set(allowed)
    out: Dict[str, Any] = {}
    for key, value in payload.items():
        api_key = FIELD_MAP.get(key, key)
        if api_key in allowed_set:
            out[api_key] = value
    return out


def get_issue(issue_id: int, project_id: int, token: str) -> Mapping[str, Any]:
    data = request_json(
        "GET",
        f"/v1/open-api/projects/issues/{issue_id}",
        token=token,
        params={"projectId": project_id},
    )
    issue = unwrap(data)
    if isinstance(issue, Mapping):
        return issue
    raise JnpmSafeWriteError(f"unexpected get issue payload: {issue!r}")


def get_comments(issue_id: int, project_id: int, token: str) -> List[Mapping[str, Any]]:
    data = request_json(
        "GET",
        f"/v1/open-api/projects/issues/{issue_id}/comments",
        token=token,
        params={"projectId": project_id},
    )
    payload = unwrap(data)
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, Mapping)]
    if isinstance(payload, Mapping):
        for key in ("list", "items", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, Mapping)]
    raise JnpmSafeWriteError(f"unexpected comments payload: {payload!r}")


def resolve_version_id(version_id: int, project_id: int, token: str) -> int:
    if version_id not in (-1, -2, -3):
        return version_id
    data = request_json(
        "GET",
        f"/v1/open-api/projects/{project_id}/versions",
        token=token,
    )
    payload = unwrap(data)
    versions = payload.get("versions", []) if isinstance(payload, Mapping) else []
    valid = [
        item for item in versions
        if isinstance(item, Mapping)
        and item.get("id") is not None
        and item.get("estimateStartTime", 0) > 0
        and item.get("estimateEndTime", 0) > 0
        and item.get("fullName")
    ]
    valid.sort(key=lambda item: item["fullName"])
    current_name = time.strftime("%Y-%m-%d版本", time.localtime())
    current_index = next(
        (index for index, item in enumerate(valid) if item["fullName"] >= current_name),
        None,
    )
    offset = {-1: 0, -2: -1, -3: 1}[version_id]
    target_index = None if current_index is None else current_index + offset
    if target_index is None or target_index < 0 or target_index >= len(valid):
        raise JnpmSafeWriteError(f"cannot resolve special version id {version_id}")
    return int(valid[target_index]["id"])


def _nested_id(issue: Mapping[str, Any], direct_key: str, nested_keys: Iterable[str]) -> Any:
    if direct_key in issue:
        return issue.get(direct_key)
    for nested_key in nested_keys:
        nested = issue.get(nested_key)
        if isinstance(nested, Mapping):
            return nested.get("id")
    return None


def _id_values(value: Any) -> List[Any]:
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    result = []
    for item in values:
        if isinstance(item, Mapping):
            item = item.get("id", item.get("value", item.get("name")))
        result.append(item)
    return sorted(result, key=lambda item: (type(item).__name__, str(item)))


def _custom_attribute_map(value: Any) -> Dict[str, List[Any]]:
    result: Dict[str, List[Any]] = {}
    if not isinstance(value, list):
        return result
    for item in value:
        if isinstance(item, Mapping) and item.get("name"):
            result[str(item["name"])] = _id_values(item.get("values"))
    return result


def normalize_custom_attributes(value: Any) -> List[Mapping[str, Any]]:
    if not isinstance(value, list):
        raise JnpmSafeWriteError("customAttributes must be an array")
    normalized = []
    for item in value:
        if not isinstance(item, Mapping) or not item.get("name") or not isinstance(item.get("values"), list):
            raise JnpmSafeWriteError("customAttributes items require name and values[]")
        copy = dict(item)
        if copy["name"] in {"ca_5003", "verifier", "ca_5191"}:
            users = []
            for user in copy["values"]:
                if isinstance(user, Mapping) and user.get("id") is not None:
                    users.append({"id": int(user["id"])})
                elif type(user) is int:
                    users.append({"id": user})
                else:
                    raise JnpmSafeWriteError("User attribute values must contain user ids")
            copy["values"] = users
        normalized.append(copy)
    return normalized


def verify_issue_fields(issue: Mapping[str, Any], expected: Mapping[str, Any]) -> List[str]:
    nested_ids = {
        "projectId": ("project",),
        "stateId": ("state",),
        "typeId": ("type", "issueType"),
        "versionId": ("version",),
        "priorityId": ("priority",),
        "assigneeId": ("assignee",),
        "creatorId": ("creator",),
        "parentId": ("parent",),
    }
    verified = []
    for key, wanted in expected.items():
        if key in nested_ids:
            actual = _nested_id(issue, key, nested_ids[key])
        elif key == "attachmentIds":
            actual = _id_values(issue.get("attachmentIds", issue.get("attachments")))
            wanted = _id_values(wanted)
        elif key == "customAttributes":
            actual_map = _custom_attribute_map(issue.get("customAttributes"))
            wanted_map = _custom_attribute_map(wanted)
            missing = {
                name: values
                for name, values in wanted_map.items()
                if actual_map.get(name) != values
            }
            if missing:
                raise JnpmReadbackError(
                    f"read-back mismatch for customAttributes: {sorted(missing)}"
                )
            verified.append(key)
            continue
        else:
            actual = issue.get(key)
        if actual != wanted:
            raise JnpmReadbackError(
                f"read-back mismatch for {key}: expected {wanted!r}, got {actual!r}"
            )
        verified.append(key)
    reject_suspicious_text({key: expected[key] for key in verified}, allow=False)
    return verified


def operation_comment(payload: Mapping[str, Any], *, dry_run: bool, allow_suspicious: bool) -> Dict[str, Any]:
    issue_id = int(payload["issue_id"])
    project_id = get_project_id(payload)
    content = payload.get("content")
    if not isinstance(content, str) or not content:
        raise JnpmSafeWriteError("comment operation requires non-empty string field 'content'")
    body = {"content": content}
    reject_suspicious_text(body, allow=allow_suspicious)
    if dry_run:
        return {"operation": "comment", "issue_id": issue_id, "dry_run": True, "content_chars": len(content)}

    token = get_token()
    data = request_json(
        "POST",
        f"/v1/open-api/projects/issues/{issue_id}/comments",
        token=token,
        params={"projectId": project_id},
        body=body,
    )
    created = unwrap(data)
    created_id = created.get("id") if isinstance(created, Mapping) else None
    try:
        comments = get_comments(issue_id, project_id, token)
        matched = [
            c for c in comments
            if c.get("id") == created_id or c.get("content") == content
        ]
        if not matched:
            raise JnpmReadbackError(
                "comment write succeeded but read-back did not find matching content"
            )
        reject_suspicious_text(matched[-1], allow=allow_suspicious)
    except JnpmReadbackError:
        raise
    except Exception as exc:
        raise JnpmReadbackError(f"comment write succeeded but read-back failed: {exc}") from exc
    return {"operation": "comment", "issue_id": issue_id, "comment_id": created_id, "verified": True}


def operation_update(payload: Mapping[str, Any], *, dry_run: bool, allow_suspicious: bool) -> Dict[str, Any]:
    issue_id = int(payload["issue_id"])
    project_id = get_project_id(payload)
    allowed = {
        "title",
        "description",
        "stateId",
        "typeId",
        "versionId",
        "priorityId",
        "assigneeId",
        "estimateTime",
        "estimateFinishTime",
        "changeDescription",
        "customAttributes",
    }
    body = normalize_write_fields(payload, allowed)
    if "customAttributes" in body:
        body["customAttributes"] = normalize_custom_attributes(body["customAttributes"])
    if not body:
        raise JnpmSafeWriteError("update operation has no writable fields")
    validate_script_animation_context({**payload, **body})
    if "description" in body:
        validate_monster_issue_description({**payload, **body})
    reject_suspicious_text(body, allow=allow_suspicious)
    if dry_run:
        return {"operation": "update", "issue_id": issue_id, "dry_run": True, "fields": sorted(body)}

    token = get_token()
    if "versionId" in body and type(body["versionId"]) is int and body["versionId"] < 0:
        body["versionId"] = resolve_version_id(body["versionId"], project_id, token)
    request_json(
        "PATCH",
        f"/v1/open-api/projects/issues/{issue_id}",
        token=token,
        params={"projectId": project_id},
        body=body,
    )
    try:
        issue = get_issue(issue_id, project_id, token)
        verified_fields = verify_issue_fields(issue, body)
    except JnpmReadbackError:
        raise
    except Exception as exc:
        raise JnpmReadbackError(f"update succeeded but read-back failed: {exc}") from exc
    return {
        "operation": "update",
        "issue_id": issue_id,
        "verified": True,
        "fields": sorted(body),
        "verified_fields": verified_fields,
    }


def operation_create(payload: Mapping[str, Any], *, dry_run: bool, allow_suspicious: bool) -> Dict[str, Any]:
    project_id = get_project_id(payload)
    token = get_token()
    body = {
        "projectId": project_id,
        "title": payload["title"],
        "stateId": int(payload.get("state_id") or payload.get("stateId") or 14),
        "typeId": int(payload.get("type_id") or payload.get("typeId") or 19),
        "versionId": int(payload.get("version_id") or payload.get("versionId") or -1),
        "priorityId": int(payload["priority_id"] if "priority_id" in payload else payload["priorityId"]),
        "assigneeId": int(payload["assignee_id"] if "assignee_id" in payload else payload["assigneeId"]),
        "description": payload.get("description") or "",
    }
    body["versionId"] = resolve_version_id(body["versionId"], project_id, token)
    explicit_creator_id = payload.get("creator_id") or payload.get("creatorId")
    if explicit_creator_id:
        body["creatorId"] = int(explicit_creator_id)
    else:
        creator_id = get_lark_current_jnpm_user_id(token)
        if creator_id is None and has_user_token():
            creator_id = get_current_user_id(token)
        if creator_id is None:
            raise JnpmSafeWriteError(
                "creator_id is required when lark-cli current user cannot be mapped "
                "and no configured JNPM identity could be verified"
            )
        body["creatorId"] = int(creator_id)
    parent_id = payload.get("parent_id", payload.get("parentId"))
    if parent_id is not None:
        body["parentId"] = int(parent_id)
    if payload.get("attachment_ids") or payload.get("attachmentIds"):
        body["attachmentIds"] = payload.get("attachment_ids") or payload.get("attachmentIds")
    estimate_time = payload.get("estimate_time", payload.get("estimateTime"))
    if estimate_time is not None:
        body["estimateTime"] = estimate_time
    estimate_finish_time = payload.get("estimate_finish_time", payload.get("estimateFinishTime"))
    if estimate_finish_time is not None:
        body["estimateFinishTime"] = int(estimate_finish_time)
    qa_id = payload.get("qa_id") or payload.get("qaId") or body["creatorId"]
    body["customAttributes"] = normalize_custom_attributes(
        payload.get("custom_attributes") or payload.get("customAttributes") or [
            {"name": "ca_5003", "values": [{"id": int(qa_id)}]},
        ]
    )
    validate_script_animation_context({**payload, **body})
    validate_monster_issue_description({**payload, **body})
    reject_suspicious_text(body, allow=allow_suspicious)
    if dry_run:
        return {"operation": "create", "dry_run": True, "title": body["title"], "fields": sorted(body)}

    data = request_json("POST", "/v1/open-api/projects/issues", token=token, body=body)
    created = unwrap(data)
    if not isinstance(created, Mapping) or not created.get("id"):
        raise JnpmMutationUnknownError("create returned success but no issue id; mutation state is unknown")
    issue_id = int(created["id"])
    try:
        issue = get_issue(issue_id, project_id, token)
        verified_fields = verify_issue_fields(issue, body)
    except JnpmReadbackError:
        raise
    except Exception as exc:
        raise JnpmReadbackError(f"create succeeded but read-back failed: {exc}") from exc
    return {
        "operation": "create",
        "issue_id": issue_id,
        "url": frontend_issue_url(issue_id),
        "verified": True,
        "verified_fields": verified_fields,
    }


def run_payload(payload: Mapping[str, Any], *, dry_run: bool, allow_suspicious: bool) -> Dict[str, Any]:
    operation = str(payload.get("operation") or "").strip().lower()
    if operation == "comment":
        return operation_comment(payload, dry_run=dry_run, allow_suspicious=allow_suspicious)
    if operation == "update":
        return operation_update(payload, dry_run=dry_run, allow_suspicious=allow_suspicious)
    if operation == "create":
        return operation_create(payload, dry_run=dry_run, allow_suspicious=allow_suspicious)
    raise JnpmSafeWriteError("operation must be one of: comment, update, create")
