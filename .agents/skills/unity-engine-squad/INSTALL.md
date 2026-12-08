# 安装 Unity 四个小队

**Windows 本地仓库安装**　已有 Unity-agent 仓库时，在仓库根目录运行 `python -B scripts/generate_agents.py`，再依次运行 `python -B scripts/install_links.py --dry-run`、`--install` 和 `--check`（后两步替换末尾参数）。四端只联接 `bytedance-auth`、`bytedance-codebase`、`unity-bugfix-squad`、`unity-crash-squad`、`unity-engine-squad`、`unity-performance-squad`。其余技能由角色从仓库按需读取。升级时多余的同源联接会移至 `~/Unity-agent-links-<时间>/`。详见仓库 `.agents/skills/README.md` 的“四端安装与升级”。

**独立 ZIP 安装**　以下步骤适用于没有源码仓库的机器。ZIP 自带 Antigravity 所需的五个配套技能文件，避免在同一用户目录混用两种安装方式。

**一个压缩包、四个入口，共用七个角色的 Codex 和 Claude Code 配置、两个反重力 Agent 和一套调度脚本。** 将整个 ZIP 复制到目标机器并解压。不要只复制 SKILL.md，也不用复制开发机的用户目录。需要已安装的 Codex，以及可运行的 Python 3.9+。缺少官方 Antigravity CLI 时安装器会从 Google 下载，其命令名是 `agy`。默认网络模式适用于能连接公司内网代理的机器。

**Orca 部署。** 在 Unity-agent 仓库根目录使用 Python 3.11+ 执行 `python -B scripts/setup_orca.py plan --workspace "<已注册三仓目录>" --plan "<计划文件>"`。跨机时增加 `--target "<Bot 端>" --worker-host "<反向配对的执行端>"`。检查主机、成员、实际联接和缺失项后执行 `python -B scripts/setup_orca.py apply --plan "<计划文件>"` 和 `python -B scripts/setup_orca.py verify`。部署工具与角色源随仓库提供。仅有 Skill 包时需单独取得仓库并完成本机绑定。正式评审不回退到旧 ACP。

