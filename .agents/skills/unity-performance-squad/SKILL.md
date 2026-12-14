---
name: unity-performance-squad
description: 使用 Profiler、UPR 等数据定位 Unity 卡顿、掉帧、加载和内存问题，分析 CPU/GPU 瓶颈并验证优化收益。
---

# Unity 性能优化

## 调查

- 按数据源选工具。分析已有 T3 Profiler 数据用 `analysis-profiler-data`，分析内存快照用 `analysis-memory-snapshot`。
- 现场定位才用 `qa-unityperf-locator`。需要引擎采样时在对应仓库用 `unity-runtime-profiler`。
- 沿关键路径分析长帧、线程等待和 GC。缺少采样时，用日志和源码提出假设并注明证据缺口。

## 优化与验证

- 针对瓶颈优化。对照基线核实设备、版本、场景和统计区间，条件可比时才量化收益。
- 架构调整、画质取舍或内存与性能权衡走复杂流程。

按[调查规则](../unity-squad-core/references/investigation.md)核实证据；实施前核对[授权与验收要求](../unity-squad-core/references/delivery.md)。
