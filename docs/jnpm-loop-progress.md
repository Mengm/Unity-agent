# JNPM Loop V2.1 进度与交接

**2026-12-14 · `feat/jnpm-loop` · 工程试点**

**已用真实工单跑通只读调查、方案评审、真人决策和结果归档。尚未用真实 Unity Bug 跑通修改、构建、回归、返工和验收。** 最近一单 #869130 以 `cancelled` 结束，收件器已释放工作区（`occupied: false`）。这是本地任务状态，不是 JNPM 已关闭，也不是目标发布包已验证。

## 目前怎么运行

主入口是**一个本机 Orca Claude Code Bot、一个现有 T3 工作区、一单一个独立 Chat**。Python 查单、去重、派发、收件和维护串行占用；Claude Code 主会话按 [Unity Squad](../.agents/skills/unity-squad/SKILL.md) 选择原生子代理、组织调查和评审。不需要多 Bot 群，也不创建工作树。等待决策、回执不完整或执行状态不明时，不派下一单。

| 使用场景 | 入口与边界 |
|---|---|
| Orca 工单试点 | `dispatcher.py bot once` 只调查，`bot plan` 只确认方案，`bot resolve` 才是待验证的实施入口。三者不能互相替代。 |
| Headless 备用 | 不带 `bot` 的 `once/resolve/resume` 走独立 CLI，按主 Session UUID 恢复。批准由本机交互终端核实；这不是 Orca 聊天审批。 |
| 手动工程任务 | 在仓库根目录使用 `/unity-squad`，不需要启动派单程序。`/jnpm-loop` 是 Headless 任务管理入口。 |

早期设计中的“等待时释放调度槽”针对 Headless。**Orca 试点以严格串行为准**：保留占用直到原 Chat 结束、机器回执与聊天报告匹配、回信终端已回收并且结算落库。不要同时运行其他调度系统操作同一工程。

## 实际验证记录

| 样本 | 已观察到的结果 | 没有证明的事 |
|---|---|---|
| #867046 · 角色组件初始化闪退 | Headless 会话调用崩溃专家和独立评审；查到本地监听组件的添加点受 `UNITY_EDITOR` 限制，组件未定义自有 `Awake`。以 `missing_evidence` 交付。 | 没有事故构建、原始转储和完整日志，不能从本地路径认定根因。 |
| Orca 分页演练 | 原生子代理分析、复核，真人在原 Chat 确认 v1。机器回执返回 2 页。 | 首次演练聊天显示 `NO_REPLY`，当时仍需手动收件，不能据此声称双通道已通过。 |
| #869130 · 批量 GPU 蒙皮超时 | 从已停止的 Headless `needs_input` 显式交接到 Orca，保留工单键和轮次。Bot 查到历史 MR !2772（`0fbd188026`），经独立复核后提出限定防护与诊断方案。真人表示已处理，终止本轮。修订后的收件器收到 `cancelled`，核对原 Chat 中文报告并自动释放占用。 | 未修改引擎、未构建、未复现、未回写或关闭 JNPM。发现分支已有防护不等于发布包已包含，也不能解释异常输入来源。 |

#869130 的旧 Headless 会话和新 Orca Chat 是**显式换宿主**，不是同一个底层会话。旧记录保留，执行权不并存。不要为演示修复而重新派发该单。

## 试点中修过的问题

- **工具权限与业务审批混淆。** 新 Chat 默认权限取自 Bot 设置，不一定继承上一张单。`needs_tool_permission` 是访问请求；`needs_approval` 是对指定方案版本的真人决定。工具获准、评审通过或普通消息都不能替代业务批准。新机器需核对 [Bot 身份模板](../bots/claude/unity_coordinator.md)中的原生只读调查例外，避免与宿主默认 Worker 规则冲突。
- **旧阻塞回执误触发退出。** 原聊天解除阻塞后，以 `bot wait` 接回原单，按消息 ID 区分先前阻塞和新阻塞。`awaiting_update` 表示等新事件，不表示已经批准。
- **机器收件成功但用户看不到结论。** 终态回执之外，原 Chat 还要有匹配单号、版号、摘要、证据和下一步的助手正文。缺失时保留 `needs_report`，只补正文，不重发终态。见[单聊天协议](../.agents/skills/unity-squad/references/orca-host.md)。
- **运行中断。** 原始 handoff 在发件记录中；只查终端收件箱不足以确认是否已投递。交接身份或记录不全时先对账，不删库、不换键重发。

## 如何接手

在 Unity-agent 根目录使用 PowerShell。设置 `JNPM_ORCA_BOT` 为实际 Bot 名称；先检查状态，不要直接启动新任务。

```powershell
$d = 'tools/jnpm-adapter/dispatcher.py'
$env:JNPM_ORCA_BOT = 'claudeCode'  # 换成当前机器的实际 Bot 名称
python -B -X utf8 $d bot check
python -B -X utf8 $d bot status
```

- `occupied: true`：在该 Bot 的对应工单 Chat 查看待办。仅在原收件进程已退出时运行 `python -B -X utf8 $d bot wait`。不要再启动一个收件器。
- `occupied: false`：没有在途单。`bot run --limit N` 冻结本次只读清单；`bot serve --limit N` 前台等待新单，达到限额退出。二者都不是后台安装服务。
- 提示 `needs_approval` 时在原 Chat 的真人问题中决定。`plan` 的确认不授予实施权限。Python 核对回执来源和版本，但不能独立认证用户身份；上线前仍需在实际宿主验证权限边界。

详细配置和恢复步骤见 [Adapter 使用说明](../tools/jnpm-adapter/README.md)。工作区、账号库、会话原文和运行报告保留在本机，仓库只提供模板、协议、代码和测试。

## 下一次验收：选择确实需要改代码的 Bug

选一张基线明确、可安全复现、有正常对照且不需要换工作区的低风险单。优先验证以下五项，而非扩大派单数量：

1. **先查是否已修复。** 对照工单版本、现有提交和运行产物。确认仍有缺陷，定义原始失败路径和相邻正常路径。
2. **验证批准边界。** 先由独立评审检查方案；明确修改范围、环境、回退和必测。用户批准前无工程写入。修订后旧版批准不得复用。
3. **执行与返工。** 在现有工作区保留用户改动，完成构建、自测。用可控的失败验证能否回到原作者处理；候选变化后旧结论作废。
4. **同一候选验收。** 独立评审与测试都能核对实际差异、生成资源、构建及加载版本。必测未执行、路径未命中、运行旧包均不能通过。隔离样例和模拟回执不能替代真实项目回归。
5. **验证交付。** 在原 Chat 展示结果，程序核对机器回执并释放工作区。提交、推送、MR、发布和工单回写另行授权。

## 本地回归

```powershell
python -B -X utf8 -m unittest discover -s tools/jnpm-adapter/tests
python -B -X utf8 -m unittest discover -s scripts
python -B -X utf8 scripts/generate_agents.py --check
```

2026-12-14 提交前回归：适配器 124 项、仓库脚本 25 项，全部通过；角色与技能路径生成检查通过。测试包含模拟队列、隔离 Git 和本地 MCP 子进程、候选证据、超时恢复、审批版本、串行并发及双通道验收。设计背景见[单会话方案](design/jnpm-single-session.md)与[工程闭环总方案](design/unity-loop-engineering.md)；两份提案中的未来能力不等同于本次交付。
