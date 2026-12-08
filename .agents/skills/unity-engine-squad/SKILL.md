---
name: unity-engine-squad
description: 负责 Unity 引擎、Packages、T3 的新功能、架构演进、接口改造和跨仓集成。用于需求设计、Feature 实施与功能验收，以及安装或升级四个 Unity 小队。
---

# Unity 需求与方案设计

调研 research、正式方案 design、功能交付 implement。安装、升级与迁移直接查[安装说明](INSTALL.md)。

先读[本队流程](references/workflow.md)和[公共契约](../unity-squad-core/references/contracts.md)。从入口真实目录定位[调度器](../unity-squad-core/scripts/squad.py)，记为 `$sq`。新任务执行 `python $sq new --team engine --goal <目标> --task "<用户目标或具体症状>"`。已有任务用原 `run` 查询 `status`，按需协查。按照[Orca 派工说明](../unity-squad-core/references/orca.md)执行 `orca-start`，回到本单登记实际会话和报告。

架构师在同一阶段查明需求、源码调用链和架构约束。按已明确的指示优先使用 `grill-with-docs` 确认方案。先自行核对事实，再分轮询问真正影响取舍的问题，每项给建议和影响。维护一份草案，已答复事项不重复问。确认目标、非目标和验收场景后送审，方案意图确认不替代评审后的开发批准。

只按用户目标交付。改代码必须完成方案评审、用户批准、开发、实际 diff 代码评审、独立测试和验收。

四队默认串行。按公共契约把阶段交给已绑定的角色 Bot。正式方案与代码评审只接受 CodeReview工程师 Bot 的对应版本结论，独立调研继续用 ACP。
