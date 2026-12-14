# Setup：Orca Bot 按需发现 Unity-agent 与 T3 技能

适用于 Windows 上的 Orca `claudeCode` Bot。Bot 只注册一个 `find-local-skill` 入口。已知任务直接走原有路由；只有查找技能或缺少明确流程时才查询本地库。检索时由本机 Python 读取技能元数据，不把整个技能目录或正文注入聊天。

## 1. 核对环境

- Python 3.11+ 和同一解释器可导入的 PyYAML。使用 Git Bash，执行 `python -P -B -X utf8 -c 'import sys, yaml; print(sys.version.split()[0], yaml.__version__)'`。此处使用 `-P` 而非 `-I`，以便发现安装在用户目录的 PyYAML。
- 共享库：`F:/Agents/Unity-agent/.agents/skills`。必须存在 `find-local-skill/scripts/find_local_skill.py`，并提供 `read_settings`、`read_codex_rules`、`read_frontmatter`、`find_skills`。Bot 复用这些函数；原脚本的 CLI 本身不接受 `t3` 或 `shared` 参数。
- T3 库：`F:/T3-FullStack/Project-T3/.claude/skills`，仅 `t3` 模式需要。先核实工作区联接指向已授权的项目。
- 可选配置：`~/.agents/find-local-skill.json`。若文件存在，`repository` 应为共享库的仓库根 `F:/Agents/Unity-agent`，不是 `.agents/skills` 子目录。保留已有 `excluded_names`。若实际路径不同，在授权范围内统一配置和入口中的路径；不要把另一个检出当作回退来源。

## 2. 接入 Bot

1. 在 Orca 确认目标 Bot 的主目录。默认位置为 `%USERPROFILE%\.orca\bots\claudecode`。
2. 将本说明及同目录的 **Bot 版** `SKILL.md` 放到 `<Bot 主目录>/skills/find-local-skill/`。若已有版本，先备份到技能目录外并查看差异。共享库中的同名 `SKILL.md` 不是此双库入口，不要相互覆盖。
3. 让 Orca 管理宿主链接。**Do not edit generated skill links or register the two libraries wholesale.** 不需要修改 `SOUL.md`、全局 Claude 配置或两个项目的源码。
4. 检查 `orca skills installed --json` 中包含支持 `claude` 的 `find-local-skill`。个人 `agent-skills` 目录里有同名条目不代表 Bot 入口已生效。用新聊天中的 `/find-local-skill` 验证实际加载的是 Bot 版双库说明。若当前聊天仍显示旧版，先核对链接目标，再用新聊天复核。

## 3. 只读验收

在允许访问对应技能库的聊天中测试。**Lookup only. Do not run any matched workflow.** 以下是聊天提示，不是底层 Python CLI 命令。

- `/find-local-skill 在 T3 中仅查找 jnpm-cli，返回路径。` → 同名时选 `Project-T3/.claude/skills/jnpm-cli/SKILL.md`。
- `/find-local-skill 仅在共享库查找 jnpm-cli，返回路径。` → 返回 `Unity-agent/.agents/skills/jnpm-cli/SKILL.md`，不扫描 T3。
- `/find-local-skill 在 T3 中按关键词“GPU Hang”“崩溃”检索，只列候选。` → 最多三个去重结果；确认共享库的相关项不会被项目低相关项挤掉。
- `/find-local-skill 在 T3 中按关键词 test-command 搜索，不要精确点名调用。` → 不应隐式返回标为 `disable-model-invocation: true` 的 `test-command`。
- 不带斜杠命令，单独提问「帮我找一个本地技能，能查 T3 的 JNPM 完整详情吗？只查找。」检查是否自动选择此入口。显式调用成功不等于自然语言触发已验证。

关键词结果按名称全匹配、命中词数、名称命中词数排序，同分优先 T3；同名匹配保留 T3。精确名仅用于用户明确指定的技能，最多返回一项。检索遵守排除项和适用的 Codex 技能规则；返回路径不授予执行、写入或发布权限。

## 4. 排障和回退

- `Skipped unreadable skill metadata` 表示该条目未纳入检索。检查提示中的文件及 YAML 格式，不要为补全结果而绕过禁用规则。
- Python 依赖错误、库路径不符或共享查找器接口变化时停止，核对依赖与路径后再验收。共享库升级后重新运行上述用例。
- 回退时只恢复之前的 Bot 版目录；首次安装则将该目录移出 Bot 的 `skills/`。不要删除共享库、项目技能或用户配置。新开聊天验证回退结果。
