"""Agent-facing one-shot CLI for JNPM. No MCP process is required."""

import argparse
import contextlib
import inspect
import json
import os
from pathlib import Path
import sys
import time
from typing import get_args, get_origin
from datetime import datetime

# Keep the attachment boundary at the caller's working directory.
ROOT_DIR = Path.cwd().resolve()
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

try:
    import requests
except ImportError as exc:
    requests = None
    REQUESTS_IMPORT_ERROR = exc
else:
    REQUESTS_IMPORT_ERROR = None

from jnpm_mcp import project_config


JNPM_PROJECT_ID = str(project_config.PROJECT_ID)
JNPM_API_BASE_URL = project_config.API_URL


# --- 通用请求函数 ---
def _jnpm_request(method, path, params=None, json_body=None):
    """
    统一的 JNPM API 请求函数。
    - 自动拼接 base_url
    - 自动注入 PRIVATE-TOKEN header 认证
    - 自动提取 payload 字段
    - 统一错误处理
    """
    url = JNPM_API_BASE_URL + path.lstrip("/")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "PRIVATE-TOKEN": project_config.get_jnpm_token(),
    }

    attempts = 3 if method.upper() == "GET" else 1
    for attempt in range(attempts):
        try:
            resp = requests.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                json=json_body,
                allow_redirects=False,
                timeout=30,
            )
            break
        except (requests.ConnectionError, requests.Timeout):
            if attempt + 1 >= attempts:
                raise
            time.sleep(0.5 * (2 ** attempt))

    if resp.status_code != 200:
        return {
            "error": f"HTTP {resp.status_code}",
            "status": "error",
        }

    content_type = resp.headers.get("Content-Type", "")
    if "application/json" not in content_type:
        return {
            "error": f"非预期的 Content-Type: {content_type}",
            "status": "error",
        }

    data = resp.json()

    # JNPM API 统一响应格式: { errorCode, errorMessage, payload }
    error_code = data.get("errorCode")
    if error_code is not None and error_code != 0:
        error_msg = data.get("errorMessage", f"API 错误 errorCode={error_code}")
        return {
            "error": error_msg,
            "errorCode": error_code,
            "status": "error",
        }

    return data.get("payload", data)


def _require_project_id():
    """检查 JNPM_PROJECT_ID 是否已设置"""
    if not JNPM_PROJECT_ID:
        raise ValueError("JNPM_PROJECT_ID 未设置，请先通过 getProjects 查询项目 ID，然后配置到 config.json 中")


# =============================================================================
# 项目查询工具
# =============================================================================

def getProjects() -> str:
    """
    获取当前用户可见的项目列表。用于查询 projectId。

    Returns:
        项目列表，每条包含 id、name、fullName、status 等信息
    """
    try:
        result = _jnpm_request("GET", "v1/open-api/projects")
        # open-api 返回 {projects: [...]}，提取列表
        if isinstance(result, dict) and "projects" in result:
            result = result["projects"]
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


# =============================================================================
# 元数据查询工具
# =============================================================================

def getVersions(status: str = None) -> str:
    """
    获取项目版本列表。

    Args:
        status: 可选，过滤版本状态。取值: pending(待启用) / using(进行中) / closed(已关闭)

    Returns:
        版本列表，每条包含 id、fullName、status、startTime、endTime
    """
    try:
        _require_project_id()
        params = {}
        if status:
            params["status"] = status
        result = _jnpm_request("GET", f"v1/open-api/projects/{JNPM_PROJECT_ID}/versions", params=params or None)
        # open-api 返回 {versions: [...]}，提取列表
        if isinstance(result, dict) and "versions" in result:
            result = result["versions"]
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getIssueTypes() -> str:
    """
    获取项目任务类型列表。

    Returns:
        任务类型列表，每条包含 id、fullName、type(demand/bug)
    """
    try:
        _require_project_id()
        result = _jnpm_request("GET", f"v1/open-api/projects/{JNPM_PROJECT_ID}/issue-types")
        # open-api 返回 {issueTypes: [...]}
        if isinstance(result, dict) and "issueTypes" in result:
            result = result["issueTypes"]
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getIssuePriorities() -> str:
    """
    获取任务优先级列表。

    Returns:
        优先级列表，每条包含 id、fullName、color
    """
    try:
        _require_project_id()
        result = _jnpm_request("GET", f"v1/open-api/projects/{JNPM_PROJECT_ID}/issue-priorities")
        # open-api 返回 {issuePriorities: [...]}
        if isinstance(result, dict) and "issuePriorities" in result:
            result = result["issuePriorities"]
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


# =============================================================================
# 用户相关工具
# =============================================================================

def getCurrentUser() -> str:
    """
    获取当前 Token 对应的用户信息。

    Returns:
        当前用户的 id、name、username、fullName、email、status 等信息
    """
    try:
        result = _jnpm_request("GET", "v1/open-api/users/current")
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getUsers(status: str = None) -> str:
    """
    获取项目成员列表。

    Args:
        status: 可选，过滤用户状态。取值: normal(正常) / disabled(禁用)

    Returns:
        成员列表，每条包含 id、name、username、fullName、roles、userGroups、status
    """
    try:
        _require_project_id()
        params = {"projectId": JNPM_PROJECT_ID, "limit": 9999}
        if status:
            params["status"] = status
        result = _jnpm_request("GET", "v1/open-api/users", params=params)
        # open-api 返回 {users: [...]}，提取列表
        if isinstance(result, dict) and "users" in result:
            result = result["users"]
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


# =============================================================================
# 任务查询工具
# =============================================================================

def _build_query_conditions(
    assignee_ids=None,
    user_group_ids=None,
    state_ids=None,
    type_ids=None,
    version_id=None,
    priority_ids=None,
    tag_ids=None,
    estimate_start_time_from=None,
    estimate_start_time_to=None,
    estimate_finish_time_from=None,
    estimate_finish_time_to=None,
):
    """
    将简化参数转换为 JNPM 自定义查询的 queryConditions 格式。

    关系运算符:
      1=等于, 2=不等于, 3=大于, 4=大于等于, 5=小于, 6=小于等于,
      7=in, 8=not in, 9=like, 10=not like, 11=is null, 12=is not null,
      13=contains（用于列表属性如 userGroups）

    表达式类型:
      1=单值, 2=列表, 3=子查询, 4=组查询
    """
    conditions = []

    if assignee_ids and user_group_ids:
        conditions.append({
            "attributeName": "assignee",
            "relationalOperator": 7,  # in
            "expressionType": 3,      # SubQuery
            "expression": {
                "targetEntity": "user",
                "queryConditions": [
                    {
                        "attributeName": "userGroups",
                        "relationalOperator": 13,  # contains
                        "expressionType": 2,
                        "expression": [{"id": gid} for gid in user_group_ids],
                    }
                ],
            },
        })
    elif user_group_ids:
        conditions.append({
            "attributeName": "assignee",
            "relationalOperator": 7,  # in
            "expressionType": 3,      # SubQuery
            "expression": {
                "targetEntity": "user",
                "queryConditions": [
                    {
                        "attributeName": "userGroups",
                        "relationalOperator": 13,  # contains
                        "expressionType": 2,
                        "expression": [{"id": gid} for gid in user_group_ids],
                    }
                ],
            },
        })
    elif assignee_ids:
        conditions.append({
            "attributeName": "assignee",
            "relationalOperator": 7,  # in
            "expressionType": 2,      # list
            "expression": [{"id": uid} for uid in assignee_ids],
        })

    if state_ids:
        conditions.append({
            "attributeName": "state",
            "relationalOperator": 7,
            "expressionType": 2,
            "expression": [{"id": sid} for sid in state_ids],
        })

    if type_ids:
        conditions.append({
            "attributeName": "type",
            "relationalOperator": 7,
            "expressionType": 2,
            "expression": [{"id": tid} for tid in type_ids],
        })

    if version_id is not None:
        conditions.append({
            "attributeName": "version",
            "relationalOperator": 1,  # equals
            "expressionType": 1,      # single value
            "expression": {"id": version_id},
        })

    if priority_ids:
        conditions.append({
            "attributeName": "priority",
            "relationalOperator": 7,
            "expressionType": 2,
            "expression": [{"id": pid} for pid in priority_ids],
        })

    if tag_ids:
        conditions.append({
            "attributeName": "tags",
            "relationalOperator": 7,
            "expressionType": 2,
            "expression": [{"id": tid} for tid in tag_ids],
        })

    if estimate_start_time_from is not None:
        conditions.append({
            "attributeName": "estimateStartTime",
            "relationalOperator": 4,  # >=
            "expressionType": 1,
            "expression": estimate_start_time_from,
        })

    if estimate_start_time_to is not None:
        conditions.append({
            "attributeName": "estimateStartTime",
            "relationalOperator": 6,  # <=
            "expressionType": 1,
            "expression": estimate_start_time_to,
        })

    if estimate_finish_time_from is not None:
        conditions.append({
            "attributeName": "estimateFinishTime",
            "relationalOperator": 4,  # >=
            "expressionType": 1,
            "expression": estimate_finish_time_from,
        })

    if estimate_finish_time_to is not None:
        conditions.append({
            "attributeName": "estimateFinishTime",
            "relationalOperator": 6,  # <=
            "expressionType": 1,
            "expression": estimate_finish_time_to,
        })

    return conditions


