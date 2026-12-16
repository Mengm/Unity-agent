---
name: unity-crash-squad
description: 分析和修复 Unity Editor、Player 崩溃、卡死、死锁、GPU Hang、设备移除和内存访问异常。支持 Dump 和 Slardar 分析。
---

# Unity 崩溃与卡死

## 调查

- 保留现场，核对进程、版本、符号和调用栈。线上事件按平台查证，支持的 iOS/Android 事件用 [GPM](../gpm-crash-analysis/SKILL.md)，Slardar PC 事件用 [Slardar](../bytedance-slardar/SKILL.md)。
- 拿到 Windows DMP（含附件中的转储）后，解析前先查[本地崩溃分析](../local-crash-analysis/SKILL.md)的输入与能力。已有堆栈能回答问题时直接复用，需核对寄存器、调用者或内存槽时只补查缺口。
- 需要跨引擎、包和业务代码追踪写入点、调用时序或接口约束时，按[源码调研](../unity-source-research/SKILL.md)核对事故版本的调用两端。单点查行号无需加载。
- 卡死时检查线程进展和依赖。GPU Hang 时对齐设备错误与提交时间线。
- 区分首次异常和次生退出。核实故障点与根因的关系，标明推断。

## 修复与验证

- 涉及生命周期、并发、内存安全或 GPU Hang 的修复走高风险流程。
- 复验原触发条件和相邻的正常生命周期。

按[调查规则](../unity-squad-core/references/investigation.md)核实证据；实施前核对[授权与验收要求](../unity-squad-core/references/delivery.md)。
