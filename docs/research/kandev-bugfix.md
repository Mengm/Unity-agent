# Kandev 用于 Unity Bugfix 小队的试点结论

2026-12-08，Windows，Kandev v0.106.0。试点已回退，本文留作后续选型参考。

**结论**　Kandev 适合团队在看板上定义流程、按阶段选择执行器，并查看任务和会话。若目标仅是让现有 Bugfix Skill 更换调研员或 Reviewer，本次试点没有证明引入 Kandev 能降低维护成本。原调度器已经掌握方案 SHA、用户批准、实际 diff 和测试放行，接入 Kandev 后还需关联两边的任务，并验证每轮回复属于当前送审版本。

## 在真实实例上验证了什么

| 验证 | 观察结果 |
|---|---|
| 导入流程和绑定角色 | 成功导入九个阶段。调查、方案评审、代码评审分别切换 Codex、Claude Code 和 Antigravity，九次设置均成功回读。 |
| 重试和人工审批 | 重复导入跳过同名流程，同一个 run 重复建卡返回同一张卡。把卡片移到等待批准后，会话数仍为零，原调度器拒绝了开发请求。 |
| 禁用反重力 | 在 Bugfix 适配代码中只允许 Codex 和 Claude Code。把调查阶段临时改成 Antigravity 后，正式 research 在创建执行会话前失败。Kandev 实例中的全局 Antigravity Profile 仍启用。 |

试点期间，适配器与公共流程共通过 54 项离线测试。没有取得 Codex 或 Claude Code 的真实模型回合，因此模型登录、权限隔离、跨进程会话恢复，以及两版 diff 的连续评审均未获端到端验证。

## 接入成本与复评条件

试点通过 HTTP 绑定本地 run 与主卡、读取阶段 Profile、创建阶段子任务。随后通过 WebSocket 的 `message.add` 发送材料，再经 HTTP 读取已完成回合。适配代码负责匹配请求 ID、会话、回合和评审结论。同一阶段复审固定原会话与 Profile。具体阶段如何放行仍由小队调度器决定。

若后续要让多个小队共用可视化流程与 Profile 配置，值得重评 Kandev。若重点是精简执行器接入，可用同一份用例与 Orca CLI 对比：在 Windows 上让 Codex 完成调研，让 Claude Code 在同一会话审两版 diff，中断一次通信后恢复，检查每个结论能否追溯到对应的请求和 diff SHA。同时验证 Reviewer 的实际只读权限。本次没有实跑 Orca。

参考资料见 [Kandev 试点版本](https://github.com/kdlbs/kandev/releases/tag/v0.106.0)、[工作流导入导出](https://github.com/kdlbs/kandev/blob/v0.106.0/docs/public/workflow-import-export.md)、[WebSocket 接口](https://github.com/kdlbs/kandev/blob/v0.106.0/docs/public/websocket-api.md)和 [Orca CLI 命令参考](https://orca.dev/docs/cli/reference)。
