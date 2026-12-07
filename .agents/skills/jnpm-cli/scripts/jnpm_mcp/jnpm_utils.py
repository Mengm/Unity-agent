# -*- coding: utf-8 -*-
from . import common_config
from . import project_config
import requests
import json
import time
from datetime import datetime, timedelta
from .query_builder import build_condition, execute_custom_query


def _get_with_retry(url, headers, timeout=30):
    """Retry read-only GET requests on transient transport/5xx failures."""
    for attempt in range(3):
        try:
            response = requests.request("GET", url, headers=headers, allow_redirects=False, timeout=timeout)
            if response.status_code < 500 or attempt == 2:
                return response
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 2:
                raise
        time.sleep(0.5 * (2 ** attempt))
    raise RuntimeError("unreachable GET retry state")


def calculate_workday_duration(start_timestamp, end_timestamp):
    """计算两个时间戳之间的工作日时长（秒），自动跳过周末。

    Args:
        start_timestamp: 开始时间的 Unix 时间戳（秒）。
        end_timestamp: 结束时间的 Unix 时间戳（秒）。

    Returns:
        float: 工作日内经过的总秒数。
    """
    # 确保开始时间小于结束时间
    if start_timestamp > end_timestamp:
        start_timestamp, end_timestamp = end_timestamp, start_timestamp

    # 转换为datetime对象
    start_dt = datetime.fromtimestamp(start_timestamp)
    end_dt = datetime.fromtimestamp(end_timestamp)

    total_seconds = 0
    current_dt = start_dt

    # 如果是同一天
    if start_dt.date() == end_dt.date():
        # 检查是否是周末
        if start_dt.weekday() < 5:  # 0-4代表周一到周五，5-6代表周六和周日
            return (end_dt - start_dt).total_seconds()
        else:
            return 0

    # 处理第一天
    if start_dt.weekday() < 5:  # 不是周末
        # 计算从开始时间到当天结束的秒数
        end_of_day = datetime.combine(start_dt.date(), datetime.max.time())
        total_seconds += (end_of_day - start_dt).total_seconds()

    # 移动到第二天
    current_dt += timedelta(days=1)

    # 处理中间的完整天数
    while current_dt.date() < end_dt.date():
        # 检查是否是工作日
        if current_dt.weekday() < 5:  # 周一到周五
            total_seconds += 86400  # 一天的秒数

        current_dt += timedelta(days=1)

    # 处理最后一天
    if end_dt.weekday() < 5:  # 不是周末
        # 计算从当天开始到结束时间的秒数
        start_of_day = datetime.combine(end_dt.date(), datetime.min.time())
        total_seconds += (end_dt - start_of_day).total_seconds()

    return total_seconds
def get_versions():
    """获取版本列表及开始结束时间"""
    url = common_config.JNPM_URL + "v1/open-api/projects/{0}/versions".format(project_config.PROJECT_ID)
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = _get_with_retry(url, headers)
    versions = json.loads(response.text)["payload"]['versions']
    version_list = []
    version_dict = {}
    for version in versions:
        if version.get('estimateStartTime', 0) > 0 and version.get('estimateEndTime', 0) > 0:
            version_list.append(version["fullName"])
            version_dict[version["fullName"]] = [version["estimateStartTime"], version["estimateEndTime"]]
    return version_list, version_dict


def getVersionsFromScope(version_scope):
    versions = []
    version_list, _ = get_versions()
    if len(version_scope) == 1:
        online_versions = version_scope
    if len(version_scope) == 2:
        start_version = version_scope[0]
        end_version = version_scope[1]
        for _version in version_list:
            if _version >= start_version and _version <= end_version:
                # print(_version)
                versions.append(_version)
    return versions


