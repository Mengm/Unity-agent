# 从 FPS 波动追到根因

## 先定位问题类型

- **稳定超预算**：分段 P50/P95；用根级 Main Thread scope 建立 16.67 ms 预算，选普通慢帧和普通快帧。不要靠去掉最大尖峰宣称稳定 60 FPS。
- **反复快慢交替**：先查同帧日志、主线程等待、上一渲染帧 SBT/PSO/其他工作的关系；lag 必须由时间线验证，不固定所有报告都等上一帧。
- **少数极端帧**：逐帧展开代表值与相邻恢复帧。日志输出、PSO 创建、资源加载锁、交换链暂停可能是不同原因。

## 关键证据链

1. 从 CPU 平行数组获得 UI 帧号、数据库 id 与精确数组位置。
2. 选“触发帧 → 慢帧 → 恢复帧”；并非只选慢帧。
3. 从 flame 的 O/C 事件还原调用树与时间范围；保留 `shared.frames[].meta`。
4. 在 Main Thread 查业务变更，在 Render Thread 查候选版本、消费要求、回退结果与等待，然后核对谁先发生。
5. 给出可审阅的数字与原始 JSON 路径；如果下一帧只是在等待已被前序工作拖迟的 draw/present，不能因没有与 SBT 逐微秒重叠就否认队列延迟，也不能未经同一时钟验证就断言因果。

## 常见标记的正确解释

| 观察 | 接着查什么 | 不应直接得出 |
|---|---|---|
| Gfx.WaitForPresentOnGfxThread | 同时段渲染线程在做什么、何时完成 | GPU 一定过慢 |
| WaitForJobGroupID / Idle | 对应 Job、依赖与 Worker；等待中也可能帮忙执行 Job | 等待时间就是某算法纯计算时间 |
| CreateGraphicsPSO / CreateComputePSO.DriverCall | 首次使用、key、真实图形状态／kernel、缓存 | 所有类似卡顿都来自 PSO |
| DXGI.WaitOnSwapChain | Present、窗口／显示状态、GPU、采集干扰 | 自动认定切窗口、截图或驱动故障 |
| Log.Error / LogStringToConsole | 错误正文、业务调用、次数、堆栈与同步输出 | 只把日志屏蔽即修好了逻辑 |
| SBT StrictInputJoin / PendingJob | readyBeforeJoin、请求与源版本、ActiveFallback 的明确 reason | 一律是 Worker 不够或仅需放宽兼容校验 |
| MainThreadFinalRelease | 谁持有最后引用、对象/容器范围和 fence | 可以不顾线程与生命周期直接异步析构 |

## SBT 失效专项：线索，不是默认结论

曾验证过的链路是：材质 Keyword／HashInvalidateFull 或对象回池恢复 Renderer 材质槽 → 不保留兼容性的通知 → 候选版本落后 → StrictInputJoin → active fallback 被拒绝 → SBT 生产/依赖收集/描述符合并 → 下一主线程帧等待。

需要重新找到这些证据才可用于新报告：

- 业务路径，例如 MatEffectObjectManager.RecomputeMaterials 或 RevertCacheMaterials；实际 `reason`、`preservesFallback`、Renderer/Material ID。
- `StrictVersions` 中 requested/source 与 requestedCompatibility/sourceCompatibility；`StrictGenerations`、readyBeforeJoin。
- `ActiveFallback.Selection` 与 `Rejected.reason`。例如 not-compatible-pending-binding 是明确记录；rejection=512 只是数值，未经对应构建源码验证不解释具体 bit。
- `DemandResolution.missingKeys=0` 不等于输入已就绪。候选存在与 producer 完成是两件事。
- `Material.PropertyValueWrite` 若 preservesFallback=1，不能自动归入破坏兼容性的变化。
- 同帧出现两套消费要求版本是发布边界线索；不能仅凭数量一致或版本递增认定通知冗余。缺少关键词名/资产名时明确定位边界。

修复方向应是减少无效／重复输入变化、合并合理的通知、对齐最终版本与生产/消费时机、合法保留兼容旧结果及局部重建。真实不兼容变化不能被强制忽略。

## 统计边界

- 首先保留未过滤整段统计。任何“日志 <1 ms，帧 <100 ms”之类 cohort 只回答该子集问题，必须写明范围与分母。
- 同帧相关系数与滞后一帧相关系数可以筛选候选。验证最终依赖事件元数据、实际调用路径、时间先后和恢复帧。
- 分组均值差不能直接当作修复收益。两组可能有不同工作量，删除日志帧也不等于关闭日志实验。
- 同名 marker 的 scope 在新构建可能改变；缺失 marker 不作“零耗时”处理。
- main/render 的总耗时按墙钟会重叠。用不重叠根 scope 或时间区间并集估计路径成本，不能将主线程等待与渲染工作重复相加。
- GPU 未采集、硬件值全零、目标帧调用树缺失均应作为限制，不推导出“GPU 无压力”“内存零占用”或把下一帧树代入。

## 报告最少应让读者判断

当前构建与范围、普通帧预算缺口、最重要的一条或几条根因、代表帧及必要 metadata、验证与未知项、按证据排序的优化步骤。区分根因已证实、触发资产未定位、方案尚未复测。不要只给函数排行榜或把同一历史诊断复制成每份报告的答案。
