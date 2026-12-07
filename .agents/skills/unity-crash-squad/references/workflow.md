# 崩溃分析与修复设计

保全 preserve、分析 diagnose、修复 fix。

由 `unity_crash_engineer` 在同一阶段保全或补取现场、归因并拟定方案。优先保护原始进程和已有材料。没有本地 Dump 也可开始。按已有授权从 Slardar、工单、用户指定的 GPM 事件或构建归档查询并按缺口下载日志、Dump、模块与符号。记录事件、时间、构建、来源位置及符号匹配情况。保护原件，不记录令牌或临时签名链接。

区分首次异常、检测点和最终退出。卡死核实多次采样的等待与进展，GPU Hang 核实 DRED、Aftermath 与完成点。不同签名单列，证据不足时标明候选和最小补证办法。保全登记 `incident_materials`。分析另登记 `fault_analysis`。修复还需 `repair_strategy` 和 `stability_cases`，含所有权、时序、复测条件、偶现样本和正常生命周期。架构师整理送审方案。批准后优先用 `develop --crash-author-id <原主责ID>` 续派原作者。不得用消除次生故障替代原故障验收。

## 评审与交付

在同一任务内用 `investigate --run $run --lead <角色> --agent-id <实际ID> --report <报告>` 并逐项追加 `--evidence <名称>`，只登记报告已覆盖的证据。用 `status` 核实缺口。按[公共契约](../../unity-squad-core/references/contracts.md)处理评审、重试、作者接管、候选核验与版本管理。

实施路径为阶段内调研和设计 → `plan-review` → 当前方案的 `approve` → `develop` → `code-review` → `test` 与 `test-result` → `accept` → `finish`。方案和代码分别由原作者与 Reviewer 讨论。实现问题回原作者修改重审，方案范围或验收变化回本阶段修订并重新评审、批准。仅分析时不启用开发。
