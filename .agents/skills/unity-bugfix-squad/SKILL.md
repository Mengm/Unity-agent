---
name: unity-bugfix-squad
description: 调查与修复 Unity 现有功能错误、逻辑回归、资源加载异常、编译或打包错误、渲染闪烁花屏和 JNPM Bug。以复现、根因验证、最小修复和原场景回归为主。
---

# Unity 问题定位与修复设计

环境 environment、摆现场 setup_only、观察复现 observe、定位 diagnose、修复 fix。

先读[本队流程](references/workflow.md)和[公共契约](../unity-squad-core/references/contracts.md)。从入口真实目录定位[调度器](../unity-squad-core/scripts/squad.py)，记为 `$sq`。新任务执行 `python $sq new --team bugfix --goal <目标> --task "<用户目标或具体症状>"`。已有任务用原 `run` 查询 `status`，按需协查。按照[Orca 派工说明](../unity-squad-core/references/orca.md)执行 `orca-start`，回到本单登记实际会话和报告。

普通问题由架构师调查，画面问题按路由由渲染工程师主责。核对期望、失败版本与首个违反契约的位置。简单错误有直接代码或日志依据时跳过修复前复现，注明“未执行”和依据，不能填成未复现。已有现场或帧捕获优先复用。多个原因仍可能成立时做最小对照实验。按需比较正常帧、异常帧、首个差异 Pass、绑定和提交，区分原生现场和回放。

只按用户目标交付。改代码必须完成方案评审、用户批准、开发、实际 diff 代码评审、独立测试和验收。

四队默认串行。按公共契约把阶段交给已绑定的角色 Bot。正式方案与代码评审只接受 CodeReview工程师 Bot 的对应版本结论，独立调研继续用 ACP。
