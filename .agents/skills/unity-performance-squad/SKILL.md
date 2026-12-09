---
name: unity-performance-squad
description: 分析 Unity Profiler、UPR、CPU/GPU、线程等待、帧耗时、掉帧、长帧、加载、内存增长和 GC，定位性能回退并验证优化收益。适合基线对比、瓶颈调查和定向优化。
---

# Unity 性能分析与优化设计

复用已有采样。T3 有 Profiler 数据时用 `analysis-profiler-data`，现场定位用 `qa-unityperf-locator`，内存快照用 `analysis-memory-snapshot`。需要时在匹配的引擎仓库使用 `unity-runtime-profiler`。
核实设备、版本、场景和统计区间，沿关键路径分析等待和长帧。缺少采样时可结合日志及源码提出假设并说明缺口。只有条件可比时报告优化收益。

在 Orca 中，性能分析工程师主查，涉及渲染时按需请渲染调查员协查。用基线和瓶颈证据提出定向优化及对比用例。架构调整、画质取舍或内存与性能权衡走复杂流程。

Orca 按[共享协作规则](../unity-squad-core/references/orca.md)选择流程、派工和验收。
