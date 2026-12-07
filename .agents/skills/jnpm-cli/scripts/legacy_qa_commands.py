"""Legacy QA query commands retained as ordinary Python callables."""

import json

import logging

logger = logging.getLogger(__name__)

from jnpm_mcp import jnpm_utils, task_overdue

# ── Commands ─────────────────────────────────────────────────────────────

# === 验收及测试超时提醒 ===
def query_issues_overdue(
        reminder_type: str,
        username: str = "",
        send_msg: bool = False,
) -> str:
    """查询 JNPM issue 列表。根据提醒类型和（可选的）用户名返回符合条件的 issue。

    Args:
        reminder_type: 提醒类型，可选值：
            - "bug_need_test"：已修复待测试 Bug
            - "demand_need_test"：已验收待测试需求
            - "demand_need_verify"：已完成待验收需求
        username: 用户名或中文姓名（fullName），为空则返回所有人员的 issue 列表。
            支持传入 fullName（如"沐风"），会自动解析为对应的 username（如"mufeng"）。
        send_msg: 是否将结果通过飞书卡片发送给对应用户，默认不发送。

    Returns:
        JSON 字符串，包含符合条件的 issue 列表。
    """
    logger.info("query_issues_overdue(reminder_type=%s, username=%s)", reminder_type, username)

    if reminder_type not in task_overdue.REMIND_CONFIGS:
        return json.dumps(
            {"error": f"无效的 reminder_type: {reminder_type}，可选值: {list(task_overdue.REMIND_CONFIGS.keys())}"},
            ensure_ascii=False,
        )

    remind_config = task_overdue.REMIND_CONFIGS[reminder_type]
    remind_dict = task_overdue.get_remind_issues(remind_config)

    if username:
        if username not in remind_dict:
            user_dict = jnpm_utils.get_jnpm_user_info()
            resolved = user_dict.get(username)
            if resolved:
                logger.info("fullName '%s' -> username '%s'", username, resolved)
                username = resolved
        issues = remind_dict.get(username, [])
        result = {username: issues}
    else:
        result = remind_dict

    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_issues_overdue result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))

    if send_msg:
        task_overdue.send_remind_cards(remind_config, result)
        logger.info("send_card done, %d users", len([u for u, i in result.items() if i]))

    return result_json


def _format_issues_result(issues):
    """将 issue 列表格式化为包含简要信息的结果列表。

    Returns:
        list: [(issue_str, issue_link, issue_type), ...]
    """
    result = []
    for issue in issues:
        issue_str, issue_link, issue_type = jnpm_utils.get_issue_brief(issue)
        result.append((issue_str, issue_link, issue_type))
    return result


# === QA指定时间范围内工作汇总 ===

def query_closed_demands(
        username: str,
        start_time: str,
        end_time: str,
        min_commits: int = None,
) -> str:
    """获取指定 QA 在指定时间范围内关闭的需求列表，支持根据提交次数筛选。

    Args:
        username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。
        min_commits: 最小提交次数，为空则不筛选。如传入 0 则筛选提交次数 > 0 的需求。

    Returns:
        JSON 字符串，包含符合条件的需求列表。
    """
    logger.info("query_closed_demands(username=%s, start_time=%s, end_time=%s, min_commits=%s)",
                username, start_time, end_time, min_commits)
    issues = jnpm_utils.get_closed_issues_by_qa(username, start_time, end_time, issue_type="demand",
                                                min_commits=min_commits)
    result = _format_issues_result(issues)
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_closed_demands result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json


def query_created_bugs(
        username: str,
        start_time: str,
        end_time: str,
) -> str:
    """获取指定 QA 在指定时间范围内新增的 Bug 列表。

    Args:
        username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。

    Returns:
        JSON 字符串，包含符合条件的 Bug 列表。
    """
    logger.info("query_created_bugs(username=%s, start_time=%s, end_time=%s)",
                username, start_time, end_time)
    issues = jnpm_utils.get_created_issues_by_qa(username, start_time, end_time, issue_type="bug")
    result = _format_issues_result(issues)
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_created_bugs result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json


