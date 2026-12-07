# -*- coding: utf-8 -*-
"""JNPM 自定义查询条件生成器。

提供 build_condition 和 build_payload 两个核心方法，
用于替代各处手动拼装 queryConditions 和 payload 的冗余代码。

使用示例:
    from .query_builder import build_condition, build_payload

    conditions = [
        build_condition("project", "==", PROJECT_ID),
        build_condition("type", "in", "demand"),
        build_condition("state", "not_in", "closed"),
        build_condition("ca_5003", "in", user_id),
        build_condition("vcsCommitTimes", ">", 0),
    ]
    payload = build_payload(conditions)
"""
from . import common_config
from . import project_config

# ====== 关系运算符映射 ======
OPERATOR_MAP = {
    "==": 1, "!=": 2, ">": 3, ">=": 4, "<": 5, "<=": 6,
    "in": 7, "not_in": 8, "contains": 9, "not_contains": 10,
    "between": 11, "in_version": 12, "contains_any": 13, "not_contains_any": 14,
}

# 需要子查询的属性及其 targetEntity
_SUB_QUERY_ATTRS = {
    "type": "issue_type",
    "state": "issue_state",
}

# user 类型的属性，expression 为 [{"id": x}, ...]
_USER_ATTRS = {"assignee", "creator", "ca_5003", "participators"}

# version 类型的属性
_VERSION_ATTRS = {"version"}


def build_condition(attr, op, value=None):
    """构建单个 queryCondition。

    Args:
        attr: 属性名，如 "project", "type", "state", "ca_5003", "vcsCommitTimes" 等。
        op: 运算符字符串，如 "==", "!=", ">", "in", "between", "in_version" 等。
        value: 表达式值，类型根据场景不同：
            - project: int (PROJECT_ID)
            - type/state + "in"/"not_in": str 或 list[str]，如 "demand" 或 ["demand", "bug"]
            - ca_5003/assignee + "in": int 或 list[int] (user_id)
            - ca_5003 + "!=": None（表示字段不为空）
            - vcsCommitTimes + ">": int
            - closeTime/createTime/finishTime + "between": [start_ts, end_ts]
            - closeTime/createTime + "in_version": int (version_id)
            - version + "in": int 或 list[int] (version_id，支持 -1/-2/-3 特殊值)
            - type + "in" + list[dict]: 直接传入 id 列表，如 [{"id": 22}]

    Returns:
        dict: 可直接放入 queryConditions 数组的条件对象。
    """
    rel_op = OPERATOR_MAP[op]

    # project: expressionType=1, expression={"id": value}
    if attr == "project":
        return {
            "attributeName": attr,
            "relationalOperator": rel_op,
            "expressionType": 1,
            "expression": {"id": value},
        }

    # type/state + in/not_in: 子查询
    if attr in _SUB_QUERY_ATTRS and op in ("in", "not_in"):
        # 支持直接传入 id 列表，如 [{"id": 22}]
        if isinstance(value, list) and len(value) > 0 and isinstance(value[0], dict):
            return {
                "attributeName": attr,
                "relationalOperator": rel_op,
                "expressionType": 2,
                "expression": value,
                "connector": None,
                "priority": None,
            }
        if isinstance(value, str):
            value = [value]
        return {
            "attributeName": attr,
            "relationalOperator": 7,
            "expressionType": 3,
            "expression": {
                "targetEntity": _SUB_QUERY_ATTRS[attr],
                "queryConditions": [{
                    "attributeName": "type",
                    "relationalOperator": OPERATOR_MAP[op],
                    "expressionType": 2,
                    "expression": value,
                }],
            },
            "connector": None,
            "priority": None,
        }

    # user 类型属性
    if attr in _USER_ATTRS:
        if op == "!=" and value is None:
            return {
                "attributeName": attr,
                "relationalOperator": 2,
                "expressionType": 1,
                "expression": None,
                "connector": None,
                "priority": None,
            }
        ids = value if isinstance(value, list) else [value]
        return {
            "attributeName": attr,
            "relationalOperator": rel_op,
            "expressionType": 2,
            "expression": [{"id": uid} for uid in ids],
            "connector": None,
            "priority": None,
        }

    # version 属性
    if attr in _VERSION_ATTRS:
        ids = value if isinstance(value, list) else [value]
        return {
            "attributeName": attr,
            "relationalOperator": rel_op,
            "expressionType": 2,
            "expression": [{"id": vid} for vid in ids],
            "connector": None,
            "priority": None,
        }

    # 时间属性 + in_version
    if op == "in_version":
        return {
            "attributeName": attr,
            "relationalOperator": 12,
            "expressionType": 2,
            "expression": [{"id": value}],
            "connector": None,
            "priority": None,
        }

    # 时间属性 + between
    if op == "between" and isinstance(value, list):
        return {
            "attributeName": attr,
            "relationalOperator": 11,
            "expressionType": 2,
            "expression": value,
            "connector": None,
            "priority": None,
        }

    # state + 直接 id 列表 (如 [{"id": 3}, {"id": 9}])
    if isinstance(value, list) and len(value) > 0 and isinstance(value[0], dict):
        return {
            "attributeName": attr,
            "relationalOperator": rel_op,
            "expressionType": 2,
            "expression": value,
            "connector": None,
            "priority": None,
        }

    # 默认: integer/simple 类型 (如 vcsCommitTimes)
    return {
        "attributeName": attr,
        "relationalOperator": rel_op,
        "expressionType": 1,
        "expression": value,
        "connector": None,
        "priority": None,
    }


def build_payload(conditions, retain_attrs=None, group_attrs=None):
    """构建自定义查询的完整 payload。

    Args:
        conditions: queryCondition 列表（由 build_condition 生成）。
        retain_attrs: 保留属性名列表，默认 ["id", "type", "ca_5003", "verifier"]。
        group_attrs: 分组属性名列表，默认 ["ca_5003"]。

    Returns:
        dict: 可直接作为请求 body 的 payload。
    """
    if retain_attrs is None:
        retain_attrs = ["id", "type", "ca_5003", "verifier"]
    if group_attrs is None:
        group_attrs = ["ca_5003"]
    return {
        "customQuery": {
            "retainAttributeNames": retain_attrs,
            "groupAttributeNames": group_attrs,
            "queryConditions": conditions,
            "aggregateConditions": [{"function": "count"}],
            "targetEntity": "issue",
        },
        "projectId": project_config.PROJECT_ID,
        "limit": 20000,
        "offset": 0,
        "hierarchicalView": True,
    }


def execute_custom_query(conditions, retain_attrs=None, group_attrs=None):
    """执行自定义查询并返回 issue 列表。

    Args:
        conditions: queryCondition 列表。
        retain_attrs: 保留属性名列表。
        group_attrs: 分组属性名列表。

    Returns:
        list: issue 列表。
    """
    import requests
    import json

    url = common_config.JNPM_URL + "v1/open-api/custom-queries/execute"
    payload = build_payload(conditions, retain_attrs, group_attrs)
    headers = {
        'PRIVATE-TOKEN': project_config.get_jnpm_token(),
        'Content-Type': 'application/json',
    }
    response = requests.request("PUT", url, headers=headers, allow_redirects=False, data=json.dumps(payload), timeout=30)
    result = json.loads(response.text)["payload"]
    return result["entities"]
