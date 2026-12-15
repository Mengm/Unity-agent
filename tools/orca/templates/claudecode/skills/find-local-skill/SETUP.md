# Setup：Orca Bot 按需发现 Unity-agent 与 T3 技能

适用于 Windows 上已有的本机 Orca Claude Code Bot。安装器只为目标 Bot 添加一个 `find-local-skill` 入口。已知任务沿用原有路由，查找技能或缺少明确流程时才读取本地技能元数据。

## 1. 核对环境

- 使用 Python 3.11+ 和 PyYAML。安装器将所用解释器和查找脚本的路径写入 Bot 版 `SKILL.md`，供 Git Bash 调用。
- `tools/orca/find_skill.py` 从自身所在的 Unity-agent 检出定位 `.agents/skills`。可选的 `~/.agents/find-local-skill.json` 中的 `repository` 应指向同一仓库根目录，保留已有 `excluded_names`。
- 工作区依次取 `JNPM_LOOP_WORKSPACE`、`~/orca/jnpm-adapter/workspace.json` 的 `workspace`、本仓库下的 `T3-FullStack`。T3 库位于工作区的 `Project-T3/.claude/skills`。确认项目联接指向已授权的目录。

## 2. 接入 Bot

1. 默认匹配“Unity工程协调官”。自定义名称请在 PowerShell 设置 `$env:JNPM_ORCA_BOT = '实际名称'`。安装器按 `~/.orca/bots/*/bot.json` 匹配本机 Claude Bot，不依赖目录名。未指定且没有默认 Bot 时跳过此项。
2. 在 Unity-agent 根目录运行 `.\setup.bat` 预览。检查路径，需要更新时先比较已有文件。运行 `.\setup.bat --apply` 生成 `<Bot 主目录>/skills/find-local-skill/` 下的 `SKILL.md` 和 `SETUP.md`。四端安装也执行此步骤。不要直接复制未渲染的模板。
3. 用 `.\setup.bat --check` 核对本地内容。用 `.\setup.bat --check-bot` 额外核对在线 Bot 身份、工作区登记及 Orca 管理的 Claude 技能联接。两者都验证共享库的 `jnpm-cli`、T3 范围的共享 `download-run-pc-zip` 和项目独有的 `issue-detail` 返回路径，不执行匹配的技能。
4. 新开 Bot 聊天验收。仅凭 `orca skills installed --json` 中的同名共享库条目无法确认 Bot 已加载双库入口。不要手动改写宿主联接、注册整个技能库或修改 `SOUL.md`。

## 3. 只读验收

在允许访问对应技能库的聊天中测试。**Lookup only. Do not run any matched workflow.** 以下是聊天提示，不是底层 Python CLI 命令。

- `/find-local-skill 在 T3 中仅查找 jnpm-cli，返回路径。` → 同名时选 `Unity-agent/.agents/skills/jnpm-cli/SKILL.md`，指定 CLI 的工单交接仍遵守交接协议。
- `/find-local-skill 仅在共享库查找 jnpm-cli，返回路径。` → 返回 `Unity-agent/.agents/skills/jnpm-cli/SKILL.md`，不扫描 T3。
- `/find-local-skill 在 T3 中按关键词“GPU Hang”“崩溃”检索，只列候选。` → 最多三个去重结果；确认共享库的相关项不会被项目低相关项挤掉。
- `/find-local-skill 在 T3 中按关键词 test-command 搜索，不要精确点名调用。` → 不应隐式返回标为 `disable-model-invocation: true` 的 `test-command`。
- 不带斜杠命令，单独提问「帮我找一个本地技能，能查 T3 的 JNPM 完整详情吗？只查找。」检查是否自动选择此入口。显式调用成功不等于自然语言触发已验证。

关键词结果按名称全匹配、命中词数、名称命中词数排序，同分优先共享库，最多三项。同库同分时优先匹配完整英文标识符，仍保留子串匹配。同名先保留共享定义再匹配，项目副本独有的关键词不会命中。禁用、排除、仅限显式调用或元数据损坏时不得绕用同名副本。T3 范围继续读取项目规则。精确名仅用于用户明确指定的技能，最多返回一项。检索遵守排除项和适用的 Codex 技能规则；返回路径不授予执行、写入或发布权限。

## 4. 排障和回退

- `Skipped unreadable skill metadata` 表示该条目未纳入检索，覆盖不完整。检查提示中的文件及 YAML 格式，不要为补全结果而绕过禁用规则。
- Python 依赖错误、库路径不符或共享查找器接口变化时停止，核对依赖与路径后再验收。共享库升级后重新运行上述用例。
- 仓库、解释器或工作区移动后重新预览并安装。升级时原目录备份到 `<Bot 主目录>/find-local-skill-backup-<时间>/`。回退时将当前入口移出 `skills/`，按需将备份恢复到原位，再新开聊天验证。
