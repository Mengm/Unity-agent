# JNPM Goal 接入与验收

只读方案和自动修复由一个本机 Claude Bot 在各自的 Orca Chat 中执行。派单、恢复与收件命令见 [JNPM Adapter](../tools/jnpm-adapter/README.md)。审批和结束条件以[宿主协议](../tools/jnpm-adapter/protocol/orca-host.md)为准。新单采用 [V2.4 B+](design/jnpm-goal-b-plus.md)，已有 V2.2、V2.3 方案和修复任务按原授权续接。

## 已验证

- 独立 Orca Claude Chat 已验证原生目标直接发送、排队发送和自动续轮。发送代码使用临时库核实了同一请求的完成状态，详见[验证记录](design/skill-first.md#orca-原生-goal-接入)。
- 离线回归覆盖模拟队列、并发占用、目标响应丢失、超时恢复、MR 回执格式、未解决结算与下一单派发。旧测试单已从本机派单记录中撤下，未更改线上工单。

## V2.4 待实测

以下场景需在授权的真实环境验证。离线模拟不能证明 Bot 实际修复、创建 MR 或完成 Unity 回归。

1. 在新 Chat 核对 Bot 身份、原生目标、`unity_goal_setter` 调用和逐项证据。仅交付一次中文结论和一次原线程回执。
2. `plan` 在原 Chat 请真人确认方案。确认后返回 `planned`，无工程改动或 MR。
3. `resolve` 缺少根因证据时不等待人工补证、不修改工程。检查 `done / unresolved`、原回合结束、回信终端回收及下一单可派。
4. `resolve` 确认缺陷时直接修复。检查原始失败路径和相邻正常路径，确保独立评审和必测均对应最终候选。候选变化后原结论失效。
5. 逐仓核对专用分支提交、推送、草稿 MR、目标分支及源提交。检查 `verified` 回执中的链接和工作区交还状态。不得自动合入、发布、部署、P4 提交或工单回写。
