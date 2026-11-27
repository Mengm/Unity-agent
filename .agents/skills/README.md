# Skill 分类索引

共 **83 个 skill，10 类用途**。点击名称可打开对应的 `SKILL.md`。

每个 skill 保持在 `skills/<skill-name>/SKILL.md`，分类通过本索引导航。

| 类型 | 数量 |
|---|---:|
| [需求规划与任务执行](#planning) | 12 |
| [架构设计与代码质量](#engineering) | 8 |
| [Unity 构建发布与包体操作](#build) | 8 |
| [性能采集与内存分析](#performance) | 5 |
| [图形渲染与资源检查](#graphics) | 7 |
| [调试、崩溃与设备排障](#debugging) | 11 |
| [飞书协作](#lark) | 12 |
| [字节内部平台](#bytedance) | 4 |
| [知识沉淀、学习与沟通](#knowledge) | 8 |
| [Skill 与 Agent 工具](#agent-tools) | 8 |

<a id="planning"></a>

## 需求规划与任务执行

| Skill | 用途 |
|---|---|
| [ask-matt](ask-matt/SKILL.md) | 根据当前问题选择合适的 skill 和工作流。 |
| [grill-me](grill-me/SKILL.md) | 通过连续访谈澄清计划与设计。 |
| [grill-with-docs](grill-with-docs/SKILL.md) | 访谈澄清设计，并同步沉淀 ADR 和术语。 |
| [grilling](grilling/SKILL.md) | 深入追问并检验计划、决策或想法。 |
| [handoff](handoff/SKILL.md) | 把当前工作整理为其他智能体可接手的交接文档。 |
| [implement](implement/SKILL.md) | 按规格说明或任务票实施开发。 |
| [ticket-orchestrator](ticket-orchestrator/SKILL.md) | 按依赖顺序串行执行可恢复的外部任务票。 |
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
| [codebase-mr-review-comments](codebase-mr-review-comments/SKILL.md) | 读取、处理并闭环 Codebase MR 评审评论。 |
| [domain-modeling](domain-modeling/SKILL.md) | 维护领域术语、CONTEXT.md 和 ADR。 |
| [improve-codebase-architecture](improve-codebase-architecture/SKILL.md) | 扫描模块改进机会并生成架构分析报告。 |
| [prototype](prototype/SKILL.md) | 制作原型以验证界面、状态模型或逻辑设计。 |
| [resolving-merge-conflicts](resolving-merge-conflicts/SKILL.md) | 处理进行中的 Git merge / rebase 冲突。 |
| [tdd](tdd/SKILL.md) | 通过红绿重构实施测试驱动开发。 |

<a id="build"></a>

## Unity 构建发布与包体操作

| Skill | 用途 |
|---|---|
| [download-install-apk](download-install-apk/SKILL.md) | 下载 Android APK，并按需通过 adb 安装到设备。 |
| [download-run-pc-zip](download-run-pc-zip/SKILL.md) | 下载 PC 包、解压并启动包内程序。 |
| [il2cpp-gameassembly-hotfix](il2cpp-gameassembly-hotfix/SKILL.md) | 修补已有 IL2CPP 生成代码并重建 GameAssembly.dll。 |
| [alfred-issue-analysis](alfred-issue-analysis/SKILL.md) | 通过 Alfred OpenAPI 查询构建状态、下载日志与产物并定位失败原因。 |
| [report-shadercompile-errors](report-shadercompile-errors/SKILL.md) | 收集并定位 Shader 编译失败、平台与关键字变体。 |
| [unity-builtin-resource-update](unity-builtin-resource-update/SKILL.md) | 重建、部署并验证 Unity 引擎内置资源。 |
| [unity-build-packaging](unity-build-packaging/SKILL.md) | 操作 Unity / JN Workflow 的打包与升级验证流程。 |
| [unity-engine-build](unity-engine-build/SKILL.md) | 查询引擎构建状态并分析编译日志。 |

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
| [jnfs-package-inspect](jnfs-package-inspect/SKILL.md) | 分析 JNFS 包体资源占用及 SVT / Streaming 分布。 |
| [rdc-cli](rdc-cli/SKILL.md) | 通过命令行分析 RenderDoc .rdc、Draw Call 与 Shader。 |
| [renderdoc-analyze](renderdoc-analyze/SKILL.md) | 通过 RenderDoc MCP 定位画面异常与渲染问题。 |
| [shader-variant-analyzer](shader-variant-analyzer/SKILL.md) | 分析包体 Shader 变体和材质 Keyword 使用情况。 |
| [silk-streaming-inspect](silk-streaming-inspect/SKILL.md) | 解析 Silk Streaming 场景与动态图层资源。 |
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
| [unity-csharp-debug](unity-csharp-debug/SKILL.md) | 通过 VS Code Unity 调试器交互调试 C#。 |
| [unity-csharp-debugmcp-setup](unity-csharp-debugmcp-setup/SKILL.md) | 安装、配置并验证 Unity C# 与 DebugMCP 调试环境。 |
| [unity-gpu-hang-diagnosis](unity-gpu-hang-diagnosis/SKILL.md) | 排查 Unity D3D12 GPU 挂起、设备丢失与 DXR 驻留问题。 |
| [unity-hang-analysis](unity-hang-analysis/SKILL.md) | 诊断 Unity Editor 无响应、挂起与低 CPU 卡死。 |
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
| [lark-group-notify](lark-group-notify/SKILL.md) | 创建或复用群聊，并以原生 @ 提醒指定成员。 |
| [lark-im](lark-im/SKILL.md) | 管理即时通讯、聊天记录、群聊和消息附件。 |
| [lark-shared](lark-shared/SKILL.md) | 配置 lark-cli 认证、身份、权限范围与授权。 |
| [lark-sheets](lark-sheets/SKILL.md) | 操作电子表格、公式、图表及数据可视化。 |
| [lark-skill-maker](lark-skill-maker/SKILL.md) | 把飞书 API 操作封装为可复用 skill。 |
| [lark-task](lark-task/SKILL.md) | 管理飞书任务、清单、协作成员与任务智能体。 |
| [lark-wiki](lark-wiki/SKILL.md) | 管理知识空间、成员和文档节点层级。 |
| [share-mr-review](share-mr-review/SKILL.md) | 把 Codebase / GitLab MR 分享到飞书群并 @ 评审人。 |

<a id="bytedance"></a>

## 字节内部平台

| Skill | 用途 |
|---|---|
| [bytedance-auth](bytedance-auth/SKILL.md) | 管理 bytedcli 的 ByteCloud / SSO / ZTI 认证。 |
| [bytedance-codebase](bytedance-codebase/SKILL.md) | 操作 Codebase 仓库、分支、MR、评审与 CI。 |
| [bytedance-insearch](bytedance-insearch/SKILL.md) | 搜索内部知识、文档、平台及需认证的内部 URL。 |
| [bytedance-slardar](bytedance-slardar/SKILL.md) | 使用 Slardar / Perfsee 分析告警、崩溃、日志与性能。 |

<a id="knowledge"></a>

## 知识沉淀、学习与沟通

| Skill | 用途 |
|---|---|
| [auto-reflection-and-evolution](auto-reflection-and-evolution/SKILL.md) | 复盘近期会话，沉淀知识纠偏与可复用工作流。 |
| [ce-compound](ce-compound/SKILL.md) | 把刚解决的问题记录为团队可复用知识。 |
| [eat](eat/SKILL.md) | 吸收文章、代码或已有 skill，并整合为可复用知识。 |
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

## 同步说明

2026-10-17：从用户级 Codex、Agents、Claude 和 CC Switch 目录补入 47 个 skill，补齐 4 个缺失入口的目录。同步的 380 个文件已核对 SHA-256，目标原有文件均保留。

`ticket-orchestrator` 有两份不同来源，本次采用当前 Codex 使用的版本。UPR Cookie 位于独立本机凭据文件，由 `diagnose-upr-performance` 的认证参考指向。

部分 skill 保留 Claude 的调用选项或额外元数据；Codex 简版 `quick_validate.py` 会把其中一些字段报告为不支持。项目注册、个人配置、CLI、MCP 和登录态等外部依赖仍按各 skill 的说明准备。

工程流程共享的 [External Project Artifacts](PROJECT-ARTIFACTS.md) 协议和 `scripts/resolve-project-artifacts.ps1` 已一并补齐。
