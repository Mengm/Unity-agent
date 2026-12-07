# -*- coding: utf-8 -*-
import requests
import json
from . import common_config


def send_card(title, content, users=None, groups=None):
    """通过飞书机器人发送卡片消息。

    Args:
        title: 卡片标题，纯文本格式。
        content: 卡片正文内容，支持 lark_md 格式。
        users: 接收消息的用户邮箱前缀列表，如 ["mufeng", "junsong"]。
        groups: 接收消息的群组 ID 列表。
    """
    users = users or []
    groups = groups or []
    if not common_config.ROBOT_TOKEN:
        raise RuntimeError("JNPM_ROBOT_TOKEN 未配置，不能发送飞书提醒")
    url = "https://jng-robot.bytedance.net/open-api/v1/card"
    card = {
        "config": {
            "wide_screen_mode": True
        },
        "elements": [
            {
                "tag": "div",
                "text": {
                    "content": content,
                    "tag": "lark_md"
                }

            }
        ],
        "header": {
            "template": "blue",
            "title": {
                "content": title,
                "tag": "plain_text"
            }
        }
    }
    payload = json.dumps({
        "botId": common_config.ROBOT_ID,
        "groupIds": groups,
        "userMails": users,
        "content": json.dumps(card),
    })
    headers = {
        'PRIVATE-TOKEN': common_config.ROBOT_TOKEN,
        'Content-Type': 'application/json'

    }
    response = requests.request("POST", url, headers=headers, allow_redirects=False, data=payload, timeout=30)
    if response.status_code < 200 or response.status_code >= 300:
        raise RuntimeError(f"飞书机器人 HTTP {response.status_code}")
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("飞书机器人响应不是 JSON") from exc
    if isinstance(result, dict):
        error_code = result.get("errorCode", result.get("code", 0))
        success = result.get("success")
        if error_code not in (None, 0, "0") or success is False:
            message = result.get("errorMessage") or result.get("message") or "业务拒绝"
            raise RuntimeError(f"飞书机器人发送失败: {message}")
    return result
