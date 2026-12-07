---
name: unity-crash-squad
description: 定位与修复 Unity Editor 或 Player 崩溃、闪退、异常退出、卡死、死锁、GPU Hang、设备移除和内存访问异常。分析 Dump、符号、崩溃日志、Slardar 和运行时生命周期。
---

# Unity 崩溃修复小队

一个任务默认只开本队，已有任务沿用原 `run`。需要其他专业时在同一任务用 `assist`，只派解决当前问题所需的共享角色。Git 同步、分支管理、Codebase MR 和 P4 操作按需用 `vcs --run $run` 派 `unity_vcs_engineer`，仍沿用本任务。纯调查默认不派测试。用 `assist --assign` 绑定协查版本。`unity_tester` 可只读设计用例，获授权的环境准备和修复前复现用 `prepare-test`。正式验证须通过 `test` 的评审与候选核验。按派工编号登记 `test-result`，主调度独立 `accept` 后 `finish`。具体参数见共用流程。

先读[共用调度与评审流程](../unity-engine-squad/references/shared-workflow.md)。新任务执行 `python $sq new --team crash --task "<简短目标或症状>"`。派 `unity_crash_engineer` 主责，保留原 agent ID。持续有进展的慢帧可请 `unity_performance_engineer` 协查。

1. 保全现场。匹配 PID、时间、构建、模块与符号，区分相邻启动、首个异常、检测位置和最终退出。按需使用已有 dump、系统事件、线上堆栈和进程日志。纯卡死核对线程等待、锁的所有者和两次采样间的进展。
2. GPU Hang 请 `unity_rendering_investigator` 按需独立核对 GPU 提交与完成点、DRED、Aftermath 和捕获工具影响。区分请求启用和实际产出。仅有最后 CPU 提交点时保留 GPU 归因缺口。内存持续增长可请性能工程师核实分配与保留。
3. 按共用流程登记主责和报告。记录可重现的故障签名、原始证据、置信度和最小验证实验。遇到不同故障签名时独立保全现场，明确原问题验收进度。
4. 仅调查时交付至此。需要修复时走共用评审与批准流程，优先用 `python $sq develop --run $run --crash-author-id <原主责ID>` 续派原作者。测试工程师复核故障触发条件、正常路径和受影响的生命周期。若修复只消除了次生崩溃，单列仍存在的原始故障。

按 `dispatch.agent_type` 续用或派遣原生崩溃角色。向主调度交回最早异常、检测点、协查证据与待证环节。需要复查评审失败时，从 `status` 的 `acp_attempts` 查看历次结果。
