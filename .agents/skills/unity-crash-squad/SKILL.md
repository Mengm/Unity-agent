---
name: unity-crash-squad
description: 定位与修复 Unity Editor 或 Player 崩溃、闪退、异常退出、卡死、死锁、GPU Hang、设备移除和内存访问异常。分析 Dump、符号、崩溃日志、Slardar 和运行时生命周期。
---

# Unity 崩溃分析与修复设计

保全 preserve、分析 diagnose、修复 fix。

先读[本队流程](references/workflow.md)和[公共契约](../unity-squad-core/references/contracts.md)。从入口真实目录定位[调度器](../unity-squad-core/scripts/squad.py)，记为 `$sq`。新任务执行 `python $sq new --team crash --goal <目标> --task "<用户目标或具体症状>"`。已有任务用原 `run` 查询 `status`，按需协查。按照[Orca 派工说明](../unity-squad-core/references/orca.md)执行 `orca-start`，回到本单登记实际会话和报告。

由 `unity_crash_engineer` 在同一阶段保全或补取现场、归因并拟定方案。优先保护原始进程和已有材料。没有本地 Dump 也可开始。按已有授权从 Slardar、工单、用户指定的 GPM 事件或构建归档查询并按缺口下载日志、Dump、模块与符号。记录事件、时间、构建、来源位置及符号匹配情况。保护原件，不记录令牌或临时签名链接。

只按用户目标交付。改代码必须完成方案评审、用户批准、开发、实际 diff 代码评审、独立测试和验收。

四队默认串行。按公共契约把阶段交给已绑定的角色 Bot。正式方案与代码评审只接受 CodeReview工程师 Bot 的对应版本结论，独立调研继续用 ACP。
