---
name: unity-bugfix-squad
description: 调查与修复 Unity 现有功能错误、逻辑回归、资源加载异常、编译或打包错误、渲染闪烁花屏和 JNPM Bug。以复现、根因验证、最小修复和原场景回归为主。
---

# Unity Bugfix 小队

一个任务默认只开本队，已有任务沿用原 `run`。需要其他专业时在同一任务用 `assist`，只派解决当前问题所需的共享角色。Git 同步、分支管理、Codebase MR 和 P4 操作按需用 `vcs --run $run` 派 `unity_vcs_engineer`，仍沿用本任务。纯调查默认不派测试。用 `assist --assign` 绑定协查版本。`unity_tester` 可只读设计用例，获授权的环境准备和修复前复现用 `prepare-test`。正式验证须通过 `test` 的评审与候选核验。按派工编号登记 `test-result`，主调度独立 `accept` 后 `finish`。具体参数见共用流程。

先读[共用调度与评审流程](../unity-engine-squad/references/shared-workflow.md)。新任务执行 `python $sq new --team bugfix --task "<简短目标或症状>"`。以现有行为契约和失败样本为基准。独立新请求中，异常退出、GPU Hang 或死锁走[崩溃小队](../unity-crash-squad/SKILL.md)，单纯耗时和内存趋势走[性能小队](../unity-performance-squad/SKILL.md)。

1. 固定期望行为、实际行为、版本、平台、开关、最短复现步骤和一个正常对照。复用已有 Play Mode、问题单附件和现场，按授权使用项目 QA 入口。只要求构造现场时，达到目标即交付。
2. 一般逻辑、资源、编译或集成问题由 `unity_architect` 做只读调查，追到首个违反契约的调用点或构建步骤。按需要补充 Git/P4 版本差异、调用方和失败重试路径。通过最小对照验证根因。
3. 画面异常由 `unity_rendering_investigator` 主责。录屏先区分异常采样、连续事件和遮挡，保留源时间戳、正常帧和恢复帧。截帧按目标像素回溯首个差异 Pass、资源绑定、管线参数和引擎提交。注明原生与回放差异。涉及时序时可请性能或崩溃工程师独立查证。
4. 用实际主责和报告执行 `investigate`。证据不足时给出区分候选的最小实验。需要改代码时由架构师明确最小修复、原失败用例和相邻正常路径，按共用流程由 `unity_developer` 实施、`unity_tester` 独立回归。分别报告复现结果、归因、修复效果和未覆盖条件。

将具体画面症状传入 `--task`，如“SVT 首绘全黑”。按 `dispatch.agent_type` 派工，普通编译或逻辑错误保留架构师。误判时用 `--lead` 明确选择。交回摘要写首个差异、对照及仍未排除的候选。需要复查评审失败时，从 `status` 的 `acp_attempts` 查看历次结果。