独立调研使用官方 [Antigravity ACP](https://antigravity.google/docs/cli/acp)。agy 需支持 ACP v1、session/load 和模型选择；本机验证的版本为 1.5.24。升级旧版小队时，在下述安装命令末尾加 `--replace`，安装器会备份有差异的文件。

## 1. 安装

在解压后能同时看到四个 `unity-*-squad` 目录的位置打开终端。保持四个入口和内部依赖 `unity-squad-core` 五个目录同级，安装器会校验整包。

**Windows PowerShell**
```powershell
py -3 .\unity-engine-squad\scripts\setup.py install
```
没有 Python Launcher 但有 Python 3 时，将 `py -3` 换成 `python`。

**macOS / Linux**
```bash
python3 ./unity-engine-squad/scripts/setup.py install
```

安装器复用已存在的 agy，缺失时通过 HTTPS 获取 [Google 官方安装器](https://antigravity.google/docs/cli-getting-started)。下载需要 curl；Windows 使用 PowerShell，macOS/Linux 使用 Bash。CLI 二进制和登录态均不在压缩包内。Windows 安装时通过绝对路径调用 agy，不需要修改 PATH。Unix 官方安装器可按其默认行为配置用户 shell 路径。

- 先预览安装位置：在上述命令末尾加 `--dry-run`，不会下载或写文件。
- 已另行部署 agy 或需离线布置配置：加 `--components-only`。调研仍需 agy，正式评审须部署 Orca CodeReview工程师 Bot。
- 首次部署就不用公司代理：加 `--proxy inherit`（继承环境）或 `--proxy direct`（子进程不使用代理环境变量）。也接受不含用户名密码的 HTTP(S) 代理 URL。
- 重复安装会跳过相同内容。已有同名但内容不同的文件会被列出并停止；仅在确认这些是要升级的小队文件后加 `--replace`。替换前备份，且不会通过目录联接覆盖外部来源。已有用户配置、其他 Agent、其他 Skill 不会被清空。

### 角色升级规则

发行包内的七份 TOML 和七份 Markdown 从 Unity-agent 仓库的 `.agents/agents` 自动生成。已有用户级角色由 `scripts/generate_agents.py --install-user` 管理时，即使指定 `--replace` 也会保留，并打印保留的路径。更新这些角色请在源码仓库运行该生成命令。发行版角色和本地手写冲突仍遵循原有的预览、备份和替换规则。

此保护从 v5 的安装器开始生效。升级请使用新版 ZIP 解压出的 setup.py。打包时用目标用户的 `~/.agents/skills` 作为共享技能目录。业务技能按需单独安装，目标项目指定的 QA 流程优先。四队调度和 Bot 评审仍由 Codex 主聊天协调，Claude Code 可直接选择同名专业角色。

## 2. 安装到哪里

`~` 指目标机器的当前用户目录。Windows 一般为 `%USERPROFILE%`，macOS/Linux 为 `$HOME`。`CODEX_HOME` 未设置时取 `~/.codex`。

| 内容 | 目标位置 |
|---|---|
| Feature 入口、共享流程、安装器、调度器和资源 | `~/.agents/skills/unity-engine-squad/` |
| 另外三个入口 | `~/.agents/skills/` 下的 `unity-bugfix-squad/`、`unity-crash-squad/`、`unity-performance-squad/` |
| Codex 开发与测试角色 | `$CODEX_HOME/agents/` 下的 `unity_architect.toml`、`unity_developer.toml`、`unity_tester.toml` |
| Codex 版本管理角色 | 同目录的 `unity_vcs_engineer.toml`，供四队共享或直接调用 |
| Codex 专项角色 | 同目录的 `unity_performance_engineer.toml`、`unity_crash_engineer.toml`、`unity_rendering_investigator.toml` |
| Claude Code 七个角色 | `$CLAUDE_CONFIG_DIR/agents/*.md`，默认 `~/.claude/agents/`，角色名与 Codex 一致 |
| 可选的 Sol / medium 调度配置 | `$CODEX_HOME/unity-squad.config.toml` |
| 反重力两个原生 Agent | `~/.gemini/config/agents/unity-plan-researcher.md`、`unity-reviewer.md` |
| 三个阶段 Skill | `~/.gemini/config/skills/` 下的 `unity-source-research`、`unity-plan-review`、`unity-code-review` |
| 两个原版辅助 Skill | 同一 skills 目录下的 `rdc-cli` 和 `codebase-design`，均为实体文件 |
| P4 审查原则、C#、Lua、Flowchart 清单 | `~/.gemini/config/skills/unity-code-review/references/p4-review/` |
| 来源对照资料 | 入口 Skill 的 `assets/components.zip` 内的 `source/`，不重复注册 |
| 官方 agy 默认位置 | Windows 为 `%LOCALAPPDATA%\agy\bin\agy.exe`；macOS/Linux 为 `~/.local/bin/agy`。也可复用 PATH 上已有的官方 CLI |
| 小队网络配置、逐任务审批记录、升级备份 | `$CODEX_HOME/unity-engine-squad/network.json`、同目录的 `runs/`、`backups/` |

安装不需要修改项目仓库、系统代理、Codex 全局模型或全局 AGENTS.md。Engine、Package 和 T3 仓库的实际路径由调度者按每次任务传入，可以是不同盘符或挂载目录。

版本管理使用目标机器的 Git、P4 和 bytedcli。Codebase 相关操作依赖 `~/.agents/skills/bytedance-auth/SKILL.md` 与 `~/.agents/skills/bytedance-codebase/SKILL.md`。安装包只携带角色定义，保留这两个技能的独立安装和更新方式，不复制凭据。运行 `roles` 时会提示缺少的技能。无需登录即可在小队根目录执行 `python scripts/squad.py vcs --task "检查工作区"` 查看派工信息，实际派工见[Orca 四队派工](../unity-squad-core/references/orca.md)。操作类型见 `python scripts/squad.py vcs --help`。

## 3. 登录、网络与验收

以下命令均可在**已安装的 unity-engine-squad 根目录**运行。Windows 先执行 `cd "$HOME\.agents\skills\unity-engine-squad"`；macOS/Linux 先执行 `cd ~/.agents/skills/unity-engine-squad`，并将下列 `python` 换成 `python3`（Windows 可用 `py -3`）。

```text
python scripts/setup.py agy
python scripts/setup.py roles
python scripts/setup.py doctor --network
python scripts/setup.py smoke
python scripts/setup.py smoke-memory
```

四个 Skill 使用本机 Orca Orchestration 派工；先确认 Orca CLI 可连接运行时、工作区已注册，并已登录选用的 Claude 或 Codex。安装后按[派工与恢复说明](../unity-squad-core/references/orca.md)做一次只读验证。下列原生角色检查仍可用于排查旧任务。

`roles` 核对两端的角色文件，并在本机运行官方 Codex 的 `debug prompt-input`，只检查 `spawn_agent.agent_type` 的七个角色，不启动模型回合或保存提示。环境中有同名 CLI 时使用 `python scripts/setup.py roles --codex "<官方 codex 可执行文件绝对路径>"`。若命令不可用，检查客户端版本和 CODEX_HOME。升级后新开聊天。当前聊天的工具清单可能仍是旧版。安装器不会改写全局 config.toml。

1. `agy` 入口会启动官方交互 CLI，在目标机器用自己的 Google 账号完成登录，再退出。也可用 `python scripts/setup.py agy -- --version` 只查版本。
2. `doctor --network` 检查包内校验值、已部署文件、CLI 版本、两个原生 Agent 是否可发现、Google HTTPS 连接和 YouTube 返回的出口地区。只查安装时省略 `--network`。出口可达不代表账号有模型额度。
3. `smoke` 在临时目录生成随机值，由真正的调研 Agent 使用 Carbon / high 读文件回传。此步骤会用目标账号的模型额度，不发送项目源码。若额度不足，会输出原始错误，不会误判通过，也不会派开发。

4. `smoke-memory` 是旧 ACP 诊断，不验证正式评审 Bot，使用两个真实的 Reviewer 调用。第一轮登记一个临时生成的问题编号，第二轮重启 CLI、恢复同一会话，对相同 diff 补充证据。只有 Reviewer 在新回复中给出原编号、负数检查问题和通过结论才算成功。测试不读业务仓库；输入、回复和会话 ID 保存在 `$CODEX_HOME/unity-engine-squad/acp-checks/`。诊断命令 `doctor` 本身不会发模型提示。

**公司网络。** 默认使用 `http://sys-proxy-rd-relay.byted.org:8118`，只给小队启动的 agy、官方安装器和连通性探测进程设置代理。保留 NO_PROXY 的原有条目并加入 localhost、127.0.0.1、::1。公司外先让机器能访问公司内网，或使用组织批准的其他网络设置。来源见[内部网络文档](https://bytedance.larkoffice.com/wiki/L6Z2w09HViUWYYkldJPcFy6Fn8s)。

```text
python scripts/setup.py network company
python scripts/setup.py network inherit
python scripts/setup.py network direct
```

三条是可选模式，选一条即可；变更只写入小队 network.json。直接在普通终端裸跑 agy 不会自动使用小队配置。400 地区错误先查网络与账号适用地区；额度错误检查该账号对应模型的额度。不要用“能列出模型”代替真实 smoke。

## 4. 使用与恢复

从旧版单入口升级时，在新版解压目录执行 `python unity-engine-squad/scripts/setup.py install --components-only --replace` 即可复用已装的 agy。重新打开 Codex 聊天加载角色。两端各七份角色配置随包部署，主聊天负责调度。Profiler、UPR、抓帧、调试、Slardar 和项目 QA 等专项工具按需使用目标机器已有的安装和权限，缺少工具时可先分析已有证据。

| 示例请求 | 调度 |
|---|---|
| 用 $unity-engine-squad 设计并接入新的渲染架构 | Feature 开发 |
| 用 $unity-performance-squad 对比两份 Profiler，找出新增长帧 | 性能分析工程师 |
| 用 $unity-crash-squad 排查 GPU Hang，并在方案通过后修复 | 崩溃修复工程师主责，按需请渲染调查工程师协查 |
| 用 $unity-bugfix-squad 找出开启并行录制后闪烁的第一处差异 | 渲染调查工程师 |

默认一个任务只创建一个小队。跨专业协查在原 run 使用 `assist --run <run> --role <角色> --question "<具体问题>"`。四队共用一份 `unity_tester.toml`，纯调查默认不派测试，正式验收由通过当前 diff 检查的测试工程师独立执行。升级前的任务可继续恢复。新建独立子任务时，旧命令的 `--parent-run` 需要同时提供 `--independent "<拆分理由>"`。

专项调查可单独交付。进入修复时沿用同一任务和报告，原崩溃主责可在方案获批后继续实现。旧任务仍可按原命令恢复。

新开 Codex 聊天，按上表选择入口。桌面主聊天推荐 Sol / medium；官方 CLI 也可使用 `codex --profile unity-squad`。审批流程仍然是：调研 → 拟定方案 → 方案评审 → 发起人明确批准当前版本 → 开发 → 实际 diff 评审 → 测试。

调度者把 Codex 架构师的发言转入持久方案会话。双方达成共识后须等你明确批准，才能派开发。开发者使用独立的 CodeReview Bot 聊天，同一 diff 可多轮解释或补证；改动字节变化时须提交新 SHA 重新评审。每一轮都保留作者和 Reviewer 的意见，只对通过的具体 diff 派测试。运行方式及参数见 [共用调度与评审流程](references/shared-workflow.md)。

如果只需要撤销一次升级，安装输出会列出备份目录。按原位置逐个恢复需要的文件，避免覆盖其他 Skill 或删除整个 Codex、Gemini 用户目录。`runs/` 可能含你的业务材料，不随包迁移。
