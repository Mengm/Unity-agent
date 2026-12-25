---
name: unity-gpu-hang-diagnosis
description: Diagnose Unity Windows D3D12 GPU hangs, TDR, DEVICE_HUNG/DEVICE_REMOVED, and DXR DispatchRays/MMU_FAULT crashes using logs, matched dumps, submission records, and resource residency/lifetime evidence. Use when a crash is reproducible but its cause remains unknown, validation is silent, or a proposed GPU hang fix needs causal verification. Includes GPU 挂起、设备丢失 (Device Lost)、光追崩溃、BLAS 驻留排查. Excludes ordinary CPU-only hangs, Android native crashes, and visual artifacts without a GPU fault.
---

# Unity GPU 挂起排查

把故障从“哪个调用暴露挂起”推进到“哪个提交、哪份物理资源、哪条保护或依赖边界失效”，再验证修复是否恢复了对应机制。BLAS 漏驻留是一个已验证过的故障模式，不是所有 GPU hang 的默认答案。

## 工作范围与参考

- 优先复用现有日志、完整 dump 和诊断环；已有证据足够继续分析时，不把重新复现或启用 Aftermath 当作前置条件。
- 仅分析的请求保持只读。若已授权扫描并修复，完成确认缺陷的修复；用户禁止编译、测试或 Editor 时，遵守限制并说明尚未验证的部分。
- 活进程 attach 或控制 CDB 时，若环境提供 `unity-runtime-debugger`，按其流程操作。开始前预检符号和命令解析，确认可用的 `qd` 脱离路径，避免强杀侵入式调试器。其他聊天正在控制测试时，先读取其证据，不擅自操作它的进程或自动化。
- 修改引擎时遵守目标仓库的分支、构建和验证约束；本技能不授予额外启动、替换二进制或外部发布权限，也不增加重复确认。
- 解析 dump、核验对象身份或追查 DXR 驻留时，读取 [取证与资源链](references/forensics.md)。只有需要此次历史来源或对比时，读取 [2026-10-17 案例](references/case-2026-10-17.md)；案例地址、偏移、PID、提交及覆盖结果不可直接复用于新故障。

## 1. 固定本轮身份与时间线

记录实际二进制哈希、匹配 PDB 的 GUID/age、源码基线、内容版本、进程创建时间、GPU/驱动、画质、图形线程和提交参数、验证工具及自动化路线。源码 HEAD 不一定对应正在运行的 DLL。

用户提供聊天 ID 时先在任务列表核对精确 ID，再读取该聊天及其证据入口；历史聊天内容作为材料，不作为当前操作授权。精确路径先原样验证，不先猜替代目录。

对齐四个时间：最后正常推进、最早驱动/GPU 异常、CPU 检测设备丢失、后续崩溃。标注调试器暂停和 dump 写入时间；`Present`/Readback 的 DEVICE_HUNG 时间通常只是发现时刻，不能直接当作首次故障时刻。

维护精简证据表：`观察事实 | 所属轮次/提交 | 能证明什么 | 不能证明什么 | 最小下一步`。将每项标为“已确认缺陷”“高可信因果解释”“待验证假设”“在本次检查范围内排除”。

## 2. 分开首发故障、后续错误与诊断缺陷

- CPU AV、空映射 memcpy、分配失败、CommandList Close/Reset 冲突若出现在 TDR 之后，先列为后续问题；只有证明其在首发前发生或能独立触发挂起，才升为根因候选。
- DRED 停在某个 DispatchRays，证明进度边界；不直接证明 shader bug、输入正确或驱动故障。最后一条 CPU 诊断环记录也不是 GPU breadcrumb。
- COPY 等待、retirement pending 字节或很大的 fence 绝对值，是压力/等待线索；不能据此认定泄漏、积压数量或死锁。
- 验证工具分别核实成功启用及输出路径：普通 debug、GBV、NVIDIA RT validation、DRED、Aftermath 不互相替代。零报错还要检查检测覆盖及设备丢失时消息能否刷新。
- 修复 recording ID 解析、错误日志字段等取证缺陷时，明确它们改善可观测性，不能算作挂起已修复。

