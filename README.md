# Unity-agent

手动工程任务在 Claude Code 中使用 `/unity-squad`。JNPM 自动派单使用一个本机 Orca Claude Code Bot。两种入口都由主会话按需调用 Claude Code 原生子代理。

## Claude Code 小队

在 **Unity-agent 仓库根目录**打开一个新的 Claude Code 会话，输入 `/unity-squad <任务和授权范围>`。例如 `/unity-squad 只读调查一份 GPU Hang 日志，列出证据和缺口，不修改项目`。这是项目级入口，不依赖用户级 Skill 安装或 Orca。

[Unity Squad](.agents/skills/unity-squad/SKILL.md) 按问题选择专家。复杂或高风险修改先独立评审方案，等用户批准后实施。开发自测后，独立评审和必测回归必须对应同一候选。提交、推送、MR、发布和工单回写另行授权。

## Windows 安装 Claude Code Custom Agents

在运行 Claude Code 或 Orca 的同一 Windows 账号下，从本仓库根目录运行 [setup.bat](setup.bat)。角色安装需要 Python 3.11+ 和 PyYAML。首次安装两个 CLI 还需 Node.js、npm 和字节内网。

```powershell
.\setup.bat             # 只预览，等同于 --dry-run
.\setup.bat --apply     # 安装角色、已有 Bot 的双库入口和缺失的 CLI，按需登录
.\setup.bat --check     # 检查本地配置、ByteCloud CN 登录和飞书用户文档读取权限
.\setup.bat --check-bot # 单独核实在线 Bot、工作区、Claude 联接和双库检索
```

首次 `--apply` 会用 npm 全局安装 PATH 中缺少的 `bytedcli` 和 `lark-cli`。按终端提示在浏览器确认 ByteCloud 登录。飞书首次使用需先配置应用，再以用户身份授权文档只读权限。已有登录会复用，取消或超时后可重新执行。详见[两个 CLI 的安装和检查](.agents/skills/README.md#cli-setup)。

仅做本地开发时，使用 `.\setup.bat --apply --skip-cli` 和 `.\setup.bat --check --skip-cli` 跳过这两个 CLI。默认预览不联网登录，`--check` 会联网验证飞书身份，不发起授权。

安装器将 `~/.claude/agents` 联接到本仓库的 [Claude Code 角色目录](.claude/agents/)，包括七个共享角色和一个[独立只读评审](.agents/agents/claude/unity_reviewer.md)。设置了 `CLAUDE_CONFIG_DIR` 时使用该配置目录。已有实体角色目录或其他联接时停止，不覆盖。

默认查找本机 Claude Bot“Unity工程协调官”。自定义名称请先设置 `$env:JNPM_ORCA_BOT = '实际名称'`。没有默认 Bot 且未指定名称时跳过 Bot 安装。匹配后为该 Bot 生成 [find-local-skill 双库入口](tools/orca/templates/claudecode/skills/find-local-skill/SETUP.md)，升级前自动备份旧版。安装器不创建 Bot 或注册全局技能。仅需角色时使用 `py -3 -B -X utf8 scripts/install_links.py --claude-agents --install`。

安装后新开 Claude Code 会话，用 `/agents` 核对 `unity_*` 角色。仓库更新后无需复制文件；移动仓库后需重新核对联接。需要其他客户端或共享技能时，参见[四端安装与检查](.agents/skills/README.md#four-clients)。

## JNPM V2.2 · 单 Orca Claude Bot（试点）

复杂调查交给主责专家，主会话按[阶段和角色复用证据](.agents/skills/unity-squad-core/references/evidence-reuse.md)。引擎自测和独立复测可使用 [unity-engine-test](.agents/skills/unity-engine-test/SKILL.md)。[本地会话统计](docs/skill-usage.md)用于核实实际调用与重复读取，独立于工单收件协议。

1. 在 Orca 登记现有 [T3-FullStack 工作区](T3-FullStack/AGENTS.md)，在本机创建一个 Claude Code Bot，身份使用 [Unity工程协调官](bots/claude/unity_coordinator.md)。若名称不同，设置 `JNPM_ORCA_BOT`。
2. 按上面的命令预览、安装和检查，在新 Chat 核实 `/find-local-skill` 和自定义角色。再按 [JNPM Adapter](tools/jnpm-adapter/README.md) 运行 `bot demo` 验证原生子代理、真人问答和双通道交付。
3. 每单独立 Chat，串行使用同一工作区。`bot once` 只调查，`bot plan` 只确认方案，`bot resolve` 才允许在原 Chat 真人批准本版方案后实施。Claude Code 在原 Chat 自主补证、处理审批与返工，报告后只回一次 `done`。Python 等待结束并串行结算，收件中断用 `bot wait` 接回原单，不重新派发。

[进度与交接](docs/jnpm-loop-progress.md)：V2.1 已验证调查、方案复核、人工决策和双通道收件。V2.2 已回放历史回执，新单自主推进和真实 Unity 修复回归仍待验证。