def searchIssues(
    assignees: str = None,
    user_group_ids: str = None,
    state_ids: str = None,
    type_ids: str = None,
    version_id: int = None,
    priority_ids: str = None,
    keyword: str = None,
    tag_ids: str = None,
    estimate_start_time_from: int = None,
    estimate_start_time_to: int = None,
    estimate_finish_time_from: int = None,
    estimate_finish_time_to: int = None,
    limit: int = 20,
    offset: int = 0,
) -> str:
    """
    按条件筛选任务（基于 JNPM 自定义查询引擎）。

    Args:
        assignees: 指派人用户 ID 列表，逗号分隔，如 "5536,5537"
        user_group_ids: 用户组 ID 列表，逗号分隔，如 "6230,6229"。
                        按指派人所属用户组筛选任务。已知组: 6230=服务端, 6229=客户端。
                        注意: 与 assignees 互斥，同时指定时以 user_group_ids 为准
        state_ids: 任务状态 ID 列表，逗号分隔。
                   常见状态 ID: 1=新建, 2=制作中, 7=制作完成, 3=验收完成, 9=测试中, 5=已关闭
                   具体 ID 请先通过 getIssue 查看返回的 workflow.issueStates 获取
        type_ids: 任务类型 ID 列表，逗号分隔，如 "1,2"。通过 getIssueTypes 获取
        version_id: 版本 ID，支持特殊值 -1(当前版本)/-2(上个版本)/-3(下个版本)
        priority_ids: 优先级 ID 列表，逗号分隔，如 "1,2"。通过 getIssuePriorities 获取
        keyword: 标题关键词搜索（会添加 title contains 条件）
        tag_ids: 标签 ID 列表，逗号分隔，如 "10,20"。通过 getTags 获取
        estimate_start_time_from: 预计开始时间起（毫秒时间戳）
        estimate_start_time_to: 预计开始时间止（毫秒时间戳）
        estimate_finish_time_from: 预计完成时间起（毫秒时间戳）
        estimate_finish_time_to: 预计完成时间止（毫秒时间戳）
        limit: 单页数据量，默认 20
        offset: 偏移量，默认 0

    Returns:
        查询结果，包含:
        - total: 符合条件的任务总数
        - entities: 任务列表
        - retainAttributes: 返回的属性元数据
    """
    try:
        _require_project_id()

        # 解析逗号分隔的 ID 列表
        parsed_assignees = [int(x.strip()) for x in assignees.split(",")] if assignees else None
        parsed_user_group_ids = [int(x.strip()) for x in user_group_ids.split(",")] if user_group_ids else None
        parsed_state_ids = [int(x.strip()) for x in state_ids.split(",")] if state_ids else None
        parsed_type_ids = [int(x.strip()) for x in type_ids.split(",")] if type_ids else None
        parsed_priority_ids = [int(x.strip()) for x in priority_ids.split(",")] if priority_ids else None
        parsed_tag_ids = [int(x.strip()) for x in tag_ids.split(",")] if tag_ids else None

        conditions = _build_query_conditions(
            assignee_ids=parsed_assignees,
            user_group_ids=parsed_user_group_ids,
            state_ids=parsed_state_ids,
            type_ids=parsed_type_ids,
            version_id=version_id,
            priority_ids=parsed_priority_ids,
            tag_ids=parsed_tag_ids,
            estimate_start_time_from=estimate_start_time_from,
            estimate_start_time_to=estimate_start_time_to,
            estimate_finish_time_from=estimate_finish_time_from,
            estimate_finish_time_to=estimate_finish_time_to,
        )

        # keyword -> title contains 条件
        if keyword:
            conditions.append({
                "attributeName": "title",
                "relationalOperator": 9,  # like/contains
                "expressionType": 1,
                "expression": keyword,
            })

        body = {
            "customQuery": {
                "targetEntity": "issue",
                "queryConditions": conditions,
                "sortConditions": [{"attributeName": "id", "sortType": 2}],  # 按 ID 降序
            },
            "projectId": int(JNPM_PROJECT_ID),
            "limit": limit,
            "offset": offset,
        }

        result = _jnpm_request("PUT", "v1/open-api/custom-queries/execute", json_body=body)
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getUserGroupMembers(group_id: int) -> str:
    """
    获取指定用户组的成员列表。
    通过查询当前版本中指派给该用户组的任务，提取去重后的指派人列表。
    已知组: 6230=服务端, 6229=客户端

    Args:
        group_id: 用户组 ID，可从 getUsers 返回的 userGroups 字段获取

    Returns:
        JSON 对象，包含:
        - groupId: 查询的用户组 ID
        - members: 组内成员列表，每条包含 id、username、fullName
        - total: 成员总数
        - note: 说明
    """
    try:
        _require_project_id()

        conditions = _build_query_conditions(
            user_group_ids=[group_id],
            version_id=-1,
        )
        all_issues = _search_all_issues(conditions, JNPM_PROJECT_ID)
        if isinstance(all_issues, dict) and "error" in all_issues:
            return json.dumps({"error": f"查询失败: {all_issues['error']}"}, ensure_ascii=False)

        # 提取去重的指派人
        seen = {}
        for issue in all_issues:
            assignee = issue.get("assignee", {})
            if isinstance(assignee, dict):
                uid = assignee.get("id")
                if uid and uid not in seen:
                    seen[uid] = {
                        "id": uid,
                        "username": assignee.get("username", assignee.get("name", "")),
                        "fullName": assignee.get("fullName", ""),
                    }

        members = sorted(seen.values(), key=lambda x: x.get("fullName", ""))

        return json.dumps({
            "groupId": group_id,
            "members": members,
            "total": len(members),
            "note": "基于当前版本有任务分配的成员，可能不含无任务的组成员",
        }, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getIssue(issue_id: int) -> str:
    """
    获取单个任务完整详情。

    Args:
        issue_id: 任务 ID

    Returns:
        完整任务信息
    """
    try:
        _require_project_id()
        result = _jnpm_request("GET", f"v1/open-api/projects/issues/{issue_id}", params={"projectId": JNPM_PROJECT_ID})
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def _summarize_issue_for_tree(issue, parent_id=None, depth=0, path=None):
    path = path or []
    issue_id = issue.get("id")
    parent = issue.get("parent") if isinstance(issue.get("parent"), dict) else {}
    type_obj = issue.get("type") if isinstance(issue.get("type"), dict) else {}
    state_obj = issue.get("state") if isinstance(issue.get("state"), dict) else {}
    version_obj = issue.get("version") if isinstance(issue.get("version"), dict) else {}
    assignee_obj = issue.get("assignee") if isinstance(issue.get("assignee"), dict) else {}
    return {
        "id": issue_id,
        "title": issue.get("title", ""),
        "parentId": parent_id or parent.get("id"),
        "parentTitle": parent.get("title", ""),
        "path": path + ([issue_id] if issue_id else []),
        "depth": depth,
        "type": {
            "id": type_obj.get("id"),
            "fullName": type_obj.get("fullName", type_obj.get("name", "")),
            "type": type_obj.get("type", ""),
        },
        "state": {
            "id": state_obj.get("id"),
            "fullName": state_obj.get("fullName", state_obj.get("name", "")),
            "type": state_obj.get("type", ""),
        },
        "version": {
            "id": version_obj.get("id"),
            "fullName": version_obj.get("fullName", version_obj.get("name", "")),
        },
        "assignee": {
            "id": assignee_obj.get("id"),
            "username": assignee_obj.get("username", assignee_obj.get("name", "")),
            "fullName": assignee_obj.get("fullName", ""),
        },
        "hasSubIssue": bool(issue.get("hasSubIssue")),
        "vcsCommitTimes": issue.get("vcsCommitTimes", 0),
        "firstVcsCommitTime": issue.get("firstVcsCommitTime"),
        "lastVcsCommitTime": issue.get("lastVcsCommitTime"),
    }


def _flatten_sub_issue_tree(issues, parent_id=None, depth=0, path=None, seen=None):
    if seen is None:
        seen = set()
    flat = []
    for issue in issues or []:
        if not isinstance(issue, dict):
            continue
        issue_id = issue.get("id")
        if issue_id in seen:
            continue
        seen.add(issue_id)
        summary = _summarize_issue_for_tree(issue, parent_id=parent_id, depth=depth, path=path or [])
        flat.append(summary)
        children = issue.get("subIssues") or []
        if children:
            flat.extend(_flatten_sub_issue_tree(
                children,
                parent_id=issue_id,
                depth=depth + 1,
                path=summary["path"],
                seen=seen,
            ))
    return flat


def _fetch_sub_issues(issue_id):
    return _jnpm_request(
        "GET",
        f"v1/open-api/projects/issues/{issue_id}/sub-issues",
        params={"projectId": JNPM_PROJECT_ID},
    )


def getIssueChildren(issue_id: int, recursive: bool = True, max_depth: int = 8) -> str:
    """
    Get child issues from the JNPM sub-issues API.

    Args:
        issue_id: Root issue id.
        recursive: When true, expand nested sub-issues until max_depth.
        max_depth: Maximum recursive depth. Default 8.

    Returns:
        JSON object with direct total, flattened children, and collection status.
    """
    try:
        _require_project_id()
        root_result = _fetch_sub_issues(issue_id)
        if isinstance(root_result, dict) and root_result.get("status") == "error":
            return json.dumps(root_result, ensure_ascii=False, default=str)

        direct_sub_issues = root_result.get("subIssues", []) if isinstance(root_result, dict) else []
        direct_total = root_result.get("total", len(direct_sub_issues)) if isinstance(root_result, dict) else len(direct_sub_issues)
        seen = set()
        children = _flatten_sub_issue_tree(direct_sub_issues, parent_id=issue_id, depth=1, path=[issue_id], seen=seen)
        expansion_failures = []
        depth_limited = []

        if recursive:
            index = 0
            while index < len(children):
                current = children[index]
                index += 1
                if current["depth"] >= max_depth:
                    depth_limited.append(current.get("id"))
                    continue
                child_id = current.get("id")
                if not child_id:
                    continue
                child_result = _fetch_sub_issues(child_id)
                if not isinstance(child_result, dict) or child_result.get("status") == "error":
                    expansion_failures.append({"issueId": child_id, "error": child_result})
                    continue
                nested = child_result.get("subIssues", []) or []
                if not nested:
                    continue
                children.extend(_flatten_sub_issue_tree(
                    nested,
                    parent_id=child_id,
                    depth=current["depth"] + 1,
                    path=current["path"],
                    seen=seen,
                ))

        direct_complete = direct_total == len(direct_sub_issues)
        recursive_complete = direct_complete and not expansion_failures and not depth_limited
        result = {
            "rootIssueId": issue_id,
            "method": "sub_issues_api",
            "directTotal": direct_total,
            "directCollected": len(direct_sub_issues),
            "recursive": recursive,
            "maxDepth": max_depth,
            "collectedCount": len(children),
            "directComplete": direct_complete,
            "recursiveComplete": recursive_complete if recursive else None,
            "complete": recursive_complete if recursive else direct_complete,
            "expansionFailures": expansion_failures,
            "depthLimitedIssueIds": [item for item in depth_limited if item is not None],
            "children": children,
        }
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getIssueVcsRecords(issue_id: int, limit: int = 10000, offset: int = 0) -> str:
    """
    Get JNPM VCS submission records for one issue.

    Args:
        issue_id: Issue id.
        limit: Page size. JNPM allows values below 10000.
        offset: Page offset.

    Returns:
        JSON object containing records and total.
    """
    try:
        _require_project_id()
        result = _jnpm_request(
            "GET",
            f"v1/open-api/projects/issues/{issue_id}/vcs-records",
            params={
                "projectId": JNPM_PROJECT_ID,
                "limit": limit,
                "offset": offset,
            },
        )
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getIssueComments(issue_id: int, page: int = 1, page_size: int = 20) -> str:
    """
    按接口原顺序对本次取回的评论列表做本地分页。

    Args:
        issue_id: 任务 ID
        page: 页码，默认 1
        page_size: 每页数量，默认 20

    Returns:
        CLI 的 data 为当前页数组，顶层 total 为本次取回的评论条数。
    """
    if page < 1 or page_size < 1:
        raise CliArgumentError("page 和 page_size 必须是正整数")
    _require_project_id()
    # The comments endpoint ignores page/pageSize and limit/offset.
    comments = _jnpm_request(
        "GET", f"v1/open-api/projects/issues/{issue_id}/comments",
        params={"projectId": JNPM_PROJECT_ID},
    )
    if isinstance(comments, dict) and ("error" in comments or comments.get("status") == "error"):
        raise CliApiError(str(comments.get("error") or "JNPM 评论查询失败"))
    if not isinstance(comments, list) or not all(isinstance(item, dict) for item in comments):
        raise CliApiError("JNPM 评论响应不是预期的评论数组")
    start = (page - 1) * page_size
    return json.dumps({"comments": comments[start:start + page_size], "total": len(comments)}, ensure_ascii=False)


def uploadAttachment(file_path: str) -> str:
    """
    上传附件文件到 JNPM，返回附件信息（含外链 URL）。

    Args:
        file_path: 本地文件绝对路径

    Returns:
        附件信息，包含 id、fullName、url、creator、createTime
    """
    if not os.path.isfile(file_path):
        return json.dumps({"error": f"文件不存在: {file_path}", "status": "error"}, ensure_ascii=False)

    url = JNPM_API_BASE_URL + "v1/open-api/attachments"
    headers = {
        "PRIVATE-TOKEN": project_config.get_jnpm_token(),
    }
    try:
        with open(file_path, "rb") as f:
            files = {"attachment": (os.path.basename(file_path), f)}
            resp = requests.post(url, headers=headers, files=files, allow_redirects=False, timeout=60)
    except requests.RequestException as exc:
        raise jnpm_safe_write.JnpmMutationUnknownError(
            f"attachment response was lost; mutation state is unknown: {type(exc).__name__}"
        ) from exc
    except OSError as exc:
        return json.dumps({"error": f"无法读取附件: {exc}", "status": "error"}, ensure_ascii=False)

    if resp.status_code >= 500:
        raise jnpm_safe_write.JnpmMutationUnknownError(
            f"attachment HTTP {resp.status_code}; mutation state is unknown"
        )
    if resp.status_code < 200 or resp.status_code >= 300:
        return json.dumps({"error": f"HTTP {resp.status_code}", "status": "error"}, ensure_ascii=False)

    try:
        data = resp.json()
    except ValueError as exc:
        raise jnpm_safe_write.JnpmMutationUnknownError(
            "attachment received success HTTP but response was not JSON"
        ) from exc
    error_code = data.get("errorCode")
    if error_code is not None and error_code != 0:
        return json.dumps({"error": data.get("errorMessage", f"errorCode={error_code}"), "status": "error"}, ensure_ascii=False)

    result = data.get("payload", data)
    if not isinstance(result, dict) or not result.get("id") or not result.get("url"):
        raise jnpm_safe_write.JnpmMutationUnknownError(
            "attachment returned success but no verifiable id/url; mutation state is unknown"
        )
    return json.dumps(result, ensure_ascii=False, default=str)


def addIssueComment(issue_id: int, content: str) -> str:
    """
    给任务添加评论。

    Args:
        issue_id: 任务 ID
        content: 评论内容（支持 HTML 格式，可包含 <img src="url"> 嵌入图片）

    Returns:
        创建的评论信息
    """
    try:
        _require_project_id()
        result = _jnpm_request(
            "POST",
            f"v1/open-api/projects/issues/{issue_id}/comments",
            params={"projectId": JNPM_PROJECT_ID},
            json_body={"content": content},
        )
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def updateIssue(
    issue_id: int,
    title: str = None,
    description: str = None,
    state_id: int = None,
    type_id: int = None,
    version_id: int = None,
    priority_id: int = None,
    assignee_id: int = None,
    estimate_time: float = None,
    custom_attributes: list[dict] = None,
    change_description: str = None,
) -> str:
    """
    更新任务字段（标题、描述、状态、类型、版本、优先级、指派人等）。

    只需传入要修改的字段，未传的字段保持不变。

    Args:
        issue_id: 任务 ID
        title: 新标题
        description: 新描述（HTML）
        state_id: 新状态 ID（1=新建, 2=制作中, 7=制作完成, 14=待修复, 15=修复中, 16=修复完成, 18=Bug关闭 等）
        type_id: 新类型 ID（通过 getIssueTypes 获取）
        version_id: 新版本 ID（-1=当前版本, -2=上个版本, -3=下个版本）
        priority_id: 新优先级 ID（通过 getIssuePriorities 获取）
        assignee_id: 新指派人用户 ID
        estimate_time: 预估工时（小时）
        custom_attributes: 自定义字段列表，例如验收人 verifier
        change_description: 变更说明

    Returns:
        更新后的任务信息
    """
    try:
        _require_project_id()
        body = {}
        if title is not None:
            body["title"] = title
        if description is not None:
            body["description"] = description
        if state_id is not None:
            body["stateId"] = state_id
        if type_id is not None:
            body["typeId"] = type_id
        if version_id is not None:
            body["versionId"] = version_id
        if priority_id is not None:
            body["priorityId"] = priority_id
        if assignee_id is not None:
            body["assigneeId"] = assignee_id
        if estimate_time is not None:
            body["estimateTime"] = estimate_time
        if custom_attributes is not None:
            body["customAttributes"] = custom_attributes
        if change_description is not None:
            body["changeDescription"] = change_description
        if not body:
            return json.dumps({"error": "至少需要传入一个要修改的字段", "status": "error"}, ensure_ascii=False)
        result = _jnpm_request(
            "PATCH",
            f"v1/open-api/projects/issues/{issue_id}",
            params={"projectId": JNPM_PROJECT_ID},
            json_body=body,
        )
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def batchUpdateIssues(
    ids: list[int],
    state_id: int = None,
    version_id: int = None,
    priority_id: int = None,
    assignee_id: int = None,
) -> str:
    """
    批量更新多个任务的状态、版本、优先级或指派人。

    Args:
        ids: 任务 ID 列表
        state_id: 新状态 ID
        version_id: 新版本 ID
        priority_id: 新优先级 ID
        assignee_id: 新指派人用户 ID

    Returns:
        更新结果
    """
    try:
        _require_project_id()
        body: dict = {"ids": ids}
        if state_id is not None:
            body["stateId"] = state_id
        if version_id is not None:
            body["versionId"] = version_id
        if priority_id is not None:
            body["priorityId"] = priority_id
        if assignee_id is not None:
            body["assigneeId"] = assignee_id
        if len(body) <= 1:
            return json.dumps({"error": "至少需要传入一个要修改的字段", "status": "error"}, ensure_ascii=False)
        result = _jnpm_request(
            "PATCH",
            f"v1/open-api/projects/issues",
            params={"projectId": JNPM_PROJECT_ID},
            json_body=body,
        )
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


# =============================================================================
# 聚合视图工具
# =============================================================================

# 需求类状态排序
_DEMAND_STATE_ORDER = {"新建": 0, "制作中": 1, "制作完成": 2, "测试中": 3, "验收中": 4, "验收完成": 5}
# Bug 类状态排序
_BUG_STATE_ORDER = {"待修复": 0, "修复中": 1, "修复完成": 2, "Bug关闭": 3}


def _extract_description(desc):
    """从 Quill Delta JSON 格式的 description 中提取纯文本摘要（最多100字符）。"""
    if not desc:
        return ""
    try:
        if isinstance(desc, str):
            data = json.loads(desc)
        else:
            data = desc
        ops = data.get("ops", []) if isinstance(data, dict) else []
        texts = []
        for op in ops:
            insert = op.get("insert", "")
            if isinstance(insert, str):
                texts.append(insert)
        full = "".join(texts).strip()
        import re
        full = re.sub(r'\s+', ' ', full)
        return full[:100]
    except Exception:
        if isinstance(desc, str):
            return desc[:100]
        return ""


def _search_all_issues(conditions, project_id):
    """分页搜索，返回所有匹配的任务。"""
    all_entities = []
    offset = 0
    limit = 50
    while True:
        body = {
            "customQuery": {
                "targetEntity": "issue",
                "queryConditions": conditions,
                "sortConditions": [{"attributeName": "id", "sortType": 2}],
            },
            "projectId": int(project_id),
            "limit": limit,
            "offset": offset,
        }
        result = _jnpm_request("PUT", "v1/open-api/custom-queries/execute", json_body=body)
        if isinstance(result, dict) and "error" in result:
            return result
        entities = result.get("entities", [])
        total = result.get("total", 0)
        all_entities.extend(entities)
        if len(all_entities) >= total or not entities:
            break
        offset += limit
    return all_entities


def _get_name(obj, fallback="?"):
    if isinstance(obj, dict):
        return obj.get("fullName", obj.get("name", fallback))
    return str(obj) if obj else fallback


def getMyWeeklyReport() -> str:
    """
    获取我的当前版本有效任务报告。

    自动完成以下步骤：
    1. 获取当前用户
    2. 查询当前版本信息（获取版本时间范围）
    3. 搜索当前版本（version_id=-1）分配给我的所有任务
    4. 过滤：移除分组单；移除已完成/已关闭但实际完成时间不在版本周期内的历史任务
    5. 分类为 Demand（需求）和 Bug
    6. 按状态排序
    7. 获取每条任务详情（含描述摘要）

    Returns:
        JSON 对象，包含 user, versionRange, versionName, demand, bug
    """
    try:
        _require_project_id()

        # Step 1: 获取当前用户
        user = _jnpm_request("GET", "v1/open-api/users/current")
        if isinstance(user, dict) and "error" in user:
            return json.dumps({"error": f"获取用户失败: {user['error']}"}, ensure_ascii=False)
        my_id = user.get("id")
        my_name = user.get("fullName", user.get("username", "?"))

        # Step 2: 查询当前版本信息
        versions = _jnpm_request("GET", f"v1/open-api/projects/{JNPM_PROJECT_ID}/versions", params={"status": "using"})
        if isinstance(versions, dict) and "versions" in versions:
            versions = versions["versions"]
        version_start_ms = None
        version_end_ms = None
        version_name = "?"
        version_range = "?"
        if isinstance(versions, list) and versions:
            current_version = versions[0]
            version_name = current_version.get("fullName", current_version.get("name", "?"))
            version_start_ms = current_version.get("estimateStartTime")
            version_end_ms = current_version.get("estimateEndTime")
            if version_start_ms and version_end_ms:
                start_str = datetime.fromtimestamp(version_start_ms / 1000).strftime('%Y-%m-%d')
                end_str = datetime.fromtimestamp(version_end_ms / 1000).strftime('%Y-%m-%d')
                version_range = f"{start_str} ~ {end_str}"

        # Step 3: 搜索当前版本分配给我的所有任务
        conditions = _build_query_conditions(assignee_ids=[my_id], version_id=-1)
        all_issues = _search_all_issues(conditions, JNPM_PROJECT_ID)
        if isinstance(all_issues, dict) and "error" in all_issues:
            return json.dumps({"error": f"搜索任务失败: {all_issues['error']}"}, ensure_ascii=False)

        if version_name == "?" and all_issues:
            v = all_issues[0].get("version")
            if isinstance(v, dict):
                version_name = v.get("fullName", v.get("name", "?"))
                if not version_start_ms:
                    version_start_ms = v.get("estimateStartTime")
                if not version_end_ms:
                    version_end_ms = v.get("estimateEndTime")
                if version_start_ms and version_end_ms and version_range == "?":
                    start_str = datetime.fromtimestamp(version_start_ms / 1000).strftime('%Y-%m-%d')
                    end_str = datetime.fromtimestamp(version_end_ms / 1000).strftime('%Y-%m-%d')
                    version_range = f"{start_str} ~ {end_str}"

        # Step 4: 过滤
        filtered = []
        for issue in all_issues:
            type_obj = issue.get("type", {})
            type_name = _get_name(type_obj) if isinstance(type_obj, dict) else ""
            if "分组单" in type_name:
                continue
            state_name = _get_name(issue.get("state"))
            is_done = any(kw in state_name for kw in ("完成", "关闭"))
            if is_done and version_start_ms and version_end_ms:
                finish_time = issue.get("finishTime")
                if not finish_time or not (version_start_ms <= finish_time <= version_end_ms):
                    continue
            filtered.append(issue)

        # Step 5: 分类 Demand vs Bug
        demands = []
        bugs = []
        for issue in filtered:
            type_obj = issue.get("type", {})
            type_category = type_obj.get("type", "") if isinstance(type_obj, dict) else ""
            if type_category == "bug":
                bugs.append(issue)
            else:
                demands.append(issue)

        # Step 6: 排序
        def sort_key_demand(issue):
            state_name = _get_name(issue.get("state"))
            state_order = _DEMAND_STATE_ORDER.get(state_name, 99)
            prio_id = 0
            prio = issue.get("priority")
            if isinstance(prio, dict):
                prio_id = prio.get("id", 0)
            return (state_order, -prio_id)

        def sort_key_bug(issue):
            state_name = _get_name(issue.get("state"))
            state_order = _BUG_STATE_ORDER.get(state_name, 99)
            prio_id = 0
            prio = issue.get("priority")
            if isinstance(prio, dict):
                prio_id = prio.get("id", 0)
            return (state_order, -prio_id)

        demands.sort(key=sort_key_demand)
        bugs.sort(key=sort_key_bug)

        # Step 7: 获取每条任务详情并构建精简输出
        def build_issue_info(issue):
            issue_id = issue.get("id")
            detail = _jnpm_request("GET", f"v1/open-api/projects/issues/{issue_id}",
                                   params={"projectId": JNPM_PROJECT_ID})
            desc = ""
            if isinstance(detail, dict) and "error" not in detail:
                desc = _extract_description(detail.get("description"))
            prio = issue.get("priority", {})
            prio_id = prio.get("id", 0) if isinstance(prio, dict) else 0
            prio_name = _get_name(prio)
            type_obj = issue.get("type", {})
            type_name = _get_name(type_obj)
            state_name = _get_name(issue.get("state"))
            est = issue.get("estimateTime")
            return {
                "id": issue_id, "title": issue.get("title", ""),
                "stateName": state_name, "estimateTime": est,
                "typeName": type_name, "priorityId": prio_id,
                "priorityName": prio_name, "description": desc,
            }

        def build_grouped(issues, state_order_map):
            groups = {}
            for issue in issues:
                state_name = _get_name(issue.get("state"))
                if state_name not in groups:
                    groups[state_name] = []
                groups[state_name].append(build_issue_info(issue))
            sorted_groups = []
            for state_name, order in sorted(state_order_map.items(), key=lambda x: x[1]):
                if state_name in groups:
                    items = groups.pop(state_name)
                    est_sum = sum(i["estimateTime"] or 0 for i in items)
                    sorted_groups.append({"state": state_name, "count": len(items), "estimateSum": round(est_sum, 1), "issues": items})
            for state_name, items in groups.items():
                est_sum = sum(i["estimateTime"] or 0 for i in items)
                sorted_groups.append({"state": state_name, "count": len(items), "estimateSum": round(est_sum, 1), "issues": items})
            return sorted_groups

        demand_groups = build_grouped(demands, _DEMAND_STATE_ORDER)
        bug_groups = build_grouped(bugs, _BUG_STATE_ORDER)
        demand_total_est = round(sum(g["estimateSum"] for g in demand_groups), 1)

        report = {
            "user": {"id": my_id, "fullName": my_name},
            "versionRange": version_range, "versionName": version_name,
            "demand": {"count": len(demands), "totalEstimate": demand_total_est, "groups": demand_groups},
            "bug": {"count": len(bugs), "groups": bug_groups},
        }
        return json.dumps(report, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getTeamVersionReport(group_id: int = None, version_id: int = -1) -> str:
    """
    获取团队指定版本有效任务报告。

    Args:
        group_id: 用户组 ID，可选。不传时自动取当前用户所属的第一个用户组。
                  已知组: 6230=服务端, 6229=客户端
        version_id: 版本 ID，默认 -1（当前版本）。支持 -2(上个版本), -3(下个版本)

    Returns:
        JSON 对象，包含 user, groupId, groupName, versionRange, versionName,
        teamSummary, members, evenness
    """
    import statistics

    try:
        _require_project_id()

        user = _jnpm_request("GET", "v1/open-api/users/current")
        if isinstance(user, dict) and "error" in user:
            return json.dumps({"error": f"获取用户失败: {user['error']}"}, ensure_ascii=False)
        my_id = user.get("id")
        my_name = user.get("fullName", user.get("username", "?"))

        resolved_group_id = group_id
        group_name = "?"
        if not resolved_group_id:
            user_groups = user.get("userGroups", [])
            if user_groups:
                resolved_group_id = user_groups[0].get("id")
                group_name = user_groups[0].get("fullName", user_groups[0].get("name", "?"))
            else:
                return json.dumps({"error": "当前用户未加入任何用户组，请手动指定 group_id"}, ensure_ascii=False)
        else:
            user_groups = user.get("userGroups", [])
            for ug in user_groups:
                if ug.get("id") == resolved_group_id:
                    group_name = ug.get("fullName", ug.get("name", "?"))
                    break
            if group_name == "?":
                group_name = f"组{resolved_group_id}"

        # 查询版本信息
        all_versions = _jnpm_request("GET", f"v1/open-api/projects/{JNPM_PROJECT_ID}/versions")
        if isinstance(all_versions, dict) and "error" in all_versions:
            return json.dumps({"error": f"获取版本失败: {all_versions['error']}"}, ensure_ascii=False)
        if isinstance(all_versions, dict) and "versions" in all_versions:
            all_versions = all_versions["versions"]
        items = all_versions if isinstance(all_versions, list) else []

        current_idx = None
        for i, v in enumerate(items):
            if v.get("current"):
                current_idx = i
                break
        if current_idx is None:
            for i, v in enumerate(items):
                if v.get("status") == "using":
                    current_idx = i
                    break

        target_version = None
        query_version_id = version_id
        if version_id > 0:
            for v in items:
                if v.get("id") == version_id:
                    target_version = v
                    break
        elif current_idx is not None:
            if version_id == -1:
                target_version = items[current_idx]
            elif version_id == -2:
                for i in range(current_idx - 1, -1, -1):
                    if items[i].get("estimateStartTime") and items[i].get("estimateEndTime"):
                        target_version = items[i]
                        break
            elif version_id == -3:
                for i in range(current_idx + 1, len(items)):
                    if items[i].get("estimateStartTime") and items[i].get("estimateEndTime"):
                        target_version = items[i]
                        break

        version_start_ms = None
        version_end_ms = None
        version_name = "?"
        version_range = "?"
        if target_version:
            query_version_id = target_version["id"]
            version_name = target_version.get("fullName", target_version.get("name", "?"))
            version_start_ms = target_version.get("estimateStartTime")
            version_end_ms = target_version.get("estimateEndTime")
            if version_start_ms and version_end_ms:
                start_str = datetime.fromtimestamp(version_start_ms / 1000).strftime('%Y-%m-%d')
                end_str = datetime.fromtimestamp(version_end_ms / 1000).strftime('%Y-%m-%d')
                version_range = f"{start_str} ~ {end_str}"

        conditions = _build_query_conditions(user_group_ids=[resolved_group_id], version_id=query_version_id)
        all_issues = _search_all_issues(conditions, JNPM_PROJECT_ID)
        if isinstance(all_issues, dict) and "error" in all_issues:
            return json.dumps({"error": f"搜索任务失败: {all_issues['error']}"}, ensure_ascii=False)

        if version_name == "?" and all_issues:
            v = all_issues[0].get("version")
            if isinstance(v, dict):
                version_name = v.get("fullName", v.get("name", "?"))
                if not version_start_ms:
                    version_start_ms = v.get("estimateStartTime")
                if not version_end_ms:
                    version_end_ms = v.get("estimateEndTime")
                if version_start_ms and version_end_ms and version_range == "?":
                    start_str = datetime.fromtimestamp(version_start_ms / 1000).strftime('%Y-%m-%d')
                    end_str = datetime.fromtimestamp(version_end_ms / 1000).strftime('%Y-%m-%d')
                    version_range = f"{start_str} ~ {end_str}"

        # 过滤
        filtered = []
        for issue in all_issues:
            type_obj = issue.get("type", {})
            type_name = _get_name(type_obj) if isinstance(type_obj, dict) else ""
            if "分组单" in type_name:
                continue
            state_name = _get_name(issue.get("state"))
            is_done = any(kw in state_name for kw in ("完成", "关闭"))
            if is_done and version_start_ms and version_end_ms:
                finish_time = issue.get("finishTime")
                if not finish_time or not (version_start_ms <= finish_time <= version_end_ms):
                    continue
            filtered.append(issue)

        # 按指派人分组
        by_person = {}
        for issue in filtered:
            assignee = issue.get("assignee", {})
            if not isinstance(assignee, dict):
                continue
            uid = assignee.get("id", 0)
            if uid not in by_person:
                by_person[uid] = {"id": uid, "fullName": assignee.get("fullName", assignee.get("name", "?")), "issues": []}
            by_person[uid]["issues"].append(issue)

        def build_person_report(person_data):
            issues = person_data["issues"]
            demands = [i for i in issues if (i.get("type", {}).get("type", "") if isinstance(i.get("type"), dict) else "") != "bug"]
            bugs = [i for i in issues if (i.get("type", {}).get("type", "") if isinstance(i.get("type"), dict) else "") == "bug"]
            demands.sort(key=lambda i: (_DEMAND_STATE_ORDER.get(_get_name(i.get("state")), 99), -(i.get("priority", {}).get("id", 0) if isinstance(i.get("priority"), dict) else 0)))
            bugs.sort(key=lambda i: (_BUG_STATE_ORDER.get(_get_name(i.get("state")), 99), -(i.get("priority", {}).get("id", 0) if isinstance(i.get("priority"), dict) else 0)))

            def build_issue_brief(issue):
                prio = issue.get("priority", {})
                prio_id = prio.get("id", 0) if isinstance(prio, dict) else 0
                return {"id": issue.get("id"), "title": issue.get("title", ""), "stateName": _get_name(issue.get("state")),
                        "estimateTime": issue.get("estimateTime"), "typeName": _get_name(issue.get("type")), "priorityId": prio_id}

            def group_by_state(issue_list, state_order_map):
                groups = {}
                for issue in issue_list:
                    sn = _get_name(issue.get("state"))
                    if sn not in groups:
                        groups[sn] = []
                    groups[sn].append(build_issue_brief(issue))
                sorted_groups = []
                for sn, order in sorted(state_order_map.items(), key=lambda x: x[1]):
                    if sn in groups:
                        items = groups.pop(sn)
                        est_sum = sum(i["estimateTime"] or 0 for i in items)
                        sorted_groups.append({"state": sn, "count": len(items), "estimateSum": round(est_sum, 1), "issues": items})
                for sn, items in groups.items():
                    est_sum = sum(i["estimateTime"] or 0 for i in items)
                    sorted_groups.append({"state": sn, "count": len(items), "estimateSum": round(est_sum, 1), "issues": items})
                return sorted_groups

            demand_groups = group_by_state(demands, _DEMAND_STATE_ORDER)
            bug_groups = group_by_state(bugs, _BUG_STATE_ORDER)
            demand_est = round(sum(g["estimateSum"] for g in demand_groups), 1)
            bug_est = round(sum(g["estimateSum"] for g in bug_groups), 1)
            return {
                "id": person_data["id"], "fullName": person_data["fullName"],
                "totalIssues": len(issues), "totalEstimate": round(demand_est + bug_est, 1),
                "demand": {"count": len(demands), "estimate": demand_est, "groups": demand_groups},
                "bug": {"count": len(bugs), "estimate": bug_est, "groups": bug_groups},
            }

        members = [build_person_report(p) for p in by_person.values()]
        members.sort(key=lambda m: m["totalEstimate"], reverse=True)

        team_total_issues = len(filtered)
        team_demand_count = sum(m["demand"]["count"] for m in members)
        team_bug_count = sum(m["bug"]["count"] for m in members)
        team_demand_est = round(sum(m["demand"]["estimate"] for m in members), 1)
        team_bug_est = round(sum(m["bug"]["estimate"] for m in members), 1)
        team_total_est = round(team_demand_est + team_bug_est, 1)

        # 均衡性分析
        estimates = [m["totalEstimate"] for m in members]
        n = len(estimates)
        mean_est = round(sum(estimates) / n, 1) if n > 0 else 0
        std_est = round(statistics.pstdev(estimates), 1) if n > 1 else 0
        cv = round(std_est / mean_est, 2) if mean_est > 0 else 0
        overloaded = []
        underloaded = []
        for m in members:
            if mean_est > 0:
                ratio = round(m["totalEstimate"] / mean_est, 1)
                if ratio > 1.5:
                    overloaded.append({"fullName": m["fullName"], "estimate": m["totalEstimate"], "ratio": ratio})
                elif ratio < 0.5:
                    underloaded.append({"fullName": m["fullName"], "estimate": m["totalEstimate"], "ratio": ratio})
        rating = "均衡" if cv < 0.3 else ("轻度不均" if cv < 0.6 else "严重不均")
        tasks_with_estimate = sum(1 for issue in filtered if (issue.get("estimateTime") or 0) > 0)
        estimate_coverage_pct = round(tasks_with_estimate / team_total_issues * 100, 1) if team_total_issues > 0 else 0

        report = {
            "user": {"id": my_id, "fullName": my_name},
            "groupId": resolved_group_id, "groupName": group_name,
            "versionRange": version_range, "versionName": version_name,
            "teamSummary": {
                "totalIssues": team_total_issues, "totalEstimate": team_total_est,
                "demandCount": team_demand_count, "demandEstimate": team_demand_est,
                "bugCount": team_bug_count, "bugEstimate": team_bug_est,
                "memberCount": len(members), "tasksWithEstimate": tasks_with_estimate,
                "estimateCoveragePct": estimate_coverage_pct,
            },
            "members": members,
            "evenness": {"mean": mean_est, "stddev": std_est, "cv": cv, "rating": rating, "overloaded": overloaded, "underloaded": underloaded},
        }
        return json.dumps(report, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getTeamWorkloadForecast(group_id: int = None, version_count: int = 3) -> str:
    """
    获取团队未来多版本工作量预测与分配均衡性分析。

    Args:
        group_id: 用户组 ID，可选。不传时自动取当前用户所属的第一个用户组。
        version_count: 要分析的版本数（含当前版本），默认 3

    Returns:
        JSON 对象，包含 versions, perMember, evenness, utilization
    """
    import statistics

    try:
        _require_project_id()

        user = _jnpm_request("GET", "v1/open-api/users/current")
        if isinstance(user, dict) and "error" in user:
            return json.dumps({"error": f"获取用户失败: {user['error']}"}, ensure_ascii=False)
        my_id = user.get("id")
        my_name = user.get("fullName", user.get("username", "?"))

        resolved_group_id = group_id
        group_name = "?"
        if not resolved_group_id:
            user_groups = user.get("userGroups", [])
            if user_groups:
                resolved_group_id = user_groups[0].get("id")
                group_name = user_groups[0].get("fullName", user_groups[0].get("name", "?"))
            else:
                return json.dumps({"error": "当前用户未加入任何用户组，请手动指定 group_id"}, ensure_ascii=False)
        else:
            user_groups = user.get("userGroups", [])
            for ug in user_groups:
                if ug.get("id") == resolved_group_id:
                    group_name = ug.get("fullName", ug.get("name", "?"))
                    break
            if group_name == "?":
                group_name = f"组{resolved_group_id}"

        all_versions = _jnpm_request("GET", f"v1/open-api/projects/{JNPM_PROJECT_ID}/versions")
        if isinstance(all_versions, dict) and "error" in all_versions:
            return json.dumps({"error": f"获取版本失败: {all_versions['error']}"}, ensure_ascii=False)
        if isinstance(all_versions, dict) and "versions" in all_versions:
            all_versions = all_versions["versions"]
        items = all_versions if isinstance(all_versions, list) else []

        current_idx = None
        for i, v in enumerate(items):
            if v.get("current"):
                current_idx = i
                break
        if current_idx is None:
            for i, v in enumerate(items):
                if v.get("status") == "using":
                    current_idx = i
                    break
        if current_idx is None:
            return json.dumps({"error": "未找到当前版本"}, ensure_ascii=False)

        target_versions = []
        idx = current_idx
        while len(target_versions) < version_count and idx < len(items):
            v = items[idx]
            if v.get("estimateStartTime") and v.get("estimateEndTime"):
                target_versions.append(v)
            idx += 1
        if not target_versions:
            return json.dumps({"error": "未找到有效版本"}, ensure_ascii=False)

        MS_PER_DAY = 86400000
        version_data = []
        for v in target_versions:
            vid = v["id"]
            v_name = v.get("fullName", str(vid))
            v_start = v.get("estimateStartTime", 0)
            v_end = v.get("estimateEndTime", 0)
            cal_days = round((v_end - v_start) / MS_PER_DAY, 1) if v_start and v_end else 0
            work_days = round(cal_days * 5 / 7, 1)
            start_str = datetime.fromtimestamp(v_start / 1000).strftime('%Y-%m-%d') if v_start else "?"
            end_str = datetime.fromtimestamp(v_end / 1000).strftime('%Y-%m-%d') if v_end else "?"
            conditions = _build_query_conditions(user_group_ids=[resolved_group_id], version_id=vid)
            issues = _search_all_issues(conditions, JNPM_PROJECT_ID)
            if isinstance(issues, dict) and "error" in issues:
                issues = []
            issues = [iss for iss in issues if "分组单" not in _get_name(iss.get("type", {}))]
            version_data.append({"versionId": vid, "versionName": v_name, "dateRange": f"{start_str} ~ {end_str}",
                                 "calendarDays": cal_days, "workDays": work_days, "issues": issues})

        all_members = {}
        for vd in version_data:
            for iss in vd["issues"]:
                assignee = iss.get("assignee", {})
                if isinstance(assignee, dict) and assignee.get("id"):
                    uid = assignee["id"]
                    if uid not in all_members:
                        all_members[uid] = assignee.get("fullName", assignee.get("name", "?"))
        member_ids = sorted(all_members.keys())

        per_member = {}
        for uid in member_ids:
            per_member[uid] = {"id": uid, "fullName": all_members[uid], "versions": [], "totalTasks": 0, "totalEstimate": 0}

        for vd in version_data:
            person_agg = {uid: {"tasks": 0, "estimate": 0, "demandTasks": 0, "bugTasks": 0} for uid in member_ids}
            for iss in vd["issues"]:
                assignee = iss.get("assignee", {})
                uid = assignee.get("id") if isinstance(assignee, dict) else None
                if uid not in person_agg:
                    continue
                person_agg[uid]["tasks"] += 1
                est = iss.get("estimateTime") or 0
                person_agg[uid]["estimate"] += est
                type_cat = iss.get("type", {}).get("type", "") if isinstance(iss.get("type"), dict) else ""
                if type_cat == "bug":
                    person_agg[uid]["bugTasks"] += 1
                else:
                    person_agg[uid]["demandTasks"] += 1
            for uid in member_ids:
                agg = person_agg[uid]
                est_rounded = round(agg["estimate"], 1)
                per_member[uid]["versions"].append({"versionName": vd["versionName"], "tasks": agg["tasks"],
                                                    "estimate": est_rounded, "demandTasks": agg["demandTasks"], "bugTasks": agg["bugTasks"]})
                per_member[uid]["totalTasks"] += agg["tasks"]
                per_member[uid]["totalEstimate"] += est_rounded
        for uid in member_ids:
            per_member[uid]["totalEstimate"] = round(per_member[uid]["totalEstimate"], 1)
        members_list = sorted(per_member.values(), key=lambda m: m["totalEstimate"], reverse=True)

        evenness = []
        for vi, vd in enumerate(version_data):
            estimates = [per_member[uid]["versions"][vi]["estimate"] for uid in member_ids]
            n = len(estimates)
            mean_est = round(sum(estimates) / n, 1) if n > 0 else 0
            std_est = round(statistics.pstdev(estimates), 1) if n > 1 else 0
            cv = round(std_est / mean_est, 2) if mean_est > 0 else 0
            overloaded = []
            underloaded = []
            for uid in member_ids:
                est = per_member[uid]["versions"][vi]["estimate"]
                if mean_est > 0:
                    ratio = round(est / mean_est, 1)
                    if ratio > 1.5:
                        overloaded.append({"fullName": all_members[uid], "estimate": est, "ratio": ratio})
                    elif ratio < 0.5:
                        underloaded.append({"fullName": all_members[uid], "estimate": est, "ratio": ratio})
            rating = "均衡" if cv < 0.3 else ("轻度不均" if cv < 0.6 else "严重不均")
            evenness.append({"versionName": vd["versionName"], "mean": mean_est, "stddev": std_est, "cv": cv,
                             "rating": rating, "overloaded": overloaded, "underloaded": underloaded})

        utilization = []
        for vi, vd in enumerate(version_data):
            total_est = round(sum(per_member[uid]["versions"][vi]["estimate"] for uid in member_ids), 1)
            total_tasks = sum(per_member[uid]["versions"][vi]["tasks"] for uid in member_ids)
            capacity = round(vd["workDays"] * len(member_ids), 1)
            util_pct = round(total_est / capacity * 100, 1) if capacity > 0 else 0
            utilization.append({"versionName": vd["versionName"], "dateRange": vd["dateRange"], "workDays": vd["workDays"],
                                "teamCapacity": capacity, "totalEstimate": total_est, "totalTasks": total_tasks, "utilizationPct": util_pct})

        report = {
            "user": {"id": my_id, "fullName": my_name}, "groupId": resolved_group_id, "groupName": group_name,
            "versions": [{"versionName": vd["versionName"], "dateRange": vd["dateRange"], "calendarDays": vd["calendarDays"],
                          "workDays": vd["workDays"], "totalTasks": len(vd["issues"])} for vd in version_data],
            "perMember": members_list, "evenness": evenness, "utilization": utilization,
        }
        return json.dumps(report, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


def getTeamEstimationReport(group_id: int = None, version_id: int = -1) -> str:
    """
    获取团队估时准确度分析报告。

    Args:
        group_id: 用户组 ID，可选。不传时自动取当前用户所属的第一个用户组。
        version_id: 版本 ID，默认 -1（当前版本）。支持 -2（上个版本）

    Returns:
        JSON 对象，包含 overview, members（每人含 tasks 列表和偏差统计）
    """
    try:
        _require_project_id()

        user = _jnpm_request("GET", "v1/open-api/users/current")
        if isinstance(user, dict) and "error" in user:
            return json.dumps({"error": f"获取用户失败: {user['error']}"}, ensure_ascii=False)
        my_id = user.get("id")
        my_name = user.get("fullName", user.get("username", "?"))

        resolved_group_id = group_id
        group_name = "?"
        if not resolved_group_id:
            user_groups = user.get("userGroups", [])
            if user_groups:
                resolved_group_id = user_groups[0].get("id")
                group_name = user_groups[0].get("fullName", user_groups[0].get("name", "?"))
            else:
                return json.dumps({"error": "当前用户未加入任何用户组，请手动指定 group_id"}, ensure_ascii=False)
        else:
            user_groups = user.get("userGroups", [])
            for ug in user_groups:
                if ug.get("id") == resolved_group_id:
                    group_name = ug.get("fullName", ug.get("name", "?"))
                    break
            if group_name == "?":
                group_name = f"组{resolved_group_id}"

        versions = _jnpm_request("GET", f"v1/open-api/projects/{JNPM_PROJECT_ID}/versions", params={"status": "using"})
        if isinstance(versions, dict) and "versions" in versions:
            versions = versions["versions"]
        version_start_ms = None
        version_end_ms = None
        version_name = "?"
        version_range = "?"
        if isinstance(versions, list):
            target_version = None
            if version_id == -1:
                target_version = next((v for v in versions if v.get("current")), None)
            elif version_id == -2:
                target_version = next((v for v in versions if v.get("previous")), None)
            if not target_version and versions:
                target_version = versions[0]
            if target_version:
                version_name = target_version.get("fullName", target_version.get("name", "?"))
                version_start_ms = target_version.get("estimateStartTime")
                version_end_ms = target_version.get("estimateEndTime")
                if version_start_ms and version_end_ms:
                    start_str = datetime.fromtimestamp(version_start_ms / 1000).strftime('%Y-%m-%d')
                    end_str = datetime.fromtimestamp(version_end_ms / 1000).strftime('%Y-%m-%d')
                    version_range = f"{start_str} ~ {end_str}"

        conditions = _build_query_conditions(user_group_ids=[resolved_group_id], version_id=version_id)
        all_issues = _search_all_issues(conditions, JNPM_PROJECT_ID)
        if isinstance(all_issues, dict) and "error" in all_issues:
            return json.dumps({"error": f"搜索任务失败: {all_issues['error']}"}, ensure_ascii=False)

        # 过滤：只保留已完成的 demand 类型，排除分组单
        filtered = []
        for issue in all_issues:
            type_obj = issue.get("type", {})
            type_name = _get_name(type_obj) if isinstance(type_obj, dict) else ""
            if "分组单" in type_name:
                continue
            type_category = type_obj.get("type", "") if isinstance(type_obj, dict) else ""
            if type_category != "demand":
                continue
            state_name = _get_name(issue.get("state"))
            if not any(kw in state_name for kw in ("完成", "关闭")):
                continue
            filtered.append(issue)

        MS_PER_DAY = 1000 * 60 * 60 * 24

        def compute_task_metrics(issue):
            est = issue.get("estimateTime")
            start_time = issue.get("startTime")
            finish_time = issue.get("finishTime")
            est_finish = issue.get("estimateFinishTime")
            actual_days = None
            deviation_days = None
            deviation_rate = None
            delay_days = None
            if start_time and finish_time:
                actual_days = round((finish_time - start_time) / MS_PER_DAY, 2)
            if actual_days is not None and est and est > 0:
                deviation_days = round(actual_days - est, 2)
                deviation_rate = round(deviation_days / est * 100, 1)
            if est_finish and finish_time:
                delay_days = round((finish_time - est_finish) / MS_PER_DAY, 1)
            est_finish_str = datetime.fromtimestamp(est_finish / 1000).strftime('%m-%d') if est_finish else None
            finish_str = datetime.fromtimestamp(finish_time / 1000).strftime('%m-%d') if finish_time else None
            prio = issue.get("priority", {})
            prio_id = prio.get("id", 0) if isinstance(prio, dict) else 0
            return {
                "id": issue.get("id"), "title": issue.get("title", ""),
                "stateName": _get_name(issue.get("state")), "typeName": _get_name(issue.get("type")),
                "priorityId": prio_id, "estimateTime": est, "actualDays": actual_days,
                "deviationDays": deviation_days, "deviationRate": deviation_rate,
                "estimateFinishTime": est_finish_str, "finishTime": finish_str, "delayDays": delay_days,
            }

        by_person = {}
        for issue in filtered:
            assignee = issue.get("assignee", {})
            if not isinstance(assignee, dict):
                continue
            uid = assignee.get("id", 0)
            if uid not in by_person:
                by_person[uid] = {"id": uid, "fullName": assignee.get("fullName", assignee.get("name", "?")), "tasks": []}
            by_person[uid]["tasks"].append(compute_task_metrics(issue))

        def median(values):
            if not values:
                return None
            s = sorted(values)
            n = len(s)
            if n % 2 == 1:
                return s[n // 2]
            return round((s[n // 2 - 1] + s[n // 2]) / 2, 1)

        def build_person_stats(person_data):
            tasks = person_data["tasks"]
            task_count = len(tasks)
            with_est = sum(1 for t in tasks if t["estimateTime"] and t["estimateTime"] > 0)
            with_actual = sum(1 for t in tasks if t["actualDays"] is not None)
            total_est = round(sum(t["estimateTime"] or 0 for t in tasks), 1)
            total_actual = round(sum(t["actualDays"] or 0 for t in tasks), 1)
            rates = [t["deviationRate"] for t in tasks if t["deviationRate"] is not None]
            avg_rate = round(sum(rates) / len(rates), 1) if rates else None
            med_rate = median(rates)
            overdue = sum(1 for t in tasks if t["deviationRate"] is not None and t["deviationRate"] > 0)
            early = sum(1 for t in tasks if t["deviationRate"] is not None and t["deviationRate"] < 0)
            return {
                "id": person_data["id"], "fullName": person_data["fullName"],
                "taskCount": task_count, "withEstimate": with_est, "withActual": with_actual,
                "totalEstimate": total_est, "totalActual": total_actual,
                "avgDeviationRate": avg_rate, "medianDeviationRate": med_rate,
                "overdueCount": overdue, "earlyCount": early, "tasks": tasks,
            }

        members = [build_person_stats(p) for p in by_person.values()]
        members.sort(key=lambda m: m["taskCount"], reverse=True)

        all_rates = []
        total_tasks = len(filtered)
        total_with_est = 0
        total_with_actual = 0
        for m in members:
            total_with_est += m["withEstimate"]
            total_with_actual += m["withActual"]
            all_rates.extend(t["deviationRate"] for t in m["tasks"] if t["deviationRate"] is not None)

        overview_avg = round(sum(all_rates) / len(all_rates), 1) if all_rates else None
        overview_med = median(all_rates)
        trimmed_avg = None
        if len(all_rates) >= 10:
            s = sorted(all_rates)
            trim = max(1, len(s) // 10)
            trimmed = s[trim:-trim]
            if trimmed:
                trimmed_avg = round(sum(trimmed) / len(trimmed), 1)

        report = {
            "user": {"id": my_id, "fullName": my_name},
            "groupId": resolved_group_id, "groupName": group_name,
            "versionRange": version_range, "versionName": version_name,
            "overview": {"totalTasks": total_tasks, "withEstimate": total_with_est, "withActual": total_with_actual,
                         "avgDeviationRate": overview_avg, "medianDeviationRate": overview_med, "trimmedAvgDeviationRate": trimmed_avg},
            "members": members,
        }
        return json.dumps(report, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e), "status": "error"}, ensure_ascii=False)


# =============================================================================
# CLI registry and one-shot dispatch
# =============================================================================

import jnpm_safe_write


def _legacy_module():
    # Delay this import so a missing ``requests`` dependency can still be
    # reported by the CLI as JSON/exit 3 instead of an import traceback.
    import legacy_qa_commands

    return legacy_qa_commands


def query_issues_overdue(reminder_type: str, username: str = "", send_msg: bool = False) -> str:
    """查询超时 issue；send_msg=true 时会发送飞书提醒。"""
    return _legacy_module().query_issues_overdue(reminder_type, username, send_msg)


def query_closed_demands(
    username: str, start_time: str, end_time: str, min_commits: int = None
) -> str:
    """查询指定 QA 和时间范围内关闭的需求。"""
    return _legacy_module().query_closed_demands(username, start_time, end_time, min_commits)


def query_created_bugs(username: str, start_time: str, end_time: str) -> str:
    """查询指定 QA 和时间范围内新增的 Bug。"""
    return _legacy_module().query_created_bugs(username, start_time, end_time)


def query_closed_bugs(username: str, start_time: str, end_time: str) -> str:
    """查询指定 QA 和时间范围内关闭的 Bug。"""
    return _legacy_module().query_closed_bugs(username, start_time, end_time)


def query_finished_autonomous_tasks(username: str, start_time: str, end_time: str) -> str:
    """查询指定 QA 和时间范围内完成的自主任务。"""
    return _legacy_module().query_finished_autonomous_tasks(username, start_time, end_time)


def query_closed_demands_by_version(version_name: str) -> str:
    """查询指定版本内关闭的需求。"""
    return _legacy_module().query_closed_demands_by_version(version_name)


def query_created_bugs_by_version(version_name: str) -> str:
    """查询指定版本内新增的 Bug。"""
    return _legacy_module().query_created_bugs_by_version(version_name)


def query_closed_bugs_by_version(version_name: str) -> str:
    """查询指定版本内关闭的 Bug。"""
    return _legacy_module().query_closed_bugs_by_version(version_name)


def query_pending_test_demands() -> str:
    """查询当前剩余待测试需求。"""
    return _legacy_module().query_pending_test_demands()


def query_remaining_bugs() -> str:
    """查询当前剩余待修复 Bug。"""
    return _legacy_module().query_remaining_bugs()


class CliArgumentError(Exception):
    """Command or argument schema error."""


class CliApiError(Exception):
    """JNPM API or business error."""


class PartialFailure(Exception):
    """Some mutations succeeded or a read-back verification failed."""

    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = details


def getIssueRelations(issue_id: int) -> str:
    """Read the project's explicit relations for one issue."""
    _require_project_id()
    if issue_id <= 0:
        raise CliArgumentError("issue_id must be positive")
    return json.dumps(_jnpm_request("GET", "v1/open-api/projects/issues/relations",
                                   params={"projectId": JNPM_PROJECT_ID, "issueId": issue_id}),
                      ensure_ascii=False)


def relateIssues(source_issue_id: int, target_issue_id: int) -> str:
    """Create an explicit relate edge; gated, idempotent and read-back verified."""
    raise RuntimeError("relateIssues must be dispatched through the CLI write gate")


def _relation_present(source, target):
    rows = _normalize_result(getIssueRelations(source))
    if not isinstance(rows, list):
        raise CliApiError("Unexpected issue relations response")
    for row in rows:
        def endpoint(key):
            value = row.get(key + "Issue", row.get(key + "IssueId", row.get(key)))
            return str(value.get("id")) if isinstance(value, dict) else str(value)
        if {endpoint("source"), endpoint("target")} == {str(source), str(target)}:
            if row.get("type", "relate") == "relate":
                return True
    return False


def _execute_relation(args):
    source, target = args["source_issue_id"], args["target_issue_id"]
    if min(source, target) <= 0 or source == target:
        raise CliArgumentError("Relation requires two different positive issue IDs")
    for issue_id in (source, target):
        issue = _normalize_result(getIssue(issue_id))
        if (not isinstance(issue, dict) or str(issue.get("id")) != str(issue_id)
                or str(issue.get("project", {}).get("id")) != str(JNPM_PROJECT_ID)):
            raise CliApiError("Cannot verify relation endpoint")
    exists = _relation_present(source, target)
    if not exists:
        try:
            _normalize_result(_jnpm_request("POST", "v1/open-api/projects/issues/relations",
                                           json_body={"type": "relate", "sourceIssueId": source,
                                                      "targetIssueId": target}))
        except Exception as exc:
            raise PartialFailure("Relation write outcome unknown; read back before retrying",
                                 {"sourceIssueId": source, "targetIssueId": target}) from exc
    try:
        verified = _relation_present(source, target) and _relation_present(target, source)
    except Exception as exc:
        raise PartialFailure("Relation read-back failed", args) from exc
    if not verified:
        raise PartialFailure("Relation not confirmed from both endpoints", args)
    return {"verified": True, "alreadyExisted": exists, **args}


READ_TOOLS = {
    "getIssueRelations": getIssueRelations,
    "getProjects": getProjects,
    "getVersions": getVersions,
    "getIssueTypes": getIssueTypes,
    "getIssuePriorities": getIssuePriorities,
    "getCurrentUser": getCurrentUser,
    "getUsers": getUsers,
    "searchIssues": searchIssues,
    "getUserGroupMembers": getUserGroupMembers,
    "getIssue": getIssue,
    "getIssueChildren": getIssueChildren,
    "getIssueVcsRecords": getIssueVcsRecords,
    "getIssueComments": getIssueComments,
    "getMyWeeklyReport": getMyWeeklyReport,
    "getTeamVersionReport": getTeamVersionReport,
    "getTeamWorkloadForecast": getTeamWorkloadForecast,
    "getTeamEstimationReport": getTeamEstimationReport,
    "query_issues_overdue": query_issues_overdue,
    "query_closed_demands": query_closed_demands,
    "query_created_bugs": query_created_bugs,
    "query_closed_bugs": query_closed_bugs,
    "query_finished_autonomous_tasks": query_finished_autonomous_tasks,
    "query_closed_demands_by_version": query_closed_demands_by_version,
    "query_created_bugs_by_version": query_created_bugs_by_version,
    "query_closed_bugs_by_version": query_closed_bugs_by_version,
    "query_pending_test_demands": query_pending_test_demands,
    "query_remaining_bugs": query_remaining_bugs,
}

WRITE_TOOL_NAMES = {
    "relateIssues",
    "uploadAttachment",
    "addIssueComment",
    "updateIssue",
    "batchUpdateIssues",
    "createIssue",
}


def createIssue(
    title: str,
    description: str,
    priority_id: int,
    assignee_id: int,
    attachment_ids: list[int] = None,
    project_id: int = None,
    state_id: int = 14,
    type_id: int = 19,
    version_id: int = -1,
    creator_id: int = None,
    parent_id: int = None,
    estimate_time: float = None,
    estimate_finish_time: int = None,
    custom_attributes: list[dict] = None,
) -> str:
    """Create an issue. Real execution is gated by ``--confirm-write``."""
    raise RuntimeError("createIssue must be dispatched through the CLI write gate")


PUBLIC_TOOL_FUNCTIONS = {
    **READ_TOOLS,
    "relateIssues": relateIssues,
    "uploadAttachment": uploadAttachment,
    "addIssueComment": addIssueComment,
    "updateIssue": updateIssue,
    "batchUpdateIssues": batchUpdateIssues,
    "createIssue": createIssue,
}


def _annotation_schema(annotation):
    if annotation is inspect.Parameter.empty:
        return {}
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is list:
        item_schema = _annotation_schema(args[0]) if args else {}
        return {"type": "array", "items": item_schema}
    text = str(annotation)
    if annotation is int or text in {"<class 'int'>", "int"}:
        return {"type": "integer"}
    if annotation is float or text in {"<class 'float'>", "float"}:
        return {"type": "number"}
    if annotation is bool or text in {"<class 'bool'>", "bool"}:
        return {"type": "boolean"}
    if annotation is str or text in {"<class 'str'>", "str"}:
        return {"type": "string"}
    if "dict" in text.lower():
        return {"type": "object"}
    return {}


def _tool_schema(name):
    func = PUBLIC_TOOL_FUNCTIONS[name]
    signature = inspect.signature(func)
    properties = {}
    required = []
    for param_name, param in signature.parameters.items():
        schema = _annotation_schema(param.annotation)
        if param.default is inspect.Parameter.empty:
            required.append(param_name)
        else:
            schema["default"] = param.default
            if param.default is None and "type" in schema:
                schema["type"] = [schema["type"], "null"]
        if name == "batchUpdateIssues" and param_name == "ids":
            schema["minItems"] = 1
        if name == "getIssueComments" and param_name in ("page", "page_size"):
            schema["minimum"] = 1
        if name == "createIssue" and param_name == "custom_attributes":
            schema["items"] = {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "values": {"type": "array"},
                },
                "required": ["name", "values"],
                "additionalProperties": False,
            }
        properties[param_name] = schema
    schema = {
        "name": name,
        "description": inspect.getdoc(func) or "",
        "write": name in WRITE_TOOL_NAMES,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        },
    }
    if required:
        schema["inputSchema"]["required"] = required
    if name == "query_issues_overdue":
        schema["conditionalWrite"] = "send_msg=true"
    return schema


def _normalize_result(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return value
    if isinstance(value, dict) and (value.get("status") == "error" or "error" in value):
        raise CliApiError(str(value.get("error") or value))
    return value


def _bind_args(name, args):
    if not isinstance(args, dict):
        raise CliArgumentError("调用参数必须是 JSON object")
    func = PUBLIC_TOOL_FUNCTIONS[name]
    signature = inspect.signature(func)
    try:
        bound = signature.bind(**args)
    except TypeError as exc:
        raise CliArgumentError(str(exc)) from exc
    for param_name, value in bound.arguments.items():
        param = signature.parameters[param_name]
        if value is None and param.default is None:
            continue
        annotation = param.annotation
        origin = get_origin(annotation)
        expected = origin or annotation
        if expected is inspect.Parameter.empty:
            continue
        if expected is bool:
            valid = type(value) is bool
        elif expected is int:
            valid = type(value) is int
        elif expected is float:
            valid = type(value) in (int, float)
        elif expected in (str, list, dict):
            valid = isinstance(value, expected)
        else:
            valid = True
        if not valid:
            raise CliArgumentError(
                f"参数 {param_name} 类型错误: expected {annotation}, got {type(value).__name__}"
            )
        if origin is list and isinstance(value, list):
            item_types = get_args(annotation)
            if item_types and item_types[0] in (int, str, float, bool):
                item_type = item_types[0]
                if any(type(item) is not item_type for item in value):
                    raise CliArgumentError(f"参数 {param_name} 的数组元素类型必须为 {item_type.__name__}")
    return bound.arguments


def _workspace_file(file_path, allow_outside_workspace):
    candidate = Path(file_path).expanduser().resolve()
    if not candidate.is_file():
        raise CliArgumentError(f"附件文件不存在: {candidate}")
    if not allow_outside_workspace:
        try:
            candidate.relative_to(ROOT_DIR)
        except ValueError as exc:
            raise CliArgumentError(
                "附件默认只能来自工作区；如已明确授权，增加 --allow-outside-workspace"
            ) from exc
    return candidate


def _dry_run_write(name, args, allow_outside_workspace):
    if name == "relateIssues":
        if min(args.values()) <= 0 or args["source_issue_id"] == args["target_issue_id"]:
            raise CliArgumentError("Relation requires two different positive issue IDs")
        return {"dryRun": True, "operation": name, **args}
    if name == "uploadAttachment":
        candidate = _workspace_file(args["file_path"], allow_outside_workspace)
        return {
            "dryRun": True,
            "operation": name,
            "file": {"path": str(candidate), "size": candidate.stat().st_size},
        }
    safe_args = dict(args)
    if name == "addIssueComment":
        payload = {"operation": "comment", **safe_args}
    elif name == "updateIssue":
        payload = {"operation": "update", **safe_args}
    elif name == "createIssue":
        jnpm_safe_write.reject_suspicious_text(safe_args, allow=False)
        return {
            "dryRun": True,
            "operation": name,
            "title": safe_args["title"],
            "fields": sorted(safe_args),
        }
    elif name == "batchUpdateIssues":
        return {
            "dryRun": True,
            "operation": name,
            "issueIds": list(safe_args["ids"]),
            "fields": sorted(key for key, value in safe_args.items() if key != "ids" and value is not None),
        }
    else:
        raise CliArgumentError(f"未知写命令: {name}")
    return jnpm_safe_write.run_payload(payload, dry_run=True, allow_suspicious=False)


def _execute_upload(args, allow_outside_workspace):
    candidate = _workspace_file(args["file_path"], allow_outside_workspace)
    result = _normalize_result(uploadAttachment(str(candidate)))
    if not isinstance(result, dict):
        raise PartialFailure("附件上传返回值无法验证", result)
    url = result.get("url")
    if not url:
        raise PartialFailure("附件上传成功但返回值没有可读回 URL", result)
    try:
        response = requests.get(url, timeout=30, allow_redirects=True, stream=True)
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise PartialFailure("附件上传成功但 URL 读回失败", {"url": url, "reason": str(exc)}) from exc
    status_code = response.status_code
    response.close()
    if status_code >= 400:
        raise PartialFailure(
            "附件上传成功但 URL 读回失败",
            {"url": url, "statusCode": status_code},
        )
    return {"attachment": result, "verified": True, "verification": "url-readback"}


def _execute_write(name, args, allow_outside_workspace):
    if name == "relateIssues":
        return _execute_relation(args)
    if name == "uploadAttachment":
        return _execute_upload(args, allow_outside_workspace)
    if name in {"addIssueComment", "updateIssue", "createIssue"}:
        operation = {
            "addIssueComment": "comment",
            "updateIssue": "update",
            "createIssue": "create",
        }[name]
        try:
            return jnpm_safe_write.run_payload(
                {"operation": operation, **args}, dry_run=False, allow_suspicious=False
            )
        except (
            jnpm_safe_write.JnpmReadbackError,
            jnpm_safe_write.JnpmMutationUnknownError,
        ) as exc:
            raise PartialFailure(str(exc)) from exc
        except jnpm_safe_write.JnpmSafeWriteError as exc:
            raise
    if name == "batchUpdateIssues":
        results = []
        failures = []
        if not args["ids"]:
            raise CliArgumentError("batchUpdateIssues 的 ids 不能为空")
        fields = {key: value for key, value in args.items() if key != "ids" and value is not None}
        if not fields:
            raise CliArgumentError("batchUpdateIssues 至少需要一个更新字段")
        for issue_id in args["ids"]:
            try:
                result = jnpm_safe_write.run_payload(
                    {"operation": "update", "issue_id": issue_id, **fields},
                    dry_run=False,
                    allow_suspicious=False,
                )
                results.append(result)
            except Exception as exc:  # Continue to report exact partial state.
                failures.append({"issueId": issue_id, "error": str(exc)})
        if failures:
            raise PartialFailure(
                "batchUpdateIssues 部分失败",
                {"succeeded": results, "failed": failures},
            )
        return {"verified": True, "results": results}
    raise CliArgumentError(f"未知写命令: {name}")


def _execute_overdue_send(args):
    query_args = dict(args)
    query_args["send_msg"] = False
    result = _normalize_result(query_issues_overdue(**query_args))
    if not isinstance(result, dict):
        raise CliApiError("query_issues_overdue 返回值不是用户到任务列表的映射")

    legacy = _legacy_module()
    remind_config = legacy.task_overdue.REMIND_CONFIGS[args["reminder_type"]]
    sent = []
    skipped = []
    failures = []
    for username, issues in result.items():
        if not issues:
            skipped.append(username)
            continue
        try:
            legacy.task_overdue.send_remind_cards(remind_config, {username: issues})
            sent.append(username)
        except Exception as exc:
            failures.append({"username": username, "error": str(exc)})
    details = {
        "sentUsers": sent,
        "skippedUsers": skipped,
        "failed": failures,
        "verified": False,
        "verification": "provider-accepted-no-readback",
    }
    if failures:
        if sent:
            raise PartialFailure("query_issues_overdue 部分提醒发送失败", details)
        raise CliApiError(f"query_issues_overdue 提醒发送失败: {failures}")
    return details


def _call_tool(name, args, confirm_write, allow_outside_workspace):
    if name not in PUBLIC_TOOL_FUNCTIONS:
        raise CliArgumentError(f"未注册的命令: {name}")
    bound = dict(_bind_args(name, args))
    if REQUESTS_IMPORT_ERROR is not None:
        raise RuntimeError(
            "缺少 Python 依赖 requests；请先执行 "
            f'python -m pip install -r "{SCRIPT_DIR.parent / "requirements.txt"}"'
        ) from REQUESTS_IMPORT_ERROR
    conditional_write = name == "query_issues_overdue" and bool(bound.get("send_msg"))
    if name in WRITE_TOOL_NAMES:
        if not confirm_write:
            return _dry_run_write(name, bound, allow_outside_workspace)
        return _execute_write(name, bound, allow_outside_workspace)
    if conditional_write and not confirm_write:
        return {"dryRun": True, "operation": name, "args": bound}
    if conditional_write:
        return _execute_overdue_send(bound)
    return _normalize_result(PUBLIC_TOOL_FUNCTIONS[name](**bound))


def _load_args(args):
    selected = sum(bool(value) for value in (args.args_json, args.args_file, args.stdin))
    if selected > 1:
        raise CliArgumentError("--args-json、--args-file、--stdin 只能选择一种")
    if args.args_json:
        raw = args.args_json
    elif args.args_file:
        path = Path(args.args_file)
        try:
            raw = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise CliArgumentError(f"无法读取 UTF-8 参数文件 {path}: {exc}") from exc
    elif args.stdin or not sys.stdin.isatty():
        raw = sys.stdin.read()
    else:
        raw = "{}"
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise CliArgumentError(f"参数不是合法 JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise CliArgumentError("调用参数必须是 JSON object")
    return payload


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise CliArgumentError(message)


def _parser():
    parser = JsonArgumentParser(description="JNPM one-shot Agent CLI (no MCP server)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list-tools", help="列出显式注册的命令和 Schema")
    describe = sub.add_parser("describe-tool", help="查看单个命令 Schema")
    describe.add_argument("tool")
    call = sub.add_parser("call", help="调用一个显式注册命令")
    call.add_argument("tool")
    call.add_argument("--args-json")
    call.add_argument("--args-file")
    call.add_argument("--stdin", action="store_true")
    call.add_argument("--confirm-write", action="store_true")
    call.add_argument("--allow-outside-workspace", action="store_true")
    return parser


def _error_code(exc):
    if isinstance(exc, CliArgumentError):
        return 2, "ARGUMENT_ERROR"
    message = str(exc).lower()
    if (isinstance(exc, (RuntimeError, CliApiError))) and (
        "token" in message or "配置" in message or "requests" in message
    ):
        return 3, "AUTH_OR_CONFIG_ERROR"
    if requests is not None and isinstance(exc, (requests.ConnectionError, requests.Timeout)):
        return 4, "NETWORK_ERROR"
    if isinstance(exc, PartialFailure):
        return 6, "PARTIAL_OR_VERIFY_FAILED"
    if isinstance(exc, jnpm_safe_write.JnpmMutationUnknownError):
        return 6, "PARTIAL_OR_VERIFY_FAILED"
    if isinstance(exc, CliApiError) and any(
        marker in message for marker in ("connection", "timeout", "timed out", "network")
    ):
        return 4, "NETWORK_ERROR"
    return 5, "JNPM_API_ERROR"


def main():
    try:
        if any(arg in {"-h", "--help"} for arg in sys.argv[1:]):
            print(json.dumps({
                "ok": True,
                "data": {
                    "usage": [
                        "jnpm_cli.py list-tools",
                        "jnpm_cli.py describe-tool <tool>",
                        "jnpm_cli.py call <tool> [--args-json JSON|--args-file PATH|--stdin] [--confirm-write]",
                    ]
                },
            }, ensure_ascii=False))
            return 0
        parsed = _parser().parse_args()
        if parsed.command == "list-tools":
            data = [_tool_schema(name) for name in sorted(PUBLIC_TOOL_FUNCTIONS)]
        elif parsed.command == "describe-tool":
            if parsed.tool not in PUBLIC_TOOL_FUNCTIONS:
                raise CliArgumentError(f"未注册的命令: {parsed.tool}")
            data = _tool_schema(parsed.tool)
        else:
            call_args = _load_args(parsed)
            with contextlib.redirect_stdout(sys.stderr):
                data = _call_tool(
                    parsed.tool,
                    call_args,
                    parsed.confirm_write,
                    parsed.allow_outside_workspace,
                )
        response = {"ok": True, "data": data}
        if parsed.command == "call" and parsed.tool == "getIssueComments":
            # Keep the existing CLI data array for callers that iterate over it.
            response.update(data=data["comments"], total=data["total"])
        print(json.dumps(response, ensure_ascii=False, default=str))
        return 0
    except Exception as exc:
        exit_code, error_code = _error_code(exc)
        error = {"code": error_code, "message": str(exc)}
        if isinstance(exc, PartialFailure) and exc.details is not None:
            error["details"] = exc.details
        print(json.dumps({"ok": False, "error": error}, ensure_ascii=False, default=str))
        return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
