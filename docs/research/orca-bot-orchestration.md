# Unity 四队的 Orca Bot + Orchestration 混合协作方案

方案 B · 四队保留 Skill 和阶段控制。角色 Bot 分析任务并复核结果，执行机负责启动 Worker，CodeReview工程师 Bot 直接负责两次正式评审。独立调研保留 ACP。

## 四队共同约定

- 所有现有和新增 Bot、所有本地及跨机 Worker 统一采用 **Full Access**。调查和验收阶段的只读范围由任务说明和流程约束。Full Access 有直接执行命令及修改文件的能力，不能提供文件系统级隔离。
- 四队共用这套固定三仓，默认按任务串行。当前任务完成或明确停止、核对在途派工后，再启动下一项。等待用户批准时保留当前任务。无需新增跨任务文件锁或独立发证服务。
- 继续保留方案评审、用户对当前版本的批准、实际 diff 评审、独立测试与验收。提交和推送另按用户授权处理。
- [跨机器部署与换机方案](orca-bot-multi-machine.md) 是四队交付范围的一部分，覆盖远程复用、独立部署、换机、核验与回退。清单中的 executionDefaults 表达部署目标，部署工具将这些字段写入本机清单，Orca 有效权限另行核验。

## 分工与调用方向

四个 Skill 保留用户入口。Group 组织成员，Bot 以专业角色对本阶段结果负责。每次派工只有一个负责 Bot。主聊天负责核对用户意图、审批和阶段转换，squad.py 保管本地任务状态。角色 Bot 仅在自己的聊天中分析阶段要求。执行机的本地协调者用冻结的任务文件启动 Worker，凭回执核验身份并取回结果。主聊天通过 orca-feedback 交回筛选后的证据，原 Bot 复核。

```text
用户 → Skill / 主聊天 → squad.py 创建或恢复本地任务
                         ↓ 分配阶段和授权范围
                 Group 中指定的角色 Bot
                         ↓ 确认范围，执行机复查本地授权
                 Orca Orchestration → Worker → 固定三仓
                         ↑ Dispatch 回执与证据
角色 Bot 汇总 → 主聊天核验 → squad.py 登记结果、判定下一步
```

## 复用已绑定的八个 Bot

[角色和分组清单](orca-bot-groups.json) 记录目标关系，由部署工具读取，运行时使用本机绑定。现有 Bot 沿用身份、记忆、后端和聊天，不覆盖 SOUL.md。前三项按可达的 3070-T3 上的名称映射，接入前核对职责。正式绑定按所属主机和唯一 ID，跨组共享同一 Bot。改名、重名、暂停或身份不符时停止派工并核实。

| 已有 Bot | 当前后端 | 对应角色 | 阶段责任 |
| --- | --- | --- | --- |
| 方案架构师 | Antigravity | unity_architect | 普通问题调查、方案设计、验收，按阶段隔离会话 |
| Unity开发工程师 | Codex | unity_developer | 获批实现、跟进原作者修改、提交实际差异供评审 |
| 崩溃分析工程师 | Antigravity | unity_crash_engineer | 保留现场、定位根因，获批后沿用原调查作者 |
| CodeReview工程师 | Antigravity | unity-reviewer | 独立完成两次正式评审，按 SHA 和聊天身份回传裁决，不转交 ACP |

已在 3070-T3 发现并绑定渲染调查员、性能分析工程师、测试工程师、版本管理工程师，后端均为 Antigravity。共七个执行角色和一个评审负责人。独立方案研究仍走原 ACP。Bot 的后端和本轮 Worker 的 Claude / Codex 选择分开，续办遵守原作者约束。

| Group | 专业成员 | 四队共享 |
| --- | --- | --- |
| Engine | 方案架构师、Unity开发工程师 | 测试工程师、版本管理工程师、CodeReview工程师 |
| Bugfix | 方案架构师、渲染调查员、Unity开发工程师 | 同上 |
| Crash | 崩溃分析工程师 | 同上 |
| Performance | 性能分析工程师、Unity开发工程师 | 同上 |

同一个 Bot 在不同组复用专业经验。每次按项目、任务和版本隔离上下文。Group 用于讨论，不广播执行指令。原生跨组配置尚待核实，流程授权始终按单一指定角色检查。

## Bugfix 的目标链路

1. **建单和分流。** 主聊天按现有 workflow.json 选择目标。普通问题交方案架构师，画面问题交渲染调查员。环境准备、摆现场和观察交测试工程师。未部署对应 Bot 时，建单时明确选择旧路径。已发出的派工须先核销，禁止超时后自动双派。
2. **调查。** 角色 Bot 读取历史线索，确定最小验证范围，由执行机向 Worker 派只读任务，按需请求协查。Bot 校验因果链、反证和版本后交回报告。主聊天登记 defect_evidence。diagnose 到此收尾。
3. **设计和审批。** fix 由方案架构师负责 minimal_fix 和 regression_cases。先完成独立 ACP 调研，再由 CodeReview工程师 Bot 本人给出正式方案结论。主聊天向用户展示确切方案并登记对该版本的明确批准。
4. **开发。** 主聊天完成 approve 和 develop 后，由执行机按 Unity开发工程师确认的范围启动一个写入 Worker，记录实际作者。修订默认续用该作者。写入期间，其他 Bot 不得在同一三仓派第二名写入者。
5. **评审和回归。** 按实际 Git/P4 差异进行CodeReview工程师 Bot 独立代码评审。执行机分别为测试工程师和方案架构师启动独立的测试与验收 Worker，核对同一候选版本。主聊天核验并 finish。提交、推送或 P4 submit 另按用户授权处理。
6. **失败和记忆。** 实现问题回原作者，方案变化回评审和批准。仅保存经核验的脱敏结论、适用版本和证据索引，历史批准不能复用。

## 已验证与下一步

方案架构师 Bot 已从 3070-T3 向 4080-baiyuan 的现有 T3-FullStack 派发 Codex Worker。初始目录、三处联接、两个 Git HEAD 和项目清单哈希与基线一致，无新增 worktree。该次会话曾要求逐条批准命令，因此只证明跨机放置和回执链路可用。

两次正式评审已用独立合成材料实测。CodeReview工程师 Bot 分别识别方案漏掉空数组边界用例、代码返回 -1 违反返回 0 的契约，两次均返回 revise。首次方案评审在等待超时后沿用原消息收取结果。测试没有替任何用户批准项目方案。

详见[派工约束与审批调研](orca-bot-dispatch-controls.md)。本机派工已核验新会话的实际权限。下一步核验同一任务跨 Bot 交接和 Bugfix 完整闭环，再验证独立部署与换机。

## 关联资料

[现行迁移记录](../orca-squad-migration.md) · [Bugfix 流程](../../.agents/skills/unity-bugfix-squad/workflow.json) · [派工代码](../../.agents/skills/unity-squad-core/scripts/orca_dispatch.py) · [三仓规则](../../T3-FullStack/AGENTS.md)