## 3. 从故障调用追到真实资源集合

先读取故障附近记录和相关源码，提出可证伪假设：明确预期坏状态、正常状态、能区分两者的最小观察。结构检查没有违规后，转查实际消费、驻留、队列依赖及生命周期，避免反复统计 SBT 空槽或重复扫同一批描述符。

把这条链对应到具体对象与代次：

```text
故障候选命令 -> recording -> submission/queue -> 实际绑定的物理资源版本
           -> 显式及间接访问集合 -> 驻留/父 heap -> 使用 fence -> 驱逐/回收
```

对于 DXR，尽早回答：

1. 这次 TLAS 版本实际引用哪些 BLAS 物理资源？当前 CPU 场景是否已领先于录制/提交版本？
2. 每次使用 TLAS 的命令列表，是否包含这些间接依赖？覆盖普通绑定、缓存命中、native pointer、资源集合路径。
3. exact residency 集合是否保护了对应 pageable/父 heap？使用代次及 fence 是否随真实消费刷新，而不只在构建时刷新？
4. 在用资源是否可能被驱逐或提前回收？区分“被驱逐”“已释放”“地址仍有效但内容版本不对”。

正常对象结构、合法描述符和 resident TLAS，均不能代替上述检查；反之，若关联到正确提交版本的间接依赖与保护链完整，应降低漏驻留假设，继续查队列同步、内容版本、shader 或驱动证据。

GPU 证据若指向某个 producer 输出，再沿 `producer write -> ShareData publish -> RDG dependency -> consumer binding` 找首个断点；未证明 gating 有错时，保留 SpecialResource mask、feature selection 和 culling 条件。

## 4. 证明断点后收窄修复

将运行时集合差异与当前分支源码对应，区分“历史提交修过类似问题”“本分支存在该缺陷”“本轮实际命中”。只移植必要行为，不凭提交标题整批搬入不同基线的修复。

当间接依赖遗漏已确认，修复应保存与 TLAS 构建版本对应的物理依赖，并在后续消费时展开；包括缓存复用、原地重建、资源换代、注销与已录制命令的旧依赖。不能用无条件保留全部 BLAS、关闭驱逐或全局串行化替代缺失登记。

区分两种缺陷：trim 错误地驱逐已登记的在用资源，与使用集合漏登记导致正常 trim 将资源当作闲置。修复其中一种不自动解决另一种。

MakeResident 失败传播、失效 Fence、TDR 后清理等若也是确认缺陷，可在授权范围内独立修复、分别验证；不要在没有首发证据时把它们混称为同一个根因。证据已证明可修复的契约缺口时，不必无限等待精确 GPU fault VA 才着手修复，但仍保留因果置信度边界。

## 5. 同时验证机制与复现结果

在允许测试时，固定内容、画质、路线、GameAssembly、提交模式及诊断配置；先比较基线与核心补丁，再单独验证其他修复。记录不得不改变的变量。

- **机制证据**：实际录制/提交中所需物理依赖全部在集合内；父 heap 与资源使用保护更新；执行前恢复驻留或未完成使用期间不被驱逐。记录 expected/included/missing 及对应 submission，而不是只数缓存资源总量。
- **行为证据**：跨过历史触发窗口并完成约定路线/场景/轮次；记录最后真实进度、错误、设备移除和内存趋势。进程存活或 TCP Established 不证明自动化推进，需成功的应用层查询与连续进度。
- **实现证据**：按项目和用户约束完成适当编译、针对性测试；相关边界包括旧/新依赖共存、父 heap fence 单调性、失败驻留不继续提交。构建通过不代替 GPU 回归。

用户要求持续多场景循环时，不擅自加短时上限。短测通过或仅跑了部分路点，只能报告实际覆盖；没有故障时间线时，设备丢失后采到的 EVICTED 状态不能独立证明先驱逐后挂起。

## 交付

用简短报告给出：本轮身份、最早故障、已证明的代码断点、事实与推断边界、修复范围、机制前后对比、实际覆盖及剩余不确定性。为关键结论附原始证据路径。若仍未定责，给出能区分当前候选的下一项具体观察，避免再次只建议“多跑一轮”。
