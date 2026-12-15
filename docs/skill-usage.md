# 核对 Claude Code 的 Skill 使用

只在获得授权的本地会话记录上离线运行。显式传入同一任务的主会话 JSONL 和各子代理 JSONL，每个会话只传一次，结果按输入顺序输出。脚本不查找其他会话，也不输出对话、命令、路径或工具结果。

```powershell
py -3 -B -X utf8 scripts/analyze_skill_usage.py $mainSession @agentSessions
```

- `tool_calls` 按工具调用 ID 去重，覆盖所有工具。它不能单独衡量专业调查工作量或上下文消耗。
- `entry_reads` 与 `skill_calls` 分别统计有成功回执的入口 Read 和 Skill 调用。`distinct_entries` 按技能名跨会话去重。`extra_loads` 只在同一会话内累计同名入口第二次及以后的访问。首次跨角色阅读不会被计入。
- `script_mentions` 仅表示 Bash 命令中出现了相应脚本目录，不能证明执行成功。变量拼接路径、工具内部读取和其他客户端不在统计范围内。`unconfirmed_loads` 单列失败和缺回执的入口，`invalid_rows` 提示截断等格式问题。
- 重读可能来自分段读取、换库、规则更新或压缩恢复。按原始阶段抽查，区分必要重读、过早加载和重复取证。比较同类任务时统一统计范围，另看实际用量、原件复用和必测覆盖，不用减少工具次数替代验收。
