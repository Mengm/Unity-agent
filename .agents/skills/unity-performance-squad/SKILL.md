---
name: unity-performance-squad
description: 分析 Unity Profiler、UPR、CPU/GPU、线程等待、帧耗时、掉帧、长帧、加载、内存增长和 GC，定位性能回退并验证优化收益。适合基线对比、瓶颈调查和定向优化。
---

# Unity 性能分析小队

一个任务默认只开本队，已有任务沿用原 `run`。需要其他专业时在同一任务用 `assist`，只派解决当前问题所需的共享角色。Git 同步、分支管理、Codebase MR 和 P4 操作按需用 `vcs --run $run` 派 `unity_vcs_engineer`，仍沿用本任务。纯调查默认不派测试。用 `assist --assign` 绑定协查版本。`unity_tester` 可只读设计用例，获授权的环境准备和修复前复现用 `prepare-test`。正式验证须通过 `test` 的评审与候选核验。按派工编号登记 `test-result`，主调度独立 `accept` 后 `finish`。具体参数见共用流程。

先读[共用调度与评审流程](../unity-engine-squad/references/shared-workflow.md)。新任务执行 `python $sq new --team performance --task "<简短目标或症状>"`。派 `unity_performance_engineer` 主责。GPU 耗时可请渲染工程师查 Pass 和资源，内存保留可请崩溃工程师查生命周期。过程中遇到死锁或设备移除，请 `unity_crash_engineer` 协查。

1. 核对基线与候选的构建、硬件、开关、内容、镜头、负载、预热、采样长度和缺失帧。优先复用已有 Profiler、UPR、时间线或逐帧导出。明确采样来源与口径，必要时按相似负载或事件对齐。
2. 逐帧统计可用的平均值、P95、P99、最大值与长帧占比，注明分位算法、异常帧号和关键 Marker。区分 EditorLoop、PlayerLoop、渲染线程、Worker 与 GPU，沿等待关系查关键路径。内存调查区分分配速度、峰值、GC 后保留和持续增长。
3. 渲染线程按可用数据分别报告根区间、等待并集、扣除等待后的余量。确认根 self 是未细分时间且与等待互斥时，再从余量扣除根 self，得到已采样非等待耗时。先逐帧计算再聚合。缺少覆盖信息时写明限制，避免嵌套重复扣减或把余量当 GPU 时间。
4. 按共用流程登记报告，区分实测、估算、样本差异和因果。只分析时给出最小对照实验。需优化时按共用流程由开发者实施，测试工程师独立执行同条件 A/B，复核长尾和画面正确性。同一优化涉及架构取舍时请 `unity_architect` 协查。

按 `dispatch.agent_type` 派遣原生性能角色。交回摘要注明 A/B 区间、差值、尾部指标与可比性限制，补测仍用原 ID。需要复查评审失败时，从 `status` 的 `acp_attempts` 查看历次结果。
