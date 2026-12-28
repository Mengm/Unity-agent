# Skill 分类索引

本检出共 **101 个 skill，11 类用途**。点击名称可打开对应的 `SKILL.md`。也可以按来源查看 [Matt Pocock 技能导航](#matt-pocock)。

未随本检出提供的 `ask-matt`、`report-shadercompile-errors`、`renderdoc-analyze` 按名查找，不计入统计。

本目录是 Codex、Claude Code、Gemini CLI 和 Antigravity 共用的技能源码目录。Windows 上独立使用四端客户端时，按[四端联接说明](#four-clients)配置角色和技能入口。JNPM 单 Bot 部署见[适配器说明](../../tools/jnpm-adapter/README.md)。显式调用示例为 Codex 的 `$rdc-cli` 和 Claude Code 的 `/rdc-cli`。

| 类型 | 数量 |
|---|---:|
| [Unity 源码与评审](#unity-research) | 3 |
| [需求规划与任务执行](#planning) | 16 |
| [架构设计与代码质量](#engineering) | 7 |
| [Unity 构建发布与包体操作](#build) | 11 |
| [性能采集与内存分析](#performance) | 5 |
| [图形渲染与资源检查](#graphics) | 9 |
| [调试、崩溃与设备排障](#debugging) | 14 |
| [飞书协作](#lark) | 11 |
| [字节内部平台](#bytedance) | 6 |
| [知识沉淀、学习与沟通](#knowledge) | 11 |
| [Skill 与 Agent 工具](#agent-tools) | 8 |

JNPM、Alfred 和 ADP 的 Token 分别明文保存在各自 Skill 目录的 `jnpm.credential.json`、`alfred.credential.json`、`adp.credential.json` 中，均已加入 `.gitignore`，不绑定本机用户。换机时复制这三个文件即可，配置与换机见 [凭据说明](jnpm-cli/references/credentials.md)。

## bytedcli 和 lark-cli 依赖

目录联接只共享 Skill 文件。按任务安装所需的 CLI，并在运行 Agent 的机器上配置身份。仅做本地开发或分析时，无需预先登录这两个平台。

| CLI | 哪些 Skill 会用到 | 何时需要 |
|---|---|---|
| `bytedcli` | [bytedance-auth](bytedance-auth/SKILL.md)、[bytedance-codebase](bytedance-codebase/SKILL.md)、[bytedance-insearch](bytedance-insearch/SKILL.md)、[bytedance-slardar](bytedance-slardar/SKILL.md) | 字节认证、Codebase 仓库和 MR 评审、内部搜索、Slardar 与 Perfsee 查询。 |
| `lark-cli` | [飞书协作](#lark)的全部 11 个 Skill，包括 `lark-shared`、`lark-base`、`lark-doc`、`lark-drive`、`lark-event`、`lark-group-notify`、`lark-im`、`lark-sheets`、`lark-skill-maker`、`lark-task`、`lark-wiki` | 调用飞书 API、检查身份和权限或验证命令。`lark-group-notify` 还需要 Python 和机器人权限。 |
| `lark-cli` | [gdc-session-to-lark-doc](gdc-session-to-lark-doc/SKILL.md) | 开始下载 GDC 资料前就要验证飞书用户登录态。 |
| `lark-cli` | [jnfs-package-inspect](jnfs-package-inspect/SKILL.md)、[shader-variant-analyzer](shader-variant-analyzer/SKILL.md)、`report-shadercompile-errors`、[video-to-feishu-learning-doc](video-to-feishu-learning-doc/SKILL.md) | 前两项默认将 Excel 报告导入飞书表格，明确要求“只本地”可跳过。后两项仅在要求发布云文档时需要。 |
| `lark-cli` | [windows-google-ai-proxy](windows-google-ai-proxy/SKILL.md)、[auto-reflection-and-evolution](auto-reflection-and-evolution/SKILL.md) | 前者可选用 CLI 读取需登录的飞书文档。后者经 `lark-base` 或 `lark-im` 写记录、发报告时需要，也可使用其他已授权的飞书工具。 |
| 两者 | [bytedance-insearch](bytedance-insearch/SKILL.md) | 搜索 `--source feishu.cn`、读取飞书文档或消息时还要有飞书用户会话。可用 `bytedcli --no-auto-upgrade lark login` 配置，用 `bytedcli --no-auto-upgrade insearch status` 检查。 |

查内部资料、Slardar 或 MR 时使用 `bytedcli`。获授权发布飞书报告或发送评审邀请时使用 `lark-cli`。只查 MR 无需飞书授权，只发已有链接无需查询 Codebase。

<a id="cli-setup"></a>

### 安装和检查（PowerShell）

Windows 用户优先在仓库根目录运行 `.\setup.bat` 预览，再运行 `.\setup.bat --apply` 和 `.\setup.bat --check`。预览只查看两个命令的路径。安装时优先复用已有 CLI 和登录，只在缺少命令时调用 npm。请先准备 Node.js、npm 和字节内网。仅需角色和双库入口时在安装、检查命令末尾加 `--skip-cli`。直接使用 `scripts/install_links.py` 或 `--check-bot` 不会触发 CLI 安装和登录。

安装时按终端提示确认 ByteCloud CN 登录、飞书应用配置和用户文档只读授权。飞书已有应用时跳过配置，已有有效用户权限时跳过登录。检查失败时依照提示处理后重跑 `--apply`。通过检查表示 CLI 身份和权限范围符合要求，具体 Slardar 应用与飞书文档的访问权限仍由相应平台控制。

手动排查时可分开执行以下命令。仅在工具缺失时安装，只有确认未登录或权限不足时才发起授权。

```powershell
# 字节内部平台
npm install -g @bytedance-dev/bytedcli --registry=https://bnpm.byted.org --ignore-scripts
bytedcli --no-auto-upgrade --version
bytedcli --no-auto-upgrade --site cn auth status
bytedcli --no-auto-upgrade --site cn auth login

# 飞书
npm install -g @larksuite/cli --registry=https://registry.npmjs.org
lark-cli --version
lark-cli auth status --json --verify
lark-cli config init --new --brand feishu  # 仅当没有应用配置时
lark-cli auth login --scope docx:document:readonly
```

命令找不到时，用 `Get-Command bytedcli,lark-cli` 核对路径，确认 `npm prefix -g` 输出目录已加入 PATH，再重开终端和 Orca。登录问题参见 [bytedance-auth](bytedance-auth/SKILL.md) 和 [lark-shared](lark-shared/SKILL.md)。凭据由各 CLI 在本机管理。安装脚本不申请文档写入或消息发送权限，也不撤销之前授予的权限。

**维护目录联接**

`bytedcli` 升级可能同步它登记的 Skill，替换同名联接。使用仓库版本时，调用命令加 `--no-auto-upgrade`，或在当前 PowerShell 会话设置 `$env:BYTEDCLI_NO_AUTO_UPGRADE = '1'`。避免对这些联接执行 `bytedcli self skill` 的安装、更新或移除操作。升级后复核联接目标，具体参数以本机子命令的 `--help` 为准。

<a id="four-clients"></a>

## 四端安装与升级

**Claude Code 和 Orca** 在 Windows 仓库根目录先运行 `.\setup.bat` 预览，确认后执行 `.\setup.bat --apply` 和 `.\setup.bat --check`。`setup.bat` 统一安装四端：角色目录、个人指令文件（`~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md`、`~/.gemini/config/GEMINI.md`）和 `USER_SKILLS` 用户级技能，并为已配置的本机 Claude Bot 生成 [find-local-skill 双库入口](../../tools/orca/templates/claudecode/skills/find-local-skill/SETUP.md)，单独计数。用 `.\setup.bat --check-bot` 核对在线 Bot 和检索结果。存在冲突时先预览核对，再用 `setup.bat --apply --adopt` 备份切换。仅安装 Claude 专用及共享角色时使用 `scripts/install_links.py --claude-agents` 配合 `--dry-run`、`--install` 和 `--check`。详见[安装入口](../../README.md)。

四端向三个用户级技能目录联接 `bytedance-auth`、`bytedance-codebase`、[find-local-skill](find-local-skill/SKILL.md) 和 [goal-setter](goal-setter/SKILL.md)。Codex 和 Gemini CLI 共用一处，Claude Code 和 Antigravity 各一处。查找入口从仓库按问题定位专业技能，跨项目使用无需安装全部技能。Orca 的同名专用入口另支持 T3 项目库。

Codex 另在 `~/.codex/skills` 下为 auto-goal、jnpm-close-fix、t3-batch-audit、t3-proof-replay、tai-camera-validate、tai-validate 和 verification-harness 创建目录符号链接。已有同名实体目录时先比对内容，再备份切换。

完整技能库位于 `.agents/skills`，仓库内部的 `.claude/skills` 仍指向这里。升级时识别本检出的旧小队联接，即使源目录已移除也能归档。仅在用户级和原 Bot 的预览结果与预期一致时执行安装。

在 Windows 的 Unity-agent 仓库根目录使用 Python 3.11+ 和 PyYAML。下面的命令生成配置、预览差异、建立联接并检查结果。

```powershell
python -B -X utf8 scripts/generate_agents.py
python -B -X utf8 scripts/install_links.py --dry-run
python -B -X utf8 scripts/install_links.py --install
python -B -X utf8 scripts/install_links.py --check
python -B -X utf8 scripts/generate_agents.py --check
```

从全量安装升级时，先检查 `--dry-run` 列出的 `Archive`。执行 `--install` 或 `--repair` 会补齐缺失项，并把指向当前仓库同名技能的多余联接（含旧 Codex 别名）移到 `~/Unity-agent-links-<时间>/`，保留原目录结构。实体技能、系统文件和其他来源的无关入口保持原样。需要撤回时，先确认原位空闲，再将备份联接移回对应目录。不要递归删除联接。

遇到 `Conflict` 时先核对同名项，合并要保留的差异后使用 `--repair --adopt` 备份并切换。用户角色目录存在其他角色时脚本会停止。验收时 `--check` 应报告 28 个链接（12 个共享用户技能、7 个 Codex 技能、4 个角色目录、4 个个人指令文件、1 个仓库内部链接），待修改、冲突和待归档均为 0。新开会话刷新技能列表。只有 `USER_SKILLS` 和 `CODEX_SKILLS` 中列出的技能才会联接到用户目录。

| 客户端 | 用户级角色目录 | 用户级 Skill 入口 |
|---|---|---|
| Codex | `~/.codex/agents` | `~/.agents/skills`，无需在 `~/.codex/skills` 重复联接 |
| Claude Code | `~/.claude/agents` | `~/.claude/skills` |
| Gemini CLI | `~/.gemini/agents` | `~/.agents/skills` |
| Antigravity | `~/.gemini/config/agents` | `~/.gemini/config/skills` |

四端从 [7 个通用角色](../agents/) 生成各自配置。Gemini CLI 和 Antigravity 默认继承会话模型。Antigravity 另外保留 [2 个只读专项角色](../agents/antigravity/)，独立调研和评审仍使用原角色名。避免让 CC Switch 或其他安装器向相同入口同步副本。联接不会安装客户端、授予工具权限或配置登录态。

已有 Bot 的双库检索入口单独安装和备份。安装器不创建 Bot 或改写 Bot 身份。

<a id="unity-research"></a>

## Unity 源码与评审

| Skill | 用途 |
|---|---|
| [unity-source-research](unity-source-research/SKILL.md) | 定位源码入口、接口版本、状态写入与调用约束。 |
| [unity-plan-review](unity-plan-review/SKILL.md) | 独立核对因果依据、方案风险和验收条件。 |
| [unity-code-review](unity-code-review/SKILL.md) | 对照原始授权、验收条件及适用方案审查 Git 或 P4 改动。 |

<a id="planning"></a>

## 需求规划与任务执行

| Skill | 用途 |
|---|---|
| `ask-matt` | 根据当前问题选择合适的 skill 和工作流。 |
| [auto-goal](auto-goal/SKILL.md) | 在 Codex 中按明确指派启动、恢复和跟踪 Goal。 |
| [verification-harness](verification-harness/SKILL.md) | 根据 T3 改动选测、查功能地图、执行回归、复核证据并自动积累验证经验。 |
| [t3-proof-replay](t3-proof-replay/SKILL.md) | 核查原生测试、Unity 测试及历史回放证据。 |
| [t3-batch-audit](t3-batch-audit/SKILL.md) | 对照工单清单，检查 Codex 任务、跨仓 MR 和回填遗漏。 |
| [goal-setter](goal-setter/SKILL.md) | 从讨论或任务材料拟定目标、逐项验收依据及停止条件，可输出 `/goal` 草案，不启动执行。 |
| [grill-me](grill-me/SKILL.md) | 通过连续访谈澄清计划与设计。 |
| [grill-with-docs](grill-with-docs/SKILL.md) | 访谈澄清设计，并同步沉淀 ADR 和术语。 |
| [grilling](grilling/SKILL.md) | 深入追问并检验计划、决策或想法。 |
| [handoff](handoff/SKILL.md) | 把当前工作整理为其他智能体可接手的交接文档。 |
| [implement](implement/SKILL.md) | 按规格说明或任务票实施开发。 |
| [ticket-orchestrator](ticket-orchestrator/SKILL.md) | 由当前会话或 CLI 调度器按依赖顺序串行执行外部任务票，支持恢复。 |
| [to-questionnaire](to-questionnaire/SKILL.md) | 把尚未明确的决策转为可填写的问卷。 |
| [to-spec](to-spec/SKILL.md) | 把已讨论的需求整理为项目规格。 |
| [to-tickets](to-tickets/SKILL.md) | 把计划或规格拆为带依赖关系的任务票。 |
| [triage](triage/SKILL.md) | 对问题与外部 PR 分类、验证并形成可执行简报。 |
| [wayfinder](wayfinder/SKILL.md) | 规划跨会话的大型工作，并维护决策与任务地图。 |

<a id="engineering"></a>

## 架构设计与代码质量

| Skill | 用途 |
|---|---|
| [code-review](code-review/SKILL.md) | 并行检查代码规范与需求符合性。 |
| [codebase-design](codebase-design/SKILL.md) | 设计模块接口、模块边界和可测试性。 |
| [domain-modeling](domain-modeling/SKILL.md) | 维护领域术语、CONTEXT.md 和 ADR。 |
| [improve-codebase-architecture](improve-codebase-architecture/SKILL.md) | 扫描模块改进机会并生成架构分析报告。 |
| [prototype](prototype/SKILL.md) | 制作原型以验证界面、状态模型或逻辑设计。 |
| [resolving-merge-conflicts](resolving-merge-conflicts/SKILL.md) | 处理进行中的 Git merge / rebase 冲突。 |
| [tdd](tdd/SKILL.md) | 通过红绿重构实施测试驱动开发。 |

<a id="build"></a>

## Unity 构建发布与包体操作

| Skill | 用途 |
|---|---|
| [adp-issue-analysis](adp-issue-analysis/SKILL.md) | 检索 ADP 历史包体，核对文件元数据，按授权单独下载日志和资源清单，追溯平台引擎 Git Revision 和 Alfred 构建。 |
| [download-install-apk](download-install-apk/SKILL.md) | 下载 Android APK，并按需通过 adb 安装到设备。 |
| [download-run-pc-zip](download-run-pc-zip/SKILL.md) | 通过 ADP Token 下载 PC ZIP，支持解压与按需启动。 |
| [il2cpp-gameassembly-hotfix](il2cpp-gameassembly-hotfix/SKILL.md) | 修补已有 IL2CPP 生成代码并重建 GameAssembly.dll。 |
| [alfred-issue-analysis](alfred-issue-analysis/SKILL.md) | 通过 Alfred OpenAPI 查询构建状态、下载日志与产物并定位失败原因。 |
| [push-android](push-android/SKILL.md) | 将本机构建的 Android libunity.so 部署到指定设备。 |
| `report-shadercompile-errors` | 收集并定位 Shader 编译失败、平台与关键字变体。 |
| [unity-builtin-resource-update](unity-builtin-resource-update/SKILL.md) | 重建、部署并验证 Unity 引擎内置资源。 |
| [unity-build-packaging](unity-build-packaging/SKILL.md) | 用 Alfred Token 查询打包状态和日志，按授权操作构建。 |
| [unity-engine-build](unity-engine-build/SKILL.md) | 用 Alfred Token 查询引擎构建状态并分析编译日志。 |
| [unity-engine-test](unity-engine-test/SKILL.md) | Unity C++ 引擎自测与独立回归，核实候选、隔离运行 NativeTests、解析结果并检查必测覆盖。 |
| [verify](verify/SKILL.md) | 统一验证 CLI：冻结跨 Git/Perforce 候选，跑测试与构建，日志断言、进程/锁检查、门禁与报告。 |

<a id="performance"></a>

## 性能采集与内存分析

| Skill | 用途 |
|---|---|
| [analysis-profiler-data](analysis-profiler-data/SKILL.md) | 解析 Unity Profiler .data，分析卡顿与性能瓶颈。 |
| [diagnose-upr-performance](diagnose-upr-performance/SKILL.md) | 下载并分析 UPR 报告，追查跨线程等待与帧时间波动。 |
| [unity-memory-profiler](unity-memory-profiler/SKILL.md) | 离线分析 Memory Profiler .snap、内存占用与泄漏。 |
| [unity-parallel-submit-pass](unity-parallel-submit-pass/SKILL.md) | 分析并改造阻碍并行提交的渲染 Pass。 |
| [unity-player-profiler-capture](unity-player-profiler-capture/SKILL.md) | 从运行中的 Windows Player 采集原生 Profiler .data。 |

<a id="graphics"></a>

## 图形渲染与资源检查

| Skill | 用途 |
|---|---|
| [dxgi-flicker-capture](dxgi-flicker-capture/SKILL.md) | 录制 Windows 游戏画面，并逐帧筛查闪烁。 |
| [jnfs-package-inspect](jnfs-package-inspect/SKILL.md) | 核对 JNFS 资源入包与虚拟纹理引用，分析 SVT / Streaming 占用。 |
| [jnfs-unpack](jnfs-unpack/SKILL.md) | 提取 JNFS 包体并核查材质、Shader 及 SVT 引用。 |
| [rdc-cli](rdc-cli/SKILL.md) | 通过命令行分析 RenderDoc .rdc、Draw Call 与 Shader。 |
| `renderdoc-analyze` | 通过 RenderDoc MCP 定位画面异常与渲染问题。 |
| [shader-variant-analyzer](shader-variant-analyzer/SKILL.md) | 分析包体 Shader 变体和材质 Keyword 使用情况。 |
| [silk-streaming-inspect](silk-streaming-inspect/SKILL.md) | 解析 Silk Streaming 场景与动态图层资源。 |
| [tai-validate](tai-validate/SKILL.md) | 通过 Unity MCP 的 TAI 工具验证普通和复合关卡，检查编译、加载、日志与截图。默认关闭当前关卡且不保存。 |
| [tai-camera-validate](tai-camera-validate/SKILL.md) | 配合 tai-validate，通过 Unity MCP 按 SceneViewCameraInfo 书签移动场景视图，核对相机到位、预热和截图。 |
| [unity-artifact-inspect](unity-artifact-inspect/SKILL.md) | 查询资产引用、Library Artifact 及序列化内容。 |

<a id="debugging"></a>

## 调试、崩溃与设备排障

| Skill | 用途 |
|---|---|
| [debug-live](debug-live/SKILL.md) | 通过 VS Code / DebugMCP 断点、单步与检查运行时状态。 |
| [diagnosing-bugs](diagnosing-bugs/SKILL.md) | 系统定位复杂缺陷、异常与性能回退。 |
| [fix-mouse-without-borders](fix-mouse-without-borders/SKILL.md) | 诊断和修复 PowerToys 无界鼠标连接及锁屏控制问题。 |
| [gpm-crash-analysis](gpm-crash-analysis/SKILL.md) | 获取并分析 GPM 崩溃、符号与原始日志。 |
| [local-crash-analysis](local-crash-analysis/SKILL.md) | 离线分析 Unity dump、PDB、Player.log 和崩溃堆栈。 |
| [reverse-engineer-anything](reverse-engineer-anything/SKILL.md) | 通过 REA 辅助分析发布产物、原生程序与 Web 应用。 |
| [t3-player-full-dump](t3-player-full-dump/SKILL.md) | 用 ProcDump 采集 Windows T3 Player 未处理异常的完整转储。 |
| [unity-csharp-debug](unity-csharp-debug/SKILL.md) | 通过 VS Code Unity 调试器交互调试 C#。 |
| [unity-csharp-debugmcp-setup](unity-csharp-debugmcp-setup/SKILL.md) | 安装、配置并验证 Unity C# 与 DebugMCP 调试环境。 |
| [unity-gpu-hang-diagnosis](unity-gpu-hang-diagnosis/SKILL.md) | 排查 Unity D3D12 GPU 挂起、设备丢失与 DXR 驻留问题。 |
| [unity-hang-analysis](unity-hang-analysis/SKILL.md) | 诊断 Unity Editor 无响应、挂起与低 CPU 卡死。 |
| [unity-runtime-memory-edit](unity-runtime-memory-edit/SKILL.md) | 按授权检查或修改正在运行的 Windows Unity 进程状态。 |
| [watch-android-logs](watch-android-logs/SKILL.md) | 启动 Android 应用并采集其进程的实时 Logcat。 |
| [windows-google-ai-proxy](windows-google-ai-proxy/SKILL.md) | 在 Windows 上配置并验证 Gemini 与 Antigravity 的代理分流。 |

<a id="lark"></a>

## 飞书协作

| Skill | 用途 |
|---|---|
| [lark-base](lark-base/SKILL.md) | 操作多维表格的表、字段、记录、视图与自动化。 |
| [lark-doc](lark-doc/SKILL.md) | 读取、创建和编辑云文档、文档图片与附件。 |
| [lark-drive](lark-drive/SKILL.md) | 搜索、导入和管理云空间文件、权限与版本。 |
| [lark-event](lark-event/SKILL.md) | 订阅和消费消息、审批、任务等实时事件。 |
| [lark-group-notify](lark-group-notify/SKILL.md) | 建群通知、分享 MR 到已有群并核验评审人 @。 |
| [lark-im](lark-im/SKILL.md) | 管理即时通讯、聊天记录、群聊和消息附件。 |
| [lark-shared](lark-shared/SKILL.md) | 配置 lark-cli 认证、身份、权限范围与授权。 |
| [lark-sheets](lark-sheets/SKILL.md) | 操作电子表格、公式、图表及数据可视化。 |
| [lark-skill-maker](lark-skill-maker/SKILL.md) | 把飞书 API 操作封装为可复用 skill。 |
| [lark-task](lark-task/SKILL.md) | 管理飞书任务、清单、协作成员与任务智能体。 |
| [lark-wiki](lark-wiki/SKILL.md) | 管理知识空间、成员和文档节点层级。 |

<a id="bytedance"></a>

## 字节内部平台

| Skill | 用途 |
|---|---|
| [jnpm-close-fix](jnpm-close-fix/SKILL.md) | 整理修复和验证信息，按授权回填并复核 JNPM 工单。 |
| [jnpm-cli](jnpm-cli/SKILL.md) | 查询 JNPM 任务和 QA 报告，预演并验证授权写入。 |
| [bytedance-auth](bytedance-auth/SKILL.md) | 管理 bytedcli 的 ByteCloud、SSO、ZTI 和 Titan 认证。 |
| [bytedance-codebase](bytedance-codebase/SKILL.md) | 操作仓库、分支、MR 和 CI，跟踪评审评论、修复与 Resolve。 |
| [bytedance-insearch](bytedance-insearch/SKILL.md) | 搜索内部知识、文档、平台及需认证的内部 URL。 |
| [bytedance-slardar](bytedance-slardar/SKILL.md) | 使用 Slardar / Perfsee 分析告警、崩溃、日志与性能。 |

<a id="knowledge"></a>

## 知识沉淀、学习与沟通

| Skill | 用途 |
|---|---|
| [auto-reflection-and-evolution](auto-reflection-and-evolution/SKILL.md) | 复盘近期会话，沉淀知识纠偏与可复用工作流。 |
| [ce-compound](ce-compound/SKILL.md) | 把刚解决的问题记录为团队可复用知识。 |
| [eat](eat/SKILL.md) | 吸收文章、代码或已有 skill，并整合为可复用知识。 |
| [externalize-feature-learning](externalize-feature-learning/SKILL.md) | 记录功能设计、集成和实现中的可复用知识。 |
| [externalize-learning](externalize-learning/SKILL.md) | 记录读码、调试和调查结论。 |
| [gdc-session-to-lark-doc](gdc-session-to-lark-doc/SKILL.md) | 按明确请求将 GDC 演讲与双语资料整理到飞书文档。 |
| [llm-wiki-capture](llm-wiki-capture/SKILL.md) | 把资料采集、整合到 LLM Wiki。 |
| [research](research/SKILL.md) | 基于可信一手来源研究问题并记录结果。 |
| [teach](teach/SKILL.md) | 在工作区中讲解新概念与技能。 |
| [video-to-feishu-learning-doc](video-to-feishu-learning-doc/SKILL.md) | 将教学视频整理为高保真学习文档，并按需发布到飞书。 |
| [wait-what](wait-what/SKILL.md) | 重新组织并解释未被理解的上一条说明。 |

<a id="agent-tools"></a>

## Skill 与 Agent 工具

| Skill | 用途 |
|---|---|
| [find-local-skill](find-local-skill/SKILL.md) | 在本机通用技能库中按名称或关键词查找可复用流程。 |
| [find-skills](find-skills/SKILL.md) | 发现内部或开源注册表中的可安装 skill。 |
| [setup-matt-pocock-skills](setup-matt-pocock-skills/SKILL.md) | 配置工程 skill 所需的项目注册、任务与文档存储。 |
| [skill-creator](skill-creator/SKILL.md) | 创建、修改、评估并改进 skill。 |
| [skill-evo](skill-evo/SKILL.md) | 对 SKILL.md / AGENTS.md 执行提示词评测。 |
| [skill-evolution](skill-evolution/SKILL.md) | 复盘一次 skill 执行，并改进工作流指引。 |
| [wizard](wizard/SKILL.md) | 生成向导，带用户完成必须由人操作的配置步骤。 |
| [writing-for-agents](writing-for-agents/SKILL.md) | 编写供智能体使用的 skill、AGENTS.md 与指引文档。 |

<a id="matt-pocock"></a>

## Matt Pocock 技能导航

按官方目录对照，当前仓库有 24 个同名技能，其中工程类 17 个、效率类 7 个。下表链接指向本地技能目录。部分技能已适配本地项目规则，更新时请核对 [项目归档协议](PROJECT-ARTIFACTS.md) 和调用策略。上游目录见 [Engineering](https://github.com/mattpocock/skills/tree/main/skills/engineering) 和 [Productivity](https://github.com/mattpocock/skills/tree/main/skills/productivity)。

| 分组 | 本地目录 |
|---|---|
| 工程 · 规划与拆解 | `ask-matt` · [grill-with-docs](grill-with-docs/) · [to-spec](to-spec/) · [to-tickets](to-tickets/) · [triage](triage/) · [wayfinder](wayfinder/) |
| 工程 · 设计与实现 | [codebase-design](codebase-design/) · [domain-modeling](domain-modeling/) · [improve-codebase-architecture](improve-codebase-architecture/) · [implement](implement/) · [prototype](prototype/) · [tdd](tdd/) |
| 工程 · 调查、评审与配置 | [code-review](code-review/) · [diagnosing-bugs](diagnosing-bugs/) · [research](research/) · [resolving-merge-conflicts](resolving-merge-conflicts/) · [setup-matt-pocock-skills](setup-matt-pocock-skills/) · [wizard](wizard/) |
| 效率与协作 | [grill-me](grill-me/) · [grilling](grilling/) · [handoff](handoff/) · [teach](teach/) · [to-questionnaire](to-questionnaire/) · [wait-what](wait-what/) · [writing-for-agents](writing-for-agents/) |

## 同步说明

2026-10-17：从用户级 Codex、Agents、Claude 和 CC Switch 目录补入 47 个 skill，补齐 4 个缺失入口的目录。同步的 380 个文件已核对 SHA-256，目标原有文件均保留。

`ticket-orchestrator` 有两份不同来源，本次采用当前 Codex 使用的版本。UPR Cookie 位于独立本机凭据文件，由 `diagnose-upr-performance` 的认证参考指向。

部分 skill 保留 Claude 的调用选项或额外元数据；Codex 简版 `quick_validate.py` 会把其中一些字段报告为不支持。项目注册、个人配置、CLI、MCP 和登录态等外部依赖仍按各 skill 的说明准备。

工程流程共享的 [External Project Artifacts](PROJECT-ARTIFACTS.md) 协议和 `scripts/resolve-project-artifacts.ps1` 已一并补齐。
