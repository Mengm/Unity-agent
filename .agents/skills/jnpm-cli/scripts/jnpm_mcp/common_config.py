# -*- coding: utf-8 -*-
import os
# 江南小甜甜
ROBOT_ID = "cli_9d168c6f57f5d103"
ROBOT_TOKEN = os.environ.get("JNPM_ROBOT_TOKEN", "").strip()

from .project_config import API_URL as JNPM_URL
ISSUE_URL_PREFIX = "https://jn-pm.bytedance.net/projects/issues/"

# 标题最大长度
DESC_MAX_LEN = 32

# 超时提醒天数阈值（不含周末）
DELAY_DAYS = 3
