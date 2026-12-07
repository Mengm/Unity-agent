---
name: unity-runtime-memory-edit
description: Inspect and change values in a running Windows Unity Editor or Player using PDB-backed object discovery, guarded process-memory writes, or main-thread native setter calls. Use for live memory edits and disabling a camera in game.exe without restarting. Android debugging and persistent source patches use their own workflows.
---

# Unity 运行时内存修改

将用户要求的状态修改落实到指定的活进程，核验结果，并让进程继续正常运行。授权来自当前用户任务；创建或调用本 skill 本身不授权修改其他进程。已明确要求的运行时修改可直接执行，无需重复确认。

## 选择修改方式

| 状态 | 方式 |
|---|---|
| 独立、已核实类型与生命周期的数据字段，写入不需要额外维护系统状态 | 直接读写内存；使用 `scripts/Edit-ProcessMemory.ps1` |
| setter 会维护管理器、缓存、引用、生命周期或线程状态 | 在安全的主线程断点调用原生 setter |
| 布局、身份或写入后不变量尚不清楚 | 继续只读定位；明确前不能写入 |

例如 `Camera.enabled` 要调用 `Behaviour::SetEnabled`。仅把 `m_Enabled` 写成 0 不会执行移出 RenderManager 等逻辑，不能视为完成禁用。

## 1. 确定目标和布局

若使用项目源码，先遵守当前 AGENTS.md 的项目注册表匹配规则。运行时操作不要求建立源码分支或构建；只有另行修改仓库文件时才进入其工程流程。

记录 PID、启动时间、可执行文件路径、UnityPlayer/Unity 模块基址及实际二进制、匹配的 PDB。用路径、窗口和启动参数区分同名进程。ASLR 地址及对象地址仅对当前进程和当前对象生命周期有效；重启、场景切换或对象重建后重新定位。

先做只读检查：

1. `Get-Process` / `Get-CimInstance Win32_Process` 确定进程。
2. 用 CDB 的 `lmvm UnityPlayer`（Editor 为 Unity）确定实际模块；在命令行使用 `-y <本地符号目录>`，避免启动阶段等待默认网络符号源。
3. 用匹配 PDB 的 `dt` 核实字段偏移、宽度、指针类型；函数用 `dbh name` 或非侵入式 `x <指定模块>!...` 收敛到唯一地址。匹配 PDB 不等于当前源码一定同版，以实际类型和反汇编为准。
4. 从有依据的管理器或对象表定位候选，检查 instance ID、GameObject 名称、类型和启用状态。避免把同名对象或主相机误当目标。

权限错误先检查执行会话和目标完整性级别。确需管理员时使用正常的 `Start-Process -Verb RunAs -WindowStyle Hidden`；报告可能出现的 UAC 提示，尊重系统授权结果。

## 2A. 直接读写字段

读取 [references/direct-memory.md](references/direct-memory.md)，按实际类型编码新值。

- 先保存原始字节、地址、进程启动时间和对象身份；检查目标字段的同步要求。原值比对不是原子 compare-and-swap，不能取代同步。
- 使用助手脚本的 `Read` 模式读取。完成身份、布局和同步检查后才调用 `Write`，提供同长度 `ExpectedHex` / `NewHex`、启动时间和一个不存在的绝对记录路径。
- 工具在写入前再次比较原值，并在写入前落盘恢复记录、写后读回。原值不符、页面不可写、跨区域或执行页写入会停止。
- 写入或验证失败后先重新读取、诊断；不要盲目重试或自动回写旧值。回滚也需确认当前对象身份，并以当前值为 ExpectedHex、原值为 NewHex 做一次新操作。
- 结构体和多字段更新需要保持整体不变量；避免对指针、引用计数、容器内部和对象生命周期字段做裸写。

## 2B. 调用原生 setter

读取 [references/cdb-setter.md](references/cdb-setter.md)。若项目提供 `unity-runtime-debugger`，同时遵循其 attach / detach 规则；setter 序列在命中和超时分支均须有可达 `qd`。

先验证一次最小 attach → `qd`。预先核实函数原型、地址和安全调用位置，然后在主线程的合适时机一次性断下，调用 setter 并验证。CDB `.call` 首参是成员函数的 `this`，参数表达式用 C++ 规则；布尔关闭参数用已验证的数值 `0`。

## 3. 完成条件

- 从引擎状态或内存读回新值，并检查关联不变量；尽可能在恢复运行几帧后再次核验。
- 进程仍存活、响应；本次 CDB 已正常退出。若做过线程挂起，确认自己引入的挂起已解除。
- 简要告知目标、已修改状态及其运行时有效范围。保存必要的修改记录，恢复时重新确认对象生命周期。

## 调试器恢复

- 无论侵入式还是非侵入式附加，都正常 `qd` 退出。非侵入式默认可能挂起线程；强杀它也可能留下挂起计数。
- 已在 `g` 中等待时，用 console Ctrl+C 推进到超时分支的 `qd`；不要强杀侵入式 CDB。不要用 Ctrl+C 猜测修复解析失败，命令应先预检。
- 使用独立 helper 发送 console break；helper 执行 `FreeConsole` 后，后续 CDB 用新的 `Start-Process` 启动，不能复用已脱离控制台的 shell 直接执行。
- 若发生遗留挂起，先确认所有相关调试器已退出，再用 `NtQueryInformationThread(ThreadSuspendCount=35)` 检查。只撤销有证据由本次操作引入的那一次挂起；不能循环 ResumeThread 到 0，也不能把本次某个固定线程数用于其他运行实例。
