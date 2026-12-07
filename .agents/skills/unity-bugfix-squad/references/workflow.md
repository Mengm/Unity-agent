# 问题定位与修复设计

环境 environment、摆现场 setup_only、观察复现 observe、定位 diagnose、修复 fix。

普通问题由架构师调查，画面问题按路由由渲染工程师主责。核对期望、失败版本与首个违反契约的位置。简单错误有直接代码或日志依据时跳过修复前复现，注明“未执行”和依据，不能填成未复现。已有现场或帧捕获优先复用。多个原因仍可能成立时做最小对照实验。按需比较正常帧、异常帧、首个差异 Pass、绑定和提交，区分原生现场和回放。

明确要求观察或摆现场时使用 `prepare-test --mode reproduction --goal observe` 或 `setup_only`，记录实际结果。环境目标使用 `--mode environment`。观察任务未实测不能交付。定位登记 `defect_evidence`，包含因果链、反证及限制。修复另登记 `minimal_fix` 和 `regression_cases`，由架构师提交最小改动、回退、原失败路径与相邻正常路径。跳过修复前复现不影响修复后独立回归。

## 评审与交付

在同一任务内用 `investigate --run $run --lead <角色> --agent-id <实际ID> --report <报告>` 并逐项追加 `--evidence <名称>`，只登记报告已覆盖的证据。用 `status` 核实缺口。按[公共契约](../../unity-squad-core/references/contracts.md)处理评审、重试、作者接管、候选核验与版本管理。

实施路径为阶段内调研和设计 → `plan-review` → 当前方案的 `approve` → `develop` → `code-review` → `test` 与 `test-result` → `accept` → `finish`。方案和代码分别由原作者与 Reviewer 讨论。实现问题回原作者修改重审，方案范围或验收变化回本阶段修订并重新评审、批准。仅分析时不启用开发。
