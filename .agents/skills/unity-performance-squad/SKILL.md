---
name: unity-performance-squad
description: 分析 Unity Profiler、UPR、CPU/GPU、线程等待、帧耗时、掉帧、长帧、加载、内存增长和 GC，定位性能回退并验证优化收益。适合基线对比、瓶颈调查和定向优化。
---

# Unity 性能分析与优化设计

单样本分析 analyze、对比 compare、优化交付 optimize。

先读[本队流程](references/workflow.md)和[公共契约](../unity-squad-core/references/contracts.md)。从入口真实目录定位[调度器](../unity-squad-core/scripts/squad.py)，记为 `$sq`。新任务执行 `python $sq new --team performance --goal <目标> --task "<用户目标或具体症状>"`。已有任务用原 `run` 查询 `status`，按需协查。按照[Orca 派工说明](../unity-squad-core/references/orca.md)执行 `orca-start`，回到本单登记实际会话和报告。

性能工程师在同一阶段核实基线、定位瓶颈和设计优化。优先复用已有 Profiler、UPR、时间线、逐帧导出和报告。先查原始记录、重算缺失统计、按相似负载对齐区间。充分时直接分析，不启动场景或重复采集。仍不足时说明缺失的指标、范围、版本与停止条件，在授权内只补必要片段或不可比的一组。无需为单样本强制补 B 组。

只按用户目标交付。改代码必须完成方案评审、用户批准、开发、实际 diff 代码评审、独立测试和验收。

四队默认串行。按公共契约把阶段交给已绑定的角色 Bot。正式方案与代码评审只接受 CodeReview工程师 Bot 的对应版本结论，独立调研继续用 ACP。
