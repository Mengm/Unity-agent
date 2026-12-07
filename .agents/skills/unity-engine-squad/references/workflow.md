# 需求与方案设计

调研 research、正式方案 design、功能交付 implement。安装、升级与迁移直接查[安装说明](INSTALL.md)。

架构师在同一阶段查明需求、源码调用链和架构约束。按已明确的指示优先使用 `grill-with-docs` 确认方案。先自行核对事实，再分轮询问真正影响取舍的问题，每项给建议和影响。维护一份草案，已答复事项不重复问。确认目标、非目标和验收场景后送审，方案意图确认不替代评审后的开发批准。

该技能只允许显式调用。先匹配目标 Git 项目和外部 domain 目录。配置齐备时按技能规则记录术语和重要 ADR。缺少调用条件或外部目录时在对话中澄清，不向源码仓库或其他项目写文档。需落盘时说明缺口。

调研登记 `source_findings`，含源码位置、现状和限制。正式方案或功能交付另登记 `requirements`、`architecture`、`acceptance`，覆盖兼容、线程与资源所有权、接口、开关、回退和新旧路径。默认由 `unity_architect` 主责。跨仓使用组合 diff，验收实际加载版本。

## 评审与交付

在同一任务内用 `investigate --run $run --lead <角色> --agent-id <实际ID> --report <报告>` 并逐项追加 `--evidence <名称>`，只登记报告已覆盖的证据。用 `status` 核实缺口。按[公共契约](../../unity-squad-core/references/contracts.md)处理评审、重试、作者接管、候选核验与版本管理。

实施路径为阶段内调研和设计 → `plan-review` → 当前方案的 `approve` → `develop` → `code-review` → `test` 与 `test-result` → `accept` → `finish`。方案和代码分别由原作者与 Reviewer 讨论。实现问题回原作者修改重审，方案范围或验收变化回本阶段修订并重新评审、批准。仅分析时不启用开发。
