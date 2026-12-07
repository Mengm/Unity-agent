---
name: unity-engine-squad
description: 负责 Unity 引擎、Packages、T3 的新功能、架构演进、接口改造和跨仓集成。用于需求设计、Feature 实施与功能验收，以及安装或升级四个 Unity 小队。
---

# Unity Feature 开发小队

一个任务默认只开本队，已有任务沿用原 `run`。需要其他专业时在同一任务用 `assist`，只派解决当前问题所需的共享角色。Git 同步、分支管理、Codebase MR 和 P4 操作按需用 `vcs --run $run` 派 `unity_vcs_engineer`，仍沿用本任务。纯调查默认不派测试。用 `assist --assign` 绑定协查版本。`unity_tester` 可只读设计用例，获授权的环境准备和修复前复现用 `prepare-test`。正式验证须通过 `test` 的评审与候选核验。按派工编号登记 `test-result`，主调度独立 `accept` 后 `finish`。具体参数见共用流程。

以用户目标和验收条件组织工作。先读[共用调度与评审流程](references/shared-workflow.md)，安装、升级和迁移见[安装说明](INSTALL.md)。

1. 新任务执行 `python $sq new --team engine --task "<简短目标或症状>"`。确认目标仓库、版本、接口兼容、线程与资源所有权、功能开关、回退方式和验收场景。已有工单按依赖和用户要求推进，记录当前候选及已通过的验收。
2. 派 `unity_architect` 结合源码调研设计方案。新增能力的性能预算、画面基线、生命周期风险可分别请性能、渲染、崩溃工程师协查。按共用流程完成方案评审、人工批准、开发、实际 diff 评审和独立测试。
3. 功能验收同时核实受影响的旧路径、开关前后行为和实际构建。验收暴露相关故障时由对应专家在原任务内协查。集成返回的修复后重新核对组合 diff 和原验收用例。

独立新请求按目标选入口。已有功能错误与渲染异常走 [Bugfix](../unity-bugfix-squad/SKILL.md)，异常退出或挂起走[崩溃小队](../unity-crash-squad/SKILL.md)，已有性能数据与优化分析走[性能小队](../unity-performance-squad/SKILL.md)。

用 `status` 中的 `assists` 核对协查结论、快照和版本。将有效证据交给原架构师，单列待补项。需要复查评审失败时，从 `status` 的 `acp_attempts` 查看历次结果。