def getVersionByDateStr(date_str):
    # 获取"<< 当前版本 >>", "<< 上个版本 >>", "<< 下个版本 >>"对应的上线版本号
    if date_str in ["<< 当前版本 >>", "<< 上个版本 >>", "<< 下个版本 >>"]:
        version_list, version_dict = get_versions()
        current_version = False
        previous_version = False
        next_version = False
        current_date = time.strftime("%Y-%m-%d版本", time.localtime())
        # print(current_date)
        for v_index in range(len(version_list)):
            if version_list[v_index] >= current_date:
                current_version = version_list[v_index]
                previous_version = version_list[v_index - 1] if v_index > 0 else False
                next_version = version_list[v_index + 1] if v_index < len(version_list) - 1 else False
                break
        # print(current_version, previous_version, next_version)
        if date_str == "<< 当前版本 >>":
            return current_version
        if date_str == "<< 上个版本 >>":
            return previous_version
        if date_str == "<< 下个版本 >>":
            return next_version
    return False


def get_jnpm_user_info():
    """获取人员列表。

    Returns:
        dict: {fullName: username} 的映射，如 {"浚淞": "junsong"}。
    """
    url = common_config.JNPM_URL + "v1/open-api/users?limit=9999"
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = _get_with_retry(url, headers)
    users = json.loads(response.text)["payload"]["users"]
    user_dict = {}
    for user in users:
        user_dict[user["fullName"]] = user["username"]
    return user_dict


def get_jnpm_user_id(username):
    """根据 username 或 fullName 获取用户 ID。

    Args:
        username: 用户名（如 "junsong"）或中文姓名（如 "浚淞"）。

    Returns:
        int | None: 用户 ID，未找到则返回 None。
    """
    url = common_config.JNPM_URL + "v1/open-api/users?limit=9999"
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = _get_with_retry(url, headers)
    users = json.loads(response.text)["payload"]["users"]
    for user in users:
        if user["username"] == username or user["fullName"] == username:
            return user["id"]
    return None


def _query_issues_by_qa(qa_username, start_time, end_time, time_field, issue_type="bug", min_commits=None):
    """通用的 issue 查询方法，按 QA、时间范围、类型和提交次数筛选。

    Args:
        qa_username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。
        time_field: 时间筛选字段，如 "createTime" 或 "closeTime"。
        issue_type: issue 类型，"bug" 或 "demand"，默认 "bug"。
        min_commits: 最小提交次数，为 None 则不筛选。如传入 0 则筛选提交次数 > 0 的 issue。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    from datetime import datetime

    start_ts = int(datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S").timestamp() * 1000)
    end_ts = int(datetime.strptime(end_time, "%Y-%m-%d %H:%M:%S").timestamp() * 1000)

    user_id = get_jnpm_user_id(qa_username)
    if user_id is None:
        print("未找到用户: %s" % qa_username)
        return []

    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", issue_type),
        build_condition("ca_5003", "in", user_id),
        build_condition(time_field, "between", [start_ts, end_ts]),
    ]
    if min_commits is not None:
        conditions.append(build_condition("vcsCommitTimes", ">", min_commits))
    return execute_custom_query(conditions)


def get_created_issues_by_qa(qa_username, start_time, end_time, issue_type="bug", min_commits=None):
    """获取指定 QA 在指定时间范围内新增的 issue 列表。

    Args:
        qa_username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。
        issue_type: issue 类型，"bug" 或 "demand"，默认 "bug"。
        min_commits: 最小提交次数，为 None 则不筛选。如传入 0 则筛选提交次数 > 0 的 issue。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    return _query_issues_by_qa(qa_username, start_time, end_time, "createTime", issue_type, min_commits)


def get_closed_issues_by_qa(qa_username, start_time, end_time, issue_type="bug", min_commits=None):
    """获取指定 QA 在指定时间范围内关闭的 issue 列表。

    Args:
        qa_username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。
        issue_type: issue 类型，"bug" 或 "demand"，默认 "bug"。
        min_commits: 最小提交次数，为 None 则不筛选。如传入 0 则筛选提交次数 > 0 的 issue。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    return _query_issues_by_qa(qa_username, start_time, end_time, "closeTime", issue_type, min_commits)


def get_finished_autonomous_task_by_qa(qa_username, start_time, end_time):
    """获取指定 QA 在指定时间范围内完成的自主任务列表。

    Args:
        qa_username: QA 的用户名或中文姓名（如 "junsong" 或 "浚淞"）。
        start_time: 起始时间，格式 "2026-02-26 00:00:00"。
        end_time: 结束时间，格式 "2026-02-26 23:59:59"。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    from datetime import datetime

    start_ts = int(datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S").timestamp() * 1000)
    end_ts = int(datetime.strptime(end_time, "%Y-%m-%d %H:%M:%S").timestamp() * 1000)

    user_id = get_jnpm_user_id(qa_username)
    if user_id is None:
        print("未找到用户: %s" % qa_username)
        return []

    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", [{"id": 23}]),
        build_condition("finishTime", "between", [start_ts, end_ts]),
        build_condition("assignee", "in", user_id),
    ]
    return execute_custom_query(conditions,
                                retain_attrs=["id", "type", "assignee"],
                                group_attrs=["assignee"])


