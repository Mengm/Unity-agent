# GPU 挂起取证与资源链

按当前问题读取相应小节。以下符号是 Unity D3D12 分支的搜索起点，布局、签名和实现必须用当前二进制/PDB/源码核实。

## 1. 从已有材料提取新信息

先列出同一轮的 manifest、Game.log、调试器日志、系统 GPU 事件、完整 dump、dispatch ring 与驱逐/驻留记录；检查 dump 确实写完且能打开。小型 dump 可能不含对象或诊断环，不能把“未保存”当作“对象不存在”。保留原文件，提取结果写到独立分析目录。

完整进程 dump 除 CPU 栈外，还可能含驱动保存的 GPU 异常报告。可在原始字节中定向搜索 ASCII/UTF-16 标记：

```text
SM EXCEPTION
MMU_FAULT
WarpErrorStatus
GlobalErrorStatus
TRAP_RETURN_PC
DVS_FAIL_SIGNATURE
```

大文件使用 mmap/分块扫描和有界上下文，不将整个 dump 解码或输出。命中字符串只是候选：

- 区分已填充的现场报告、格式模板、日志回显和重复副本；重复副本不代表多次故障。
- 保存文件偏移、经 minidump 内存映射验证的进程 VA、上下文和提取方法；文件偏移不等于 VA。
- 检查具体 SM/warp、状态值、线程故障类型及报告上下文是否自洽。
- 指令 PC 与数据 fault VA 不同。`DxrShaderInstance+offset` 不自动映射到某个游戏 shader，也不能当 BLAS 地址。
- 字符串报告可能陈旧；对照本轮身份、事件和其他状态，无法定时的证据注明限制。

若已有材料不能判定，明确缺的是哪个字段，再设计一次最小取证：例如首发 fault VA、确切资源版本或驱逐前后的事件序列，不是笼统增加日志量。

## 2. 先证明对象身份，再读取字段

1. 验证 DLL 哈希与私有 PDB GUID/age，记录模块加载基址。
2. 用匹配符号或反汇编确定字段与容器布局，不能沿用历史偏移。
3. 区分 `ID3D12GraphicsCommandList*` 与引擎 `D3D12CommandList*`。诊断字段叫 commandList 不代表它保存 wrapper。
4. 若从 native pointer 反查 wrapper，结合符号/vtable、native 成员、recording ID、submission、对象状态交叉验证；容器条目数应与声明 size 一致。
5. 同一指针会被重用；缺少 recording/submission/生命周期身份时，不把地址相同当作同一份命令。
6. 发现类型或偏移错误，明确将派生结果标记 INVALIDATED，再重提取，不能在最终报告继续引用旧数字。

离线 CDB 查询示意，先替换为已验证的模块及 wrapper：

```text
lmvm UnityPlayer
dt UnityPlayer!D3D12CommandList <verified-wrapper> m_CmdList
dt UnityPlayer!D3D12CommandList <verified-wrapper> m_DiagnosticRecordingID
dt UnityPlayer!D3D12CommandList <verified-wrapper> m_DiagnosticSubmissionSequence
?? ((D3D12CommandList*)<verified-wrapper>)->m_AccessedResources
```

这些不是可直接 attach 的命令模板；不存在的字段应按当前版本查证。不要调用目标进程中会改变状态的函数来获取取证数据。

## 3. DXR 间接依赖核验

对每个相关 dispatch 建立一行数据：

| 身份 | 依赖 | 保护 | 状态与时间 |
|---|---|---|---|
| recording/submission/queue、pass、RTAS、TLAS build serial | TLAS 物理版本、实际实例引用的 BLAS backing、SBT、descriptor 资源 | command access set、exact residency set、BLAS parent heap、last-use fence/generation | resident/evicted/freed、恢复/驱逐 HRESULT、事件序号、有效 completed fence |

基于**对应版本实际实例引用**求 `expected BLAS - command access set`，再检查父 heap 的 residency membership；BLAS 缓存总数只是对照，不能默认所有缓存条目都被该 dispatch 消费。

同时看 placed 和 committed BLAS：placed resource 的可分页对象通常是父 heap，committed resource 则检查自身管理对象。不要只查父 heap 而漏掉 committed BLAS，也不要把父 heap 驻留等同于 BLAS 对象生命周期安全。

必要的交叉验证：

