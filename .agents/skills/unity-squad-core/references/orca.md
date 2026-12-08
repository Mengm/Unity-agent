# 通过 Orca 派工

沿用各队建单和项目匹配规则，先执行当前阶段的本地检查。派工前确认实际工作的目录已注册到本机 Orca，执行端已登录，并能读取该项目。用 `orca status --environment local --json` 检查连接。可用 `ORCA_CLI_COMMAND` 指定 Orca 可执行文件路径。命令位于公共调度器 `squad.py`。

## 角色 Bot 与正式评审

- 四队默认串行。默认任务目录在部署后按相同工作区的建单顺序执行，前一单 finish 后才轮到下一单。子任务跟随父单，等待批准或 blocked 不自动跳过。迁移前旧单和自定义 --base 的独立试验不加入此队列。Bot 和 Worker 的目标权限均为 Full Access。只读任务仍只读，保持用户批准和版本管理授权边界。
- 用仓库的 `scripts/setup_orca.py` 先 plan 再 apply，verify 复查。部署清单存放于四队数据目录的 orca-bots.json，主机和角色 ID 只保存在本机。按 bot-drafts 中的版本化草稿合并职责，保留已有个性与记忆。部署不自动修改原生 Group 或权限。
- `orca-start` 默认采用 `execution-host`。角色 Bot 在原主机分析范围并返回 `ready` 或 `blocked`。执行机重新核对本地阶段、任务文件、Bot 和三仓绑定，仅用本地参数启动 Worker。Bot 意见保存在 `bot_summary`，不能授权写入或改变命令。清单列为缺失的角色仍用本地 Worker。超时后用相同参数重试 `orca-start`，复用请求。已绑定 Bot 不可达、绑定发生变化或回执不明时停止，禁止双派。
- 新 Worker 使用执行机的 Orca 权限。确保本机默认值、对应 Agent 和已有协调会话均允许 Full Access。远端聊天直接跨机启动在 1.4.297 会得到 ask。仅兼容旧任务或显式在 plan 时指定 `--worker-placement bot-direct` 才走原路径。已有会话不会因配置更新自动提权，续办仍核对原作者。
- `orca-read` 只观察派工。pending、awaiting_bot、unconfirmed 都不代表完成。confirmed 仅表示身份匹配，核对 Worker 终态、回执和证据后再登记。对 bot-local 任务，用 `orca-feedback` 把允许发送的报告摘要交回同一角色聊天。它只做证据复核，不能替代正式评审或用户批准。
- 两次正式评审只接受 CodeReview工程师 Bot 本人返回的 JSON。主聊天只提交必要且允许发送到绑定主机的材料。远端无法读取执行机路径时在方案 brief 或作者说明中附可核验的源码与调用证据。评审超时按原参数重试，复用原消息。不得改用 ACP、普通聊天或其他 Worker 裁决。
- 任务完结后只沉淀复核过的专业结论、版本和证据索引。不要将临时批准、原始日志、密钥和私人对话纳入部署清单。

## 启动

主聊天把本次用户目标、可读写的目录、证据输入、停手条件和预期报告路径写入 UTF-8 brief。报告宜放在本次 run 目录。调度器从已安装角色读取完整职责，补入工作区、阶段、本地派工记录及版本，生成任务文件并交给 Orca。只读要求还需执行端的实际权限配合。

```powershell
python $sq orca-start --run $run --slot lead --root $workspace --brief $brief --agent claude
python $sq orca-read --run $run --job $key
# bot-local 成功完成后，仅发送本轮经筛选的证据
python $sq orca-feedback --run $run --job $key --report $summary
```

| `--slot` | 何时使用 |
|---|---|
| `lead` | 调查阶段，使用该队按症状选出的主责。 |
| `plan` | 目标包含方案或实现时，由架构师编写方案或答复自己的评审。 |
| `develop` | 原来的 `develop` 已放行后，按已获批方案派实现作者。崩溃专项先按原契约指定原崩溃作者。 |
| 本地 assignment ID | 运行 `assist --assign`、`vcs --assign`、`prepare-test` 或 `test` 生成的实际编号。预览不会启动队员。独立 VCS 可用 `vcs --assign` 创建本地记录。 |
| `takeover` | 原实现作者已阻塞且不能继续时，仅确认接管会话身份。按既有 `resume --takeover` 和重审范围完成登记后才能使用 `develop`。 |
| `accept` | 正式测试后，派独立会话核实候选和报告。最终验收仍执行原来的 `accept`。 |

`--agent` 只选择新的执行者。默认顺序为角色配置、小队配置、Codex。配置可选，放在四队数据目录的 `orca.json`（与 `network.json` 同级），例如：

```json
{"roles":{"unity_rendering_investigator":"claude"},"teams":{"performance":"codex"}}
```

Codex 读取角色 TOML，Claude 读取已安装的同名 Markdown；保留对应的模型、推理档和按需使用技能的说明。已有作者使用原执行端。独立桌面主聊天使用本单创建的专用 Orca 终端接收工作回报，通过 `orca-read` 检查指定队员，无需借用活跃窗口的身份。Orca 内协调者使用自己的身份。两端都应在同一项目工作区使用同一份 run。

## 回报与续办

从启动结果取 `key`。独立桌面主聊天可执行 `orca-inbox --run $run`，按消息内的 Task 和 Dispatch ID 核对完成回报；该命令不消费消息。读到 `identity_status=unconfirmed` 表示 Orca 尚未确认实际会话，稍后重复 `orca-read`。返回的 `agent_id` 用于原来的 `investigate`、`plan-review`、`code-review`、`test-result` 等命令。调度器为已确认的正式派工自动执行本地绑定。核对 worker 输出和实际报告，再以原流程登记证据、批准、测试或验收。`worker_done` 本身只说明队员结束了此次工作。

原作者完成本次任务后，可使用同一 slot、更新的 brief 和新的 `--round`（例如 `review-2`）继续。续办先发送身份核验指令。Orca 确认原会话后调度器才放行本轮任务文件；若报告 `unconfirmed`，及时调用 `orca-read` 重查。如果新建了会话，返回 `takeover_required`。确认本次工作收尾后，使用 Orca 的 `worker-release --dispatch <ID>` 释放对应队员；外部主聊天可在全部工作结束后关闭本单专用协调终端。旧的客户端作者只能在原会话继续，或在符合原流程时显式接管。仅独立调研使用 ACP。

## 异常恢复

`status --run` 可查看本单 Orca 派工记录。`orca-read` 可在桌面主聊天重开后读取回报。使用原来的 slot、round、工作区和 brief 重复启动，会复用原回执。输入或版本发生变化时先确认上一轮已结束，再派新一轮。通信中断后检查任务目录 `orca` 下的操作回执。仅当 Orca 明确未发送请求，或给出该请求的恢复 ID，才用相同参数追加 `--recover`。没有回执且无法确认副作用时，查询 Orca 的 Run、Task、Dispatch 记录，核实前保留原记录。
