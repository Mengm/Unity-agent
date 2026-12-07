# -*- coding: utf-8 -*-
"""超时提醒核心逻辑：配置、issue 获取与消息发送。"""
import time

from . import common_config
from . import project_config
from . import jnpm_utils
from . import lark_utils

# ── 提醒配置 ──────────────────────────────────────────────────────────────

REMIND_CONFIGS = {
    "bug_need_test": {
        "utils": jnpm_utils.get_pending_test_bugs,
        "user_field": "ca_5003",
        "state_name": "修复完成",
        "description": "已修复待测试Bug",
        "card_title": "已修复待测试Bug提醒",
        "card_content_start": "<at email=%s@bytedance.com></at> 以下Bug已修复超过 **<font color='red'>%s</font>** 工作日 请及时测试！",
    },
    "demand_need_test": {
        "utils": jnpm_utils.get_pending_test_demands,
        "user_field": "ca_5003",
        "state_name": "验收完成",
        "description": "已验收待测试需求",
        "card_title": "已验收待测试需求提醒",
        "card_content_start": "<at email=%s@bytedance.com></at> 以下需求已验收超过 **<font color='red'>%s</font>** 工作日 请及时测试！",
    },
    "demand_need_verify": {
        "utils": jnpm_utils.get_pending_verify_demands,
        "user_field": "verifier",
        "state_name": "制作完成",
        "description": "已完成待验收需求",
        "card_title": "已完成待验收需求提醒",
        "card_content_start": "<at email=%s@bytedance.com></at> 以下需求已完成超过 **<font color='red'>%s</font>** 工作日 请及时验收！",
    },
}


def get_remind_issues(remind_config):
    """获取符合条件的 issue 并按人员汇总。

    Args:
        remind_config: REMIND_CONFIGS 中的某个配置项。

    Returns:
        dict: {username: [(issue_str, issue_link, issue_type, delay_days), ...]}
    """
    issues = remind_config["utils"]()
    remind_dict = {}
    for issue in issues:
        issue_id = issue.get("id")
        records = jnpm_utils.get_jnpm_histories(issue_id)
        rlen = len(records)
        for index in range(rlen):
            issue_str, issue_link, issue_type = jnpm_utils.get_issue_brief(issue)
            try:
                record = records[-1 - index]
                change = record["changelist"][0]
                if change["property"]["name"] == "state":
                    if change["newValue"]["fullName"] == remind_config["state_name"]:
                        operateTime = record["operateTime"] // 1000
                        ts = int(time.time())
                        duration = jnpm_utils.calculate_workday_duration(ts, operateTime)
                        if duration > 3600 * 24 * common_config.DELAY_DAYS:
                            delay_days = round(duration / (3600 * 24), 1)
                            for customAttribute in issue["customAttributes"]:
                                if customAttribute.get("name") == remind_config["user_field"]:
                                    user = customAttribute["values"][0]["name"]
                                    if not remind_dict.get(user):
                                        remind_dict[user] = []
                                    remind_dict[user].append(
                                        (issue_str, issue_link, issue_type, delay_days)
                                    )
                                    break
                        break
            except Exception:
                continue
    return remind_dict


def send_remind_cards(remind_config, result):
    """将超时提醒结果通过飞书卡片发送给对应用户。

    Args:
        remind_config: REMIND_CONFIGS 中的某个配置项。
        result: get_remind_issues 返回的结果字典。
    """
    card_title = remind_config["card_title"]
    for user, user_issues in result.items():
        if not user_issues:
            continue
        user_issues_sorted = sorted(user_issues, key=lambda x: x[3], reverse=True)
        card_content = [remind_config["card_content_start"] % (user, common_config.DELAY_DAYS)]
        for issue in user_issues_sorted:
            card_content.append("%s [%s](%s) 延期 %s 天" % (issue[2], issue[0], issue[1], issue[3]))
        if project_config.IS_DEBUG and not project_config.DEFAULT_USER:
            raise RuntimeError(
                "JNPM_DEBUG 已开启，但 JNPM_DEBUG_USER 未设置。配置方法："
                "在当前 PowerShell 会话执行 $env:JNPM_DEBUG_USER='<username>'，"
                "或写入个人 MCP/任务环境变量；<username> 使用 JNPM/Lark 用户名，例如 zhangsan.xxx。"
            )
        send_to = project_config.DEFAULT_USER if project_config.IS_DEBUG else user
        lark_utils.send_card(card_title, "\n".join(card_content), [send_to])
