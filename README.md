# Unity-agent

直接在工作区描述目标、证据和授权范围。Agent 可以独立完成任务，按需查找[专业技能](.agents/skills/README.md)或使用[可选角色](.agents/agents/)。例如“只读分析这份 Windows Player 转储，核对实际加载版本，给出因果依据与未确认项”。不需要先选队或执行专用命令。

七个共享角色的技能条件维护在 [.agents/agents](.agents/agents/) 的 `skills` 和 `optional_skills`。按当前步骤选读，项目 QA 跟随目标工作区，未覆盖的流程可用 `find-local-skill`。角色说明不授予额外权限，也不隔离全局技能。保留现有角色的本地定制后，可用 `python -B scripts/generate_agents.py --install-codex-user` 同步个人 Codex，再加 `--check` 校验。

支持原生目标的客户端可以显式使用 `/goal`。普通对话、原生目标和自动工单的权限边界见[设计与迁移说明](docs/design/skill-first.md)。JNPM 新派单在本机 Orca Claude Code Bot 的独立 Chat 中自动发送原生 `/goal`，遵守原单的[宿主协议](tools/jnpm-adapter/protocol/orca-host.md)。

日常可以用 [goal-setter](.agents/skills/goal-setter/SKILL.md) 整理需求，例如 `/goal-setter 把上面的讨论整理成可粘贴的 /goal，保留只读限制`。它只拟定目标，不启动循环。仓库技能目录联接或[四端安装](.agents/skills/README.md#four-clients)提供技能入口；下面只安装角色的流程不会注册全局技能。JNPM 的只读制定员在生成时已包含同一套规则。

## Windows 安装（四端统一）

在运行 Claude Code、Codex、Gemini CLI、Antigravity 或 Orca 的同一 Windows 账号下，从本仓库根目录运行 [setup.bat](setup.bat)。安装需要 Python 3.11+ 和 PyYAML。首次安装两个 CLI 还需 Node.js、npm 和字节内网。

```powershell
.\setup.bat             # 只预览，等同于 --dry-run
.\setup.bat --apply     # 安装四端角色、个人指令文件、用户技能、已有 Bot 的双库入口和缺失的 CLI，按需登录
.\setup.bat --check     # 检查本地配置、ByteCloud CN 登录和飞书用户文档读取权限
.\setup.bat --check-bot # 单独核实在线 Bot、工作区、Claude 联接和双库检索
.\setup.bat --apply --adopt # 备份已核对的冲突后再联接
```

首次 `--apply` 会用 npm 全局安装 PATH 中缺少的 `bytedcli` 和 `lark-cli`。按终端提示在浏览器确认 ByteCloud 登录。飞书首次使用需先配置应用，再以用户身份授权文档只读权限。已有登录会复用，取消或超时后可重新执行。详见[两个 CLI 的安装和检查](.agents/skills/README.md#cli-setup)。

仅做本地开发时，使用 `.\setup.bat --apply --skip-cli` 和 `.\setup.bat --check --skip-cli` 跳过这两个 CLI。默认预览不联网登录，`--check` 会联网验证飞书身份，不发起授权。

安装器统一为四个客户端建立联接：角色目录（`~/.claude/agents`、`~/.codex/agents`、`~/.gemini/agents`、`~/.gemini/config/agents`）、个人指令文件（本仓库的 `.claude/CLAUDE.md`、`.codex/AGENTS.md`、`.gemini/GEMINI.md`、`antigravity/GEMINI.md` 分别链接到 `~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md`、`~/.gemini/config/GEMINI.md`）、仓库内 `.claude/skills` 以及 `USER_SKILLS` 列出的共享技能和 `CODEX_SKILLS` 列出的 Codex 目录符号链接。角色目录包括七个共享角色和两个只读角色：[独立评审](.agents/agents/claude/unity_reviewer.md)、[目标制定员](.agents/agents/claude/unity_goal_setter.md)。设置了 `CLAUDE_CONFIG_DIR` 或 `CODEX_HOME` 时使用对应配置目录。已有实体目录或文件、其他联接时停止，不覆盖；用 `--adopt` 备份后再切换。

默认查找本机 Claude Bot“Unity工程协调官”。自定义名称请先设置 `$env:JNPM_ORCA_BOT = '实际名称'`。没有默认 Bot 且未指定名称时跳过 Bot 安装。匹配后为该 Bot 生成 [find-local-skill 双库入口](tools/orca/templates/claudecode/skills/find-local-skill/SETUP.md)，升级前自动备份旧版。安装器不创建 Bot 或注册全局技能。仅需角色时使用 `py -3 -B -X utf8 scripts/install_links.py --claude-agents --install`。

安装后新开 Claude Code 或 Codex 会话，用 `/agents` 核对 `unity_*` 角色。个人指令文件的标准文本保存在本仓库对应位置，直接被联接，修改仓库即全局生效。仓库更新后无需复制文件；移动仓库后需重新核对联接。四端联接细节见[四端安装与检查](.agents/skills/README.md#four-clients)。

## JNPM V2.4 · 单 Orca Claude Bot（试点）

按[方案 B+](docs/design/jnpm-goal-b-plus.md)，新单只投递一次原生 `/goal`。协调官先核单，由 `unity_goal_setter` 拟定目标和验收条件。完整目标和逐项证据留在原会话的详细记录里，聊天中直接说发现、影响和下一步。已有 V2.2、V2.3 的方案和修复任务沿用原授权。

调查可直接使用原件，按证据选择工具。引擎自测和独立复测可使用 [unity-engine-test](.agents/skills/unity-engine-test/SKILL.md)。[本地会话统计](docs/skill-usage.md)用于核实实际调用与重复读取，独立于工单收件协议。

1. 在 Orca 登记现有 [T3-FullStack 工作区](T3-FullStack/AGENTS.md)，在本机创建一个 Claude Code Bot，身份使用 [Unity工程协调官](bots/claude/unity_coordinator.md)。若名称不同，设置 `JNPM_ORCA_BOT`。
2. 按上面的命令预览、安装和检查，在新 Chat 核实 `/find-local-skill` 和自定义角色。按 [JNPM Adapter](tools/jnpm-adapter/README.md) 核对本机 Bot 身份及工作区。
3. 每单独立 Chat，串行使用同一工作区。`bot plan --issue <ID>` 只读拟案，真人确认后结束。`bot resolve` 持续按优先级取单，结算后立即重新扫描，空队列每 5 分钟扫描一次。加 `--issue <ID>` 只处理指定单。`resolve` 无须真人审批，主动复现并开展对照实验，确认当前可修复缺陷后自动修复，同一候选通过独立评审与必测后提交、推送并创建草稿 MR。实验后仍缺证或确实受阻时记录结果和限制，按 `unresolved` 结束并释放工作区。收件中断后重启 `bot resolve` 可续接原修复并继续取单，`bot wait` 仅接回原单。

[进度与验收](docs/jnpm-loop-progress.md)记录原生目标的验证范围和专用 Bot 的待验收项。
