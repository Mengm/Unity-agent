# Unity · Orca 本机协作

在 Orca 打开 **Unity任务协调官**，每个需求新建一个聊天。可以直接说“只读调查 JNPM #854964，列出证据和缺口”或“设计修复方案，评审后等我批准”。用 Bot Home 的 Needs you 处理决策和批准，在原聊天收取结果。

## 本机配置

1. 在 Orca 登录本机 Agent，添加现有的 [T3-FullStack](T3-FullStack/AGENTS.md) 文件夹，核实三仓联接。T3 使用项目现有的 P4 工作区。
2. 按下表创建或复用本机 Bot。将模板正文放入对应 Bot 的 SOUL.md，保留已有个人约束和记忆。每个 Bot 补充工作区绝对路径，按工作区入口选择项目工具。Bot 的主目录与项目目录分开。
3. 先在新聊天中试一张只读单。确认角色能访问目标项目、读到项目 Skill、直接回复原问题，并在完成后唤醒协调官。已有 Bot 需新开聊天核对新职责生效。

| Bot | 工作 |
|---|---|
| [Unity任务协调官](bots/coordinator.md) | 接单、组织分工、收取批准、验收 |
| [方案架构师](bots/unity_architect.md) | 只读定位与方案 |
| [Unity开发工程师](bots/unity_developer.md) | 授权范围内的开发与返工 |
| [CodeReview工程师](bots/reviewer.md) | 独立复核调查、方案和实际差异 |
| [测试工程师](bots/unity_tester.md) | 复现、回归与实测证据 |
| [性能分析工程师](bots/unity_performance_engineer.md) | 性能归因与对照 |
| [崩溃分析工程师](bots/unity_crash_engineer.md) | 崩溃与挂起 |
| [渲染调查员](bots/unity_rendering_investigator.md) | 画面异常和截帧 |
| [版本管理工程师](bots/unity_vcs_engineer.md) | 受托 Git、P4 和 MR 操作 |

## 协作与验证

派工、问答、等待与续办使用 [Orca 原生 Orchestration](https://orca.dev/docs/cli/orchestration)。协调官核实 T3 工单后共享摘要和证据位置，各角色按需补查。详见[协作规则](.agents/skills/unity-squad-core/references/orca.md)。

- **只读调查**。简单查询直接答复，专业分析交主责。复杂结论、证据冲突或用户要求时独立复核。只读交付后停止。
- **常规修改**。用户明确要求实施，依据充分、范围清楚且低风险易回退时，合并调查和方案，直接开发。
- **复杂或高风险修改**。四队按实际改动统一判级。合并评审调查证据和方案，评审通过后由用户确认具体方案再实施。拒绝即停，范围扩大或风险升级重新评审确认。
- **验收**。独立代码评审与回归并行，同一候选版本两项均通过且必测全部通过才验收。共享环境先结束或停止旧版验证，再返工并重审复测。回写、提交、推送、创建或合入 MR、发布和外发分别需要明确授权。
- **恢复**。重启后从原聊天查当前任务与派工结果，先核实再续办。旧调度系统的历史记录只供查证，未完事项需在新聊天中明确范围与进度。

仓库中的 [Skill 库](.agents/skills/README.md) 和其他客户端的角色生成工具可独立使用。Orca 运行时只需本机 Bot、对应项目和所需工具。

JNPM 工单的只读调查、队列恢复和回执校验见 [JNPM Adapter](tools/jnpm-adapter/README.md)。