def query_closed_bugs(
        username: str,
        start_time: str,
        end_time: str,
) -> str:
    """获取指定 QA 在指定时间范围内关闭的 Bug 列表。

    Args:
        username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。

    Returns:
        JSON 字符串，包含符合条件的 Bug 列表。
    """
    logger.info("query_closed_bugs(username=%s, start_time=%s, end_time=%s)",
                username, start_time, end_time)
    issues = jnpm_utils.get_closed_issues_by_qa(username, start_time, end_time, issue_type="bug")
    result = _format_issues_result(issues)
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_closed_bugs result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json


def query_finished_autonomous_tasks(
        username: str,
        start_time: str,
        end_time: str,
) -> str:
    """获取指定 QA 在指定时间范围内完成的自主任务列表。

    Args:
        username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。

    Returns:
        JSON 字符串，包含符合条件的自主任务列表。
    """
    logger.info("query_finished_autonomous_tasks(username=%s, start_time=%s, end_time=%s)",
                username, start_time, end_time)
    issues = jnpm_utils.get_finished_autonomous_task_by_qa(username, start_time, end_time)
    result = _format_issues_result(issues)
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_finished_autonomous_tasks result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json


# === 版本质量工作汇总 ===
def query_closed_demands_by_version(
        version_name: str,
) -> str:
    """获取指定版本关闭的需求列表，仅包含提交次数大于 0 且已分配 QA 的需求。

    Args:
        version_name: 版本全名（如 "2026-03-06版本"）或特殊标识（"<< 当前版本 >>"、"<< 上个版本 >>"、"<< 下个版本 >>"）。

    Returns:
        JSON 字符串，包含符合条件的需求列表。
    """
    logger.info("query_closed_demands_by_version(version_name=%s)", version_name)
    issues = jnpm_utils.get_closed_issues_by_version(version_name, issue_type="demand", min_commits=0)
    result = [item[0] for item in _format_issues_result(issues)]
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_closed_demands_by_version result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json


def query_created_bugs_by_version(
        version_name: str,
) -> str:
    """获取指定版本新增的 Bug 列表。

    Args:
        version_name: 版本全名（如 "2026-03-06版本"）或特殊标识（"<< 当前版本 >>"、"<< 上个版本 >>"、"<< 下个版本 >>"）。

    Returns:
        JSON 字符串，包含符合条件的 Bug 列表。
    """
    logger.info("query_created_bugs_by_version(version_name=%s)", version_name)
    issues = jnpm_utils.get_created_bugs_by_version(version_name)
    result = [item[0] for item in _format_issues_result(issues)]
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_created_bugs_by_version result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json


def query_closed_bugs_by_version(
        version_name: str,
) -> str:
    """获取指定版本关闭的所有 Bug 列表。

    Args:
        version_name: 版本全名（如 "2026-03-06版本"）或特殊标识（"<< 当前版本 >>"、"<< 上个版本 >>"、"<< 下个版本 >>"）。

    Returns:
        JSON 字符串，包含符合条件的 Bug 列表。
    """
    logger.info("query_closed_bugs_by_version(version_name=%s)", version_name)
    issues = jnpm_utils.get_closed_issues_by_version(version_name, issue_type="bug", require_qa=False)
    result = [item[0] for item in _format_issues_result(issues)]
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_closed_bugs_by_version result:\n%s", len(result))
    return result_json


def query_pending_test_demands() -> str:
    """获取剩余待测试的需求列表（提交次数大于 0 且已分配 QA）。

    Returns:
        JSON 字符串，包含符合条件的需求列表。
    """
    logger.info("query_pending_test_demands()")
    issues = jnpm_utils.get_pending_test_demands()
    result = [item[0] for item in _format_issues_result(issues)]
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_pending_test_demands result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json


def query_remaining_bugs() -> str:
    """获取剩余待修复的 Bug 列表。

    Returns:
        JSON 字符串，包含符合条件的 Bug 列表。
    """
    logger.info("query_remaining_bugs()")
    issues = jnpm_utils.get_remaining_bugs()
    result = [item[0] for item in _format_issues_result(issues)]
    result_json = json.dumps(result, ensure_ascii=False)
    logger.info("query_remaining_bugs result:\n%s", json.dumps(result, ensure_ascii=False, indent=2))
    return result_json
