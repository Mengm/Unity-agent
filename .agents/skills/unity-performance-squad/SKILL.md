---
name: unity-performance-squad
description: 分析 Unity Profiler、UPR、CPU/GPU、线程等待、帧耗时、掉帧、长帧、加载、内存增长和 GC，定位性能回退并验证优化收益。适合基线对比、瓶颈调查和定向优化。
---

# Unity 性能分析与优化设计

复用已有采样。T3 有 Profiler 数据时用 `analysis-profiler-data`，现场定位用 `qa-unityperf-locator`，内存快照用 `analysis-memory-snapshot`。需要时在匹配的引擎仓库使用 `unity-runtime-profiler`。
核实设备、版本、场景和统计区间，沿关键路径分析等待和长帧。缺少采样时可结合日志及源码提出假设并说明缺口。只有条件可比时报告优化收益。

在 Orca 中，性能分析工程师主查。涉及渲染时请渲染调查员协查。给出可比数据、瓶颈和依据，缺采样时标明假设。按[本机协作说明](../unity-squad-core/references/orca.md)派工和验收。