def get_jnpm_view_custom_query(view_id):
    """获取指定视图的自定义查询条件。

    Args:
        view_id: JNPM 视图 ID。

    Returns:
        list: 查询条件列表（queryConditions）。
    """
    url = common_config.JNPM_URL + "v1/open-api/views/{0}".format(view_id)
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = _get_with_retry(url, headers)
    payload = json.loads(response.text)["payload"]
    customQueries = payload['customQueries'][0]['queryConditions']
    # print(customQueries)
    return customQueries


def get_jnpm_issues_by_view_id(view_id):
    """根据视图 ID 获取符合条件的 issue 列表。

    先通过 get_jnpm_view_custom_query 获取视图的查询条件，再追加项目筛选条件后执行查询。

    Args:
        view_id: JNPM 视图 ID。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    conditions = get_jnpm_view_custom_query(view_id)
    conditions.append(build_condition("project", "==", project_config.PROJECT_ID))
    return execute_custom_query(conditions)

def get_issue_brief(issue):
    """获取 issue 的简要信息。

    Args:
        issue: JNPM issue 对象。

    Returns:
        tuple: (issue_str, issue_link, issue_type)
            - issue_str: 格式化的 issue 描述，如 "#745036 【性能】动态图集有一处资源泄露"。
            - issue_link: issue 链接。
            - issue_type: issue 类型全名，如 "BUG"。
    """
    issue_id = issue.get("id")
    issue_title = issue.get("title")
    if len(issue_title) > common_config.DESC_MAX_LEN:
        issue_title = issue_title[:common_config.DESC_MAX_LEN - 3] + "..."
    issue_str = "#{0} {1}".format(issue_id, issue_title)
    issue_link = common_config.ISSUE_URL_PREFIX + str(issue_id)
    return issue_str, issue_link, issue["type"]["fullName"]


def get_jnpm_vcs_records(issue_id):
    """获取提交记录"""
    url = common_config.JNPM_URL + "v1/open-api/projects/issues/%s/vcs-records?limit=99" % (issue_id)
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = _get_with_retry(url, headers)
    records = json.loads(response.text)["payload"]["records"]
    return records


def get_jnpm_histories(issue_id):
    """获取操作记录"""
    url = common_config.JNPM_URL + "v1/open-api/projects/issues/%s/histories" % (issue_id)
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = _get_with_retry(url, headers)
    records = json.loads(response.text)["payload"]["items"]
    return records


# ------ 版本相关
def get_version_id(version_name):
    """根据版本名称获取版本 ID。

    支持特殊标识："<< 当前版本 >>"、"<< 上个版本 >>"、"<< 下个版本 >>"。

    Args:
        version_name: 版本全名（如 "2026-03-06版本"）或特殊标识。

    Returns:
        int | None: 版本 ID，未找到则返回 None。
    """
    url = common_config.JNPM_URL + "v1/open-api/projects/{0}/versions".format(project_config.PROJECT_ID)
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = _get_with_retry(url, headers)
    versions = json.loads(response.text)["payload"]['versions']

    if version_name in ["<< 当前版本 >>", "<< 上个版本 >>", "<< 下个版本 >>"]:
        # 筛选有开始和结束时间的版本，按 fullName 排序
        valid_versions = [v for v in versions if v.get('estimateStartTime', 0) > 0 and v.get('estimateEndTime', 0) > 0]
        valid_versions.sort(key=lambda v: v["fullName"])
        current_date = time.strftime("%Y-%m-%d版本", time.localtime())
        for v_index in range(len(valid_versions)):
            if valid_versions[v_index]["fullName"] >= current_date:
                if version_name == "<< 当前版本 >>":
                    return valid_versions[v_index]["id"]
                if version_name == "<< 上个版本 >>":
                    return valid_versions[v_index - 1]["id"] if v_index > 0 else None
                if version_name == "<< 下个版本 >>":
                    return valid_versions[v_index + 1]["id"] if v_index < len(valid_versions) - 1 else None
        return None

    for version in versions:
        if version["fullName"] == version_name:
            return version["id"]
    return None


def get_closed_issues_by_version(version_name, issue_type="demand", min_commits=None, require_qa=True):
    """获取指定版本关闭的 issue 列表。

    Args:
        version_name: 版本全名（如 "2026-03-06版本"）或特殊标识。
        issue_type: issue 类型，"demand" 或 "bug"，默认 "demand"。
        min_commits: 最小提交次数，为 None 则不筛选。如传入 0 则筛选提交次数 > 0 的 issue。
        require_qa: 是否要求已分配 QA（ca_5003 不为空），默认 True。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    version_id = get_version_id(version_name)
    if version_id is None:
        print("未找到版本: %s" % version_name)
        return []

    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", issue_type),
        build_condition("closeTime", "in_version", version_id),
    ]
    if require_qa:
        conditions.append(build_condition("ca_5003", "!=", None))
    if min_commits is not None:
        conditions.append(build_condition("vcsCommitTimes", ">", min_commits))
    return execute_custom_query(conditions)