- 当前 CPU 可见/裁剪实例是否对应挂起时的 TLAS 构建版本？若 CPU 已领先，应拿记录时的实例快照；拿不到时只证明当前状态，不能声称是精确挂起帧。
- build feedback 的“成功”具体是已录制、已提交还是 GPU 已完成？CPU pending 标志可能仅表示尚未消费反馈。
- TLAS/SBT 为 resident，但 BLAS 使用代次落后，是针对性线索；只比较同一代次体系，不能把不同 queue 的 fence 数值直接比较。
- `m_AccessedResources` 完整还不够：检查提交是否真正转成正确 pageable 集合、MakeResident 是否成功、队列 Wait/Signal 是否覆盖实际执行。
- post-TDR 的 EVICTED、空退休队列或完成代次已前进，都可能受错误恢复影响；优先以故障前事件、记录时快照和源码契约证明因果。

常见源码搜索起点：

```powershell
rg -n 'MarkResourceAccess|GetAccessedResources|ExecuteExactCommandLists' Runtime/GfxDevice/d3d12
rg -n 'referencedBLAS|AccelerationStructureDependencies|hitGroupAccessOnlyResources' Runtime/GfxDevice/d3d12
rg -n 'LastGPUSyncPoint|CompletedGenerationExclusive|MakeResident|Evict' External/DirectX Runtime/GfxDevice/d3d12
```

追查构建、绑定、缓存复用、提交、注销这几个边界的真实调用链；关键路径常在 `DXR/GfxDeviceDXR.cpp`、`DXR/D3D12RayTracingState.cpp`、`BufferD3D12.cpp`、`D3D12CommandList.cpp`、`GfxTaskExecutorD3D12.cpp`、`D3D12MemoryManager.cpp` 和 residency helper。

## 4. 资源故障的判别

| 观察 | 优先验证的机制 | 不足以证明的结论 |
|---|---|---|
| TLAS 使用集合有条目，实际 BLAS 依赖缺失 | 构建依赖是否发布、消费/缓存路径是否展开 | 每次挂起都由该 BLAS 导致 |
| 集合完整，但在未完成执行前驱逐 | completed generation 边界、提交到 Signal 的窗口、锁与旧分页工作 | 所有驱逐都应禁用 |
| MakeResident 失败后仍执行消费者 | 成功计数、原始对象身份、重试状态、失败传播 | 本轮一定发生过 OOM |
| TDR 后 fence 返回 `UINT64_MAX` | 将设备失效识别为错误，不当作全部完成 | 此错误解释首发 TDR |
| 地址/描述符合法但输出版本错误 | producer、快照/发布、RDG 依赖、consumer 版本 | validation 一定能够报告 |
| 依赖完整且驻留/生命周期证据正常 | 跨队列 Wait/Signal、上传/屏障、shader 输入/指令、驱动 | 仍应继续移植 BLAS 修复 |

只有已知某个 fence 确认代表相关 GPU 工作完成，才用于释放或驱逐。不要把 requested fence、仅已发布 Signal、同步点列表为空当作完成证据。

分析跨队列等待环时，用 fence 对象、代次、目标值与实际入队顺序建立依赖关系，并检查其他队列、先前批次或 CPU 是否还有可达 Signal；排除其他解锁来源后，才能把互等线索升级为已确认死锁。

## 5. 诊断工具选择与盲区

- Debug layer、GBV、独立 NVIDIA RT validation 分别记录启用结果。检查当前分支初始化条件；例如某些实现开启 debug layer 时会跳过 Aftermath，不能将这种本地互斥当作所有 SDK 的通则。
- RT validation 零报错时检查消息刷新点，特别是设备丢失后是否在 fatal 前刷新；发现未刷新只能说明阴性证据不充分，不能捏造待刷新的错误。
- DRED recording 名称可能带 ` (debug layer indirect)`；按真实名称格式验证解析及诊断环关联，不能默默将解析失败的 0 当作有效 ID。
- 如需 GPU 指令或 fault VA，而现有数据没有，选择 DRED/Aftermath 或厂商 GPU dump 的独立诊断轮；启用方式由当前实现和官方文档确认。记录诊断开销/时序变化，不把它与旧轮次混合。
- 若 CDB 启动改变了 heap 行为，记录并核验该变化；本案例使用 `-hd` 排除 debug heap 干扰，不能仅凭命令行假设实际状态。

## 6. 最小追加取证与验收记录

可按缺口添加有界事件环，而不是无差别每帧打印：

```text
recording/submission/queue + 时间或有序事件号
TLAS physical version/build serial + required/captured BLAS
resource/pageable identity + operation + HRESULT
last-use fence/generation + observed valid completed value
```

在记录与提交边界各检查一次依赖，捕捉缓存复用、原地重建、物理资源换代。设备失效时尽早保存诊断环和消息，避免后续清理覆盖现场。

核心修复的验收表至少能回答：相同基线下缺失集合是否从非空变为空；父 heap 保护是否同步；是否覆盖实际驱逐/恢复压力；是否通过原触发窗口和约定路线。机制验证与症状不复现分别报告；两者联合提高置信度，有限覆盖仍不保证所有未来运行。
