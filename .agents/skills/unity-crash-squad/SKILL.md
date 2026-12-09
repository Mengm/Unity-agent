---
name: unity-crash-squad
description: 定位与修复 Unity Editor 或 Player 崩溃、闪退、异常退出、卡死、死锁、GPU Hang、设备移除和内存访问异常。分析 Dump、符号、崩溃日志、Slardar 和运行时生命周期。
---

# Unity 崩溃分析与修复设计

保留原始故障现场，核对进程、版本、符号和调用栈。按来源选择项目的 `local-crash-analysis`、`gpm-crash-analysis` 或适用的平台工具。
卡死核实线程进展和依赖，GPU Hang 对齐设备错误与提交时间线。区分首次异常和次生退出。修复后复验原触发条件及相邻的正常生命周期。

在 Orca 中，崩溃分析工程师主查，按证据请渲染或性能专家协查。区分故障点与根因，未证实先补证。涉及生命周期、并发、内存安全或 GPU Hang 的修复走高风险流程。

Orca 按[共享协作规则](../unity-squad-core/references/orca.md)选择流程、派工和验收。
