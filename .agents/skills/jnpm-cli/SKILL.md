---
name: jnpm-cli
description: 查询 JNPM 任务、搜索缺陷、查看评论和附件、生成 QA 报告。用于按明确授权创建、关联或更新 JNPM 单据、上传附件和发送超时提醒。默认项目为 T3。
---

# JNPM CLI

将 `$SkillDir` 设为当前 `SKILL.md` 所在目录。从用户的目标工作区调用，保持当前目录。无需 T3 源码或 MCP 服务。`config.json` 指定项目，默认 T3（5029）。对其他项目操作前核对项目 ID。

```powershell
$cli = Join-Path $SkillDir 'scripts/jnpm.py'
python -B -X utf8 $cli list-tools
python -B -X utf8 $cli describe-tool getIssue
python -B -X utf8 $cli call getIssue --args-json '{"issue_id":824388}'
```

复杂参数用 UTF-8 JSON 文件配合 `--args-file` 或通过 `--stdin` 输入。先检查进程退出码，再解析标准输出中的单个 JSON 和 `ok`。完整命令和错误码见 [命令契约](references/command-catalog.md)。

独立发行包可直接运行 `.\jnpm.exe list-tools`，命令参数与源码版一致。

## 凭据和换机

仅使用当前 Windows 用户的加密 Skill 配置 `~/.agents/credentials/unity-workflow.json` 中的 `jnpm` 项。正常调用不搜索其他工程、环境变量或历史聊天。首次安装或换机按 [凭据迁移](references/credentials.md) 操作。不要在对话、命令参数或版本库中放入 Token。

## 写入边界

只有用户明确授权后才使用 `--confirm-write`。评论、建单、更新、批量更新、关联、附件上传及 `query_issues_overdue(send_msg=true)` 默认预演。附件仅可来自本次工作目录，额外授权后才可用 `--allow-outside-workspace`。核对写后读回，退出码 6 表示部分完成或读回失败，先查当前状态，避免重复提交。飞书提醒需要独立的机器人授权，绝不复用 JNPM Token。