def get_created_bugs_by_version(version_name):
    """获取指定版本新建的 Bug 列表。

    Args:
        version_name: 版本全名（如 "2026-03-06版本"）或特殊标识。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    version_id = get_version_id(version_name)
    if version_id is None:
        print("未找到版本: %s" % version_name)
        return []

    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", "bug"),
        build_condition("createTime", "in_version", version_id),
    ]
    return execute_custom_query(conditions)

def get_remaining_bugs():
    """获取剩余待修复的 Bug 列表（状态为待修复及修复中）。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", "bug"),
        build_condition("state", "in", [{"id": 14}, {"id": 15}]),
    ]
    # print(json.dumps(conditions, indent=2, ensure_ascii=False))
    return execute_custom_query(conditions)

def get_pending_test_demands():
    """获取已完成待测试的需求列表（提交次数大于 0 且已分配 QA）。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", "demand"),
        build_condition("state", "in", [{"id": 3}, {"id": 9}]),
        build_condition("ca_5003", "!=", None),
        build_condition("vcsCommitTimes", ">", 0),
    ]
    # print(json.dumps(conditions, indent=2, ensure_ascii=False))
    return execute_custom_query(conditions)

def get_pending_test_bugs():
    """获取已完成待测试的 Bug 列表。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", "bug"),
        build_condition("state", "in", [{"id": 13}, {"id": 16}]),
    ]
    return execute_custom_query(conditions)

def get_pending_verify_demands():
    """获取已制作完成待验收的需求列表（提交次数大于 0）。

    Returns:
        list: issue 列表，每个元素为 JNPM issue 对象。
    """
    conditions = [
        build_condition("project", "==", project_config.PROJECT_ID),
        build_condition("type", "in", "demand"),
        build_condition("state", "in", [{"id": 7}]),
        build_condition("vcsCommitTimes", ">", 0),
    ]
    return execute_custom_query(conditions)

if __name__ == "__main__":
    issues = get_created_issues_by_qa("浚淞", "2026-03-11 00:00:00", "2026-03-11 23:59:59")
    # issues = get_closed_issues_by_qa("沐风", "2026-02-26 00:00:00", "2026-02-26 23:59:59", issue_type="demand")
    # issues = get_finished_autonomous_task_by_qa("沐风", "2026-02-01 00:00:00", "2026-02-26 23:59:59")
    # issues = get_closed_issues_by_version("2026-03-10版本", issue_type="demand", min_commits=0)
    # issues = get_jnpm_issues_by_view_id(3874)
    # issues = get_pending_test_demands()
    # issues = get_pending_test_bugs()
    # issues = get_pending_verify_demands()
    for issue in issues:
        print(get_issue_brief(issue))
    print(len(issues))
