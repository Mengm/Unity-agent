# Unity · Orca 本机协作

在 Orca 打开 **Unity任务协调官**，每个需求新建一个聊天。可以直接说“只读调查 JNPM #854964，列出证据和缺口”或“设计修复方案，评审后等我批准”。用 Bot Home 的 Needs you 处理决策和批准，在原聊天收取结果。

## 本机配置

1. 在 Orca 登录本机 Agent，添加现有的 [T3-FullStack](T3-FullStack/AGENTS.md) 文件夹，核实三仓联接。T3 使用项目现有的 P4 工作区。
2. 按下表创建或复用本机 Bot。将模板正文放入对应 Bot 的 SOUL.md，保留已有个人约束和记忆。每个 Bot 补充工作区绝对路径，按目标项目的 AGENTS.md 选择工具。Bot 的主目录与项目目录分开。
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

派工、问答、等待与续办使用 [Orca 原生 Orchestration](https://orca.dev/docs/cli/orchestration)。项目已有工具优先，T3 单据由 `issue-detail` 调用项目 `jnpm-cli`。详见[协作规则](.agents/skills/unity-squad-core/references/orca.md)。

- **只读调查**。简单查询直接答复，专业分析交主责。复杂结论、证据冲突或用户要求时独立复核。只读交付后停止。
- **常规修改**。用户明确要求实施，依据充分、范围清楚且低风险易回退时，合并调查和方案，直接开发。
- **复杂或高风险修改**。合并评审调查证据和方案，评审通过后由用户确认具体方案再实施。拒绝即停，范围扩大或风险升级重新评审确认。
- **验收**。编译自测后并行开展独立代码评审和同版本回归，均通过才验收。原范围返工无需重复批准，新版本重审复测。回写、提交、推送、创建或合入 MR、发布和外发分别需要明确授权。
- **恢复**。重启后从原聊天查当前任务与派工结果，先核实再续办。旧调度系统的历史记录只供查证，未完事项需在新聊天中明确范围与进度。

仓库中的 [Skill 库](.agents/skills/README.md) 和其他客户端的角色生成工具可独立使用。Orca 运行时只需本机 Bot、对应项目和所需工具。

## 每日检查 JNPM（可选）

使用装有项目 jnpm-cli 依赖的 Python，在仓库根目录运行 `python -B scripts/jnpm_precheck.py ASSIGNEE_ID`。ID 可通过项目 CLI 的 `getCurrentUser` 查询。脚本经 T3-FullStack 联接访问项目，筛选全部版本中指派给本人的待修复 BUG（项目 5029、类型 19、状态 14）。

在本机 Orca 为 Unity任务协调官创建每日 00:00（Asia/Shanghai）的 Automation。Precheck 使用上述命令的绝对路径，超时 120 秒。每次新开聊天，结果返回 Bot 聊天。建议提示词如下，替换路径和 ID 后使用。

> 只处理用户主目录下 orca/jnpm-daily/ASSIGNEE_ID/pending.json 当天的 issues 键所列单号。用项目 issue-detail 复核归属和状态，按对应流程只读调查并汇报。每接手一单，用同一 Python 执行 scripts/jnpm_precheck.py ASSIGNEE_ID ack ISSUE_ID。失败或未处理的单留待重试。未经批准不改代码、不回写工单、不对外发送。

首次扫描包含全部匹配项。预检退出码 0 表示有新单，1 表示无新单，2 表示查询或本地记录异常。后两种情况均跳过唤醒。接单记录仅保存在用户主目录，退回次数变化或扫描发现离开待修复后再次进入时重新处理。Orca 手动运行会绕过 Precheck，验证筛选时直接运行脚本。
