---
name: lark-group-notify
description: Create or reuse a private Feishu/Lark group, add the current user and named recipients, and send a bot-authored message that truly @mentions each recipient with native post at nodes. Share a Codebase or GitLab MR to an existing group, @ a reviewer and verify the mention. Use when the user asks to 发 MR 到群里、邀请评审、拉群、拉人、建飞书群、让机器人把 MR/链接/说明/通知发给某人、在群里 @ 某人，或以后不想自己手动发飞书消息。
---

# 飞书拉群通知

以本 SKILL.md 的真实目录解析脚本和依赖，遇到目录联接先解析到目标目录。飞书操作前先读 [lark-shared](../lark-shared/SKILL.md) 和 [lark-im](../lark-im/SKILL.md)。确认目标群、收件人、消息内容和机器人发送身份。先预览，授权后发送。

## 已有群的 MR 评审邀请

向指定群分享 Codebase 或 GitLab MR 并 @ 已有成员时，使用 Node.js 脚本 `scripts/send_mr_review.mjs`。从用户或 MR 详情取得标题和链接，核对群 ID。传精确群昵称或用 `--reviewer-id ou_xxx` 替换 `--reviewer`。重名、别名不确定或查无成员时核对 open_id，避免猜测。

```powershell
node scripts/send_mr_review.mjs --chat-id oc_xxx --reviewer "群昵称" --mr-url "https://code.byted.org/group/repo/merge_requests/123" --mr-title "修复摘要" --details "请关注兼容性" --dry-run
```

- 预览核对 chat、reviewer、bot 和原生 at 节点。发送时移除 `--dry-run`，保留相同参数。脚本默认直接发送，使用群、成员和 MR 链接计算幂等键。
- 机器人不在群时报告 `bot_not_in_chat`，只有用户明确同意邀请机器人后才加 `--add-bot`。脚本先验证入群，再用 bot 发消息。该流程只匹配已有评审人。
- 以 `mention_verified: true` 为成功标准。回报 message_id 和 message_app_link。若回读失败或缺少目标 @，保留消息 ID，先查询原消息，避免重复发送。撤回需要用户明确授权。

## 普通通知与建群

使用 `scripts/lark_group_notify.py` 完成联系人解析、群聊复用或创建、成员加入和机器人原生 @ 消息发送。下列参数与成功标准适用于此 Python 入口。

## 安全约束

- 在执行写操作前确认用户已经明确指定收件人、消息内容，并同意由机器人建群和发送。
- 始终先运行 `--dry-run`。检查解析出的姓名、邮箱、部门和计划使用的群；随后才用相同参数加 `--yes` 执行。
- 联系人重名或匹配不唯一时停止，让用户选择；不得猜测。
- 默认复用同名且由机器人管理的私有群，避免重复建群。仅在用户明确要求新群时传 `--force-new`。
- 使用机器人发送；不得回退到用户身份发送。用户身份只用于把其他成员加入机器人创建的群。
- 不要把 `<at>` 写进 Markdown。脚本会构造飞书 `post` 的独立 `at` 节点，确保产生真实通知。
- 群已创建但后续步骤失败时，不要删除群或静默重试建群；报告 `chat_id` 和失败阶段。

## 输入准备

收集以下信息：

- 一个或多个联系人姓名、英文名、邮箱或 `ou_` Open ID。
- 要发送的完整消息。多行内容优先写入工作区临时 UTF-8 文件并使用 `--message-file`。
- 可选群名。省略时使用稳定群名 `Codex 通知｜<联系人>`，后续同一组联系人会复用该群。

## 执行

脚本只依赖 Python 标准库和已配置的 `lark-cli`。如果受限 shell 的 PATH 中没有 `python`，使用当前工作区依赖中提供的 Python 绝对路径。

```powershell
# 1. 只读预览：解析联系人、搜索可复用群、验证消息 payload
python scripts/lark_group_notify.py `
  --recipient chimo `
  --message-file .\message.md `
  --dry-run

# 2. 用户已授权该发送动作后执行
python scripts/lark_group_notify.py `
  --recipient chimo `
  --message-file .\message.md `
  --yes
```

多个收件人时重复 `--recipient`。需要指定群名或强制新群时：

```powershell
python scripts/lark_group_notify.py `
  --recipient chimo `
  --recipient alice@example.com `
  --group-name "MR 评审" `
  --message "请查看这个 MR。" `
  --force-new `
  --yes
```

## 结果处理

- 成功必须看到顶层 `ok: true`、`chat_id` 和 `message_id`。
- `invalid_id_list`、`not_existed_id_list` 或 `pending_approval_id_list` 任一非空时，脚本会在发消息前失败；向用户报告未加入的成员。
- 如果用户身份缺少联系人搜索或群成员写权限，按 `$lark-shared` 的最小 scope 授权流程处理。
- 完成后删除为 `--message-file` 创建的临时消息文件。

## 权限

| 身份 | 用途 | 主要 scope |
|---|---|---|
| bot | 搜索/创建群、发送消息 | `im:chat:read`, `im:chat:create`, `im:message:send_as_bot` |
| user | 搜索联系人、把收件人加入群 | `contact:user:search`, `im:chat.members:write_only` |
