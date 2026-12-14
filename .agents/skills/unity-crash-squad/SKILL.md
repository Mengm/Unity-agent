---
name: unity-crash-squad
description: 分析和修复 Unity Editor、Player 崩溃、卡死、死锁、GPU Hang、设备移除和内存访问异常。支持 Dump 和 Slardar 分析。
---

# Unity 崩溃与卡死

## 调查

- 保留现场，核对进程、版本、符号和调用栈。按来源选用 `local-crash-analysis`、`gpm-crash-analysis` 或平台工具。
- 卡死时检查线程进展和依赖。GPU Hang 时对齐设备错误与提交时间线。
- 区分首次异常和次生退出。核实故障点与根因的关系，标明推断。

## 修复与验证

- 涉及生命周期、并发、内存安全或 GPU Hang 的修复走高风险流程。
- 复验原触发条件和相邻的正常生命周期。

按[调查规则](../unity-squad-core/references/investigation.md)核实证据；实施前核对[授权与验收要求](../unity-squad-core/references/delivery.md)。
