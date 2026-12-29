# JNPM 工单调度

## V2.4 单工作区、单 Claude Bot、每单独立 Chat

在运行 Bot 的同一 Windows 用户和 Claude 配置下，先按下文设置 Bot 名称。从 Unity-agent 根目录运行 `.\setup.bat` 预览，再用 `.\setup.bat --apply` 安装 Claude Code 角色和 [Bot 专用双库查找入口](../orca/templates/claudecode/skills/find-local-skill/SETUP.md)，并按提示完成 [bytedcli 和飞书 CLI 登录](../../.agents/skills/README.md#cli-setup)。`.\setup.bat --check` 核对本地配置、ByteCloud CN 登录和飞书用户文档读取权限。该流程不创建 Orca Bot，也不替代 JNPM 凭据配置。`.\setup.bat --check-bot` 在下文 `bot check` 的基础上核对 Bot 专用入口、Claude 联接及两库检索，不派单。新 Chat 中还要核实 `unity_*` 角色和 `/find-local-skill` 实际可用。

本机已有 T3 三仓入口需在 Orca 登记。用 Orca 的 **Bots → 新建 Bot** 创建 **Unity工程协调官**，运行位置选这台电脑，Agent 选 **Claude Code**，使用现有 T3 工作区，身份复制[单 Bot 模板](../../bots/claude/unity_coordinator.md)正文。只用一个 Bot。可用 `--bot <名称>` 或 `JNPM_ORCA_BOT` 指定已有同用途 Claude Bot，例如 `$env:JNPM_ORCA_BOT = 'claudeCode'`；未设置时 `collect` 复用在途单保存的名称和 ID。启动后不要更换 Bot。工具权限和用户问答由 Orca 宿主管理。**新工单的启动模式看 Bot 设置 → 智能体 → 权限，不是上一张工单的聊天权限。** 已打开的支线 Chat 需单独核对。变更若提示下一条消息生效，不会追溯处理旧提示。不要将工具权限视为业务审批。复用已有 Bot 时对照[当前模板](../../bots/claude/unity_coordinator.md)同步 SOUL.md 的模式和权限范围，保留自定义设置。安装器不会替换身份。

### 派单

先在新 Chat 核对 `unity_goal_setter`、独立评审和测试角色可用。双击仓库根目录的 [jnpm-resolve.bat](../../jnpm-resolve.bat) 即可启动持续调度，等同于运行 `.\jnpm-local.cmd resolve`。保持窗口打开，按 Ctrl+C 停止调度。已有调度器运行时，重复双击只会提示并退出。每次扫描当前账号的待修复队列，按优先级和入队顺序领取一单。收到有效结束回执、核实会话结束并回收工作区后立即重新扫描。队列为空时等 300 秒再查，直到主动停止。

```powershell
$d = 'tools/jnpm-adapter/dispatcher.py'
python -B -X utf8 $d bot check                  # 核对本机 Bot 和已有工作区
python -B -X utf8 $d bot plan --issue <ID>      # 只读方案，真人确认后结束
python -B -X utf8 $d bot resolve                # 持续串行领取，空闲每 5 分钟扫描
python -B -X utf8 $d bot resolve --issue <ID>   # 只处理指定单，结算后退出
python -B -X utf8 $d bot status                 # occupied 表示仍占用
python -B -X utf8 $d bot wait                   # 收件进程退出后续接原单
python -B -X utf8 $d bot collect                # 仅对账一次，不启动目标
```

在仓库根目录也可用 `.\jnpm-local.cmd plan --issue <ID>` 或 `.\jnpm-local.cmd resolve --issue <ID>`。两条带单号的命令均只处理指定单。同一轮只选一种模式，已结算轮次不会重复派发。

- **plan** 仅调查和验证方案。独立复核后在对应 Chat 用 `AskUserQuestion` 请本人确认。等待期间占用工作区，确认后返回 `planned`，不得实施。
- **resolve** 允许按单取证、安装、启动、复现、构建和测试。新目标带 `experiment-v1`。静态结论不足时主动做基线和对照实验，按需临时插桩并构建。整包受阻要尝试最小验证。当前可达缺陷有因果证据且能验证修正时直接修复，无须还原事故唯一诱因或等待真人审批。同一候选通过独立评审和必测后，在专用 Git 分支提交、推送并创建草稿 MR。逐仓核实目标和源提交后返回 `verified` 和 `mrs` 链接列表。P4 修改只保留在本单待提交 changelist。仅涉及 P4、验收不通过或 MR 无法交付时如实记录缺口，以 `unresolved` 结束。不合入、发布、部署、提交 P4 或回写工单。

### 自主调查和原生目标

按 [B+ 单次派单流程](../../docs/design/jnpm-goal-b-plus.md)，协调官先静默核单，再将带来源的材料交给 `unity_goal_setter`。原 Chat 保留目标、调用标识、验收条件及证据。聊天只说关键发现、影响、限制和下一步。目标修订不另发原生目标、不扩大授权。制定员不可用时不得代拟，`resolve` 记录缺口并按未解决结束。

新单默认采用 Claude Code 原生 Goal。先用 handoff 建立独立 Chat 并绑定任务身份。核验 Bot、原消息与 Chat 后，派单器使用 `orca agent send` 将完整的 `/goal` 作为独立输入排入同一 Chat。

`accepted` 仅表示输入已接收。发送前持久化检查点，接受后记录请求 ID。发送结果不明时，只在原 Chat 最近 100 条记录中核对唯一且完全相同的用户输入。无法确认就保留占用并报错，不重复发送，也不切换为普通任务。`bot wait` 能续接已建 Chat 且尚未尝试发送目标的任务。`bot collect` 不启动目标。已有 V2.2、V2.3 的 `plan` 和 `resolve` 仅按原文、原授权和原回执格式续接，不追加新权限。升级前先用旧版本结算已移除模式的在途单，禁止删库或重派。

### 派发与恢复

- Python 对外只区分待派 `pending`、在途 `running`、已结算 `done`。无记录时 `bot status` 返回 `idle`。占用和派发、回收中的内部检查点用于故障恢复。方案、权限、等待材料和后台任务留在原 Chat。
- 新单每 2 秒检查本机回执表，不轮询 Orca 收件箱。旧单仍用 `--peek --wait` 等待结束，不设 1800 秒上限。可用 `--timeout 秒数` 限制每单等待，超时退出 3，原任务和占用保留。只接回原单用 `bot wait`，`bot collect` 只核对一次。
- 按 Ctrl+C 停止前台调度，不取消已发出的任务。重启 `bot resolve` 会先接回同一工作区和账号的在途修复，结算后继续取单，不能接管 `plan`。持续调度期间独占本机收件器，空闲时也拒绝第二个收件器。可随时用 `bot status` 查看工单记录。
- 持续调度时 JNPM 只读请求遇到网络错误或超时，等待 300 秒后重试。
- `resolve`、`plan` 和 `wait` 运行期间若 Orca 连接中断、调用超时或更新时可执行文件暂时消失，保留收件锁和现有任务，依次等待 2、4、8、16、32 秒，此后每 60 秒重连。默认不限次数，显式 `--timeout` 仍按原截止时间退出。日志中的 `orca_disconnected` 和 `orca_reconnected` 标记重连进度。
- 重连时重新核对 Bot、工作区、任务标记和原 Chat，按已保存的交接方式查回执。已尝试投递的 handoff 和 Goal 不重发。无法确认投递、身份变化、鉴权失败或回执异常时停止并保留现场。连接恢复不会重跑失败的模型回合。人工指定原 Chat 续办时，需保留原请求及续办请求 ID，核对同一 Chat 的续办回合成功和本单回执后才能结算。
- V2.4 `resolve` 的 `unresolved` 是有效终态。使用本地回执的修复任务每 20 秒额外核对一次 Orca 回合。若绑定的原请求或指定续办请求在同一 Chat 返回 `done / own / failure`，核实会话和后台代理已停止后，即使 Bot 来不及写回执，调度器也会记录 `source=orca_failed_turn`、请求 ID 和 `unresolved`，回收终端并继续下一单。已有 Bot 回执和工程差异保留供核查，不自动重发。断线、超时、静默、回执缺失或回合归属不明均不能单独触发结算。此规则不适用于 `plan`。
- 用户指定重查已结算的未解决单时，收件器维护者可在调度锁内刷新队列后用 `Host.requeue(loop, evidence)` 一次提交整批。映射以原交接标记为键，值为经过核验的本单 Minidump 清单（本机路径、事件 ID、时间、SHA256），没有本地转储时传空列表。仅对当前账号仍在队列的原轮次增加一轮，保持原优先级与退回次数。重复提交同一标记会回滚整批。下一轮独立绑定 Chat，原报告保留。重查时只读核对既有的本单候选分支。不要把转储、鉴权链接或用户信息写入仓库。
- 全部工作结束后，协调官先给一次中文结论，再按 Goal 里的命令运行 [receipt.py](receipt.py)。脚本核对标记、Chat ID、原始消息 ID 和回执格式，将结果写入本机 `orca-host.sqlite` 的 `receipts` 表，事务提交后返回 `receipt_id`。相同内容可以重试，冲突内容不能覆盖。该步骤不调用 Orca。已发出的旧 Goal 继续使用原回信协议。
- 可以关闭 Chat 标签页。新单完成绑定后即使原消息、收件箱或专用终端已被清理，仍可从本机恢复。收件器核实 Bot、工作区、原 Chat 和回合结束后释放占用。历史为空时可凭原请求在同一 Chat 的独立成功回合核实。若 Orca 明确报告请求记录已过期，则要求本地回执和原会话结束状态同时存在。缺少结束证据、回合仍在运行或出现身份冲突时，不会仅凭回执派出下一单。

**方案等待确认、状态不明、回执不全或终端未回收都占住唯一槽位**。不要在旧系统、其他账号或其他机器并行启动同一工程。实际 JNPM 任务使用 `~/.unity-agent/jnpm-loop/` 下的账号库；另在同一目录的 `orca-host.sqlite` 存本机单通道、Bot ID、原消息及 Chat ID 和脱敏回执。已绑定会话的历史任务不重新派发，也不能由新 Chat 接管。`--worktree path:...` 只是 Orca 选择已有工作区的 CLI 语法，不创建、切换或删除任何 Git 工作树。

[单聊天协议](protocol/orca-host.md)规定了问答与回执格式。Orca Chat ID 是宿主定位符，不冒充底层 Claude UUID。Python 核实消息线程和 Bot 身份。新 `resolve` 的 `verified` 和 `unresolved` 回执必须带 `investigation`。实测填写假设、执行、结果和记录入口，成功交付另附回归结果。无法实验时列出尝试、阻塞和替代路径，确认已覆盖、不适用或用户终止时列出相应依据。格式错误在写入前拒绝，可补齐重试。旧任务按已保存的 Goal 验证。派单器校验字段和链接格式，证据真实性、MR 实际指向及验收由协调官核实，不自动关闭工单。若投递不明，保留原聊天和专用回信终端，只对账、不要重发或删库。首次绑定前原消息丢失、旧单无法回信或无法确认参与者已停止时需人工核实。

工作区按 `JNPM_LOOP_WORKSPACE`（绝对路径）、`~/orca/jnpm-adapter/workspace.json`、仓库内 `T3-FullStack` 的顺序选取。派单器和 Bot 统一使用 [共享 JNPM CLI 与字段规则](../../.agents/skills/jnpm-cli/SKILL.md)，启动和核单均不依赖项目的工单技能。独立日志和资源清单直接用 [ADP](../../.agents/skills/adp-issue-analysis/SKILL.md) 按文件名获取。仅预览同一账号库的待派清单可运行 `python -B -X utf8 tools/jnpm-adapter/claude.py scan`，不会启动 Bot。

离线回归：`python -B -X utf8 -m unittest discover -s tools/jnpm-adapter/tests`。测试使用模拟 JNPM 和 Orca，不替代真实 Unity 工程验收。

## 真实 JNPM 待投递队列预览

在仓库根目录用同一个 Python 3.11+ 安装依赖、检查当前 Windows 用户的加密凭据并预览。缺少凭据时按[凭据说明](../../.agents/skills/jnpm-cli/references/credentials.md)配置。

```powershell
python -m pip install -r .agents/skills/jnpm-cli/requirements.txt
python -B -X utf8 .agents/skills/jnpm-cli/scripts/jnpm.py credentials status
python -B -X utf8 tools/jnpm-adapter/main.py dry-run
python -B -X utf8 tools/jnpm-adapter/main.py dry-run --summary
```

预览只调用仓库 CLI 的 getCurrentUser、getIssuePriorities 和 searchIssues，查询全部版本中指派给当前账号的 T3 待修复 Bug。逐条校验项目 5029、类型 19、状态 14 和指派人。按立刻、紧急、高、普通、低、未设置排序，同级保持首次入队顺序。缺页、跨页重叠、优先级定义冲突或范围异常时停止，不输出部分队列。

dry-run 只写本机预览库，不投递、不回写、不标记接单。默认数据库为 `~/orca/jnpm-adapter/jnpm-5029-<账号ID>.sqlite`。可用 `--state <目录>` 指定预览根目录，后续必须复用同一目录。换目录相当于新建独立队列。预览库独立于离线模拟库，通用 Queue.step 不允许投递此库。查看单 Bot 实际待派清单请使用 `claude.py scan`。

默认输出待投递项的单号、优先级、标题和退回次数。加 `--summary` 查看数据库位置、扫描版本 revision、命中 matched、新建 added、复用 reused、待投递 pendingCount，以及每单的稳定 key 和轮次 generation。连续运行时即使 added 为 0，未投递的单仍会显示在 pending 中。扫描只保存队列元数据，不存工单标题、正文、附件或登录凭据。

**恢复方式**。直接重跑原命令。完整快照、任务变更和扫描版本在同一 SQLite 事务中提交。查询或写入中断时保留上一次提交，下一次从第一页重新读取，避免动态分页偏移造成漏单。提交后进程即使未能输出结果，重跑也会复用原键。并发扫描的旧版本或同版本冲突不会覆盖已提交数据。优先级、标题或返回顺序改变不会新建任务。退回次数改变，或完整扫描确认离开后重新进入待修复时，才开始下一轮。

## 离线模拟队列（仅测试，不派发 Bot 工单）

```powershell
$tool = 'tools/jnpm-adapter'
$state = Join-Path $env:TEMP ('jnpm-demo-' + [guid]::NewGuid())
python -B -X utf8 "$tool/main.py" --state $state scan "$tool/sample.json"
python -B -X utf8 "$tool/main.py" --state $state step
python -B -X utf8 "$tool/main.py" --state $state status
python -B -X utf8 "$tool/main.py" --state $state run
python -B -X utf8 "$tool/main.py" --state $state scan "$tool/sample.json"
python -B -X utf8 -m unittest discover -s "$tool/tests" -v
```

首次扫描新增 3 项，首个 step 只启动 99000002。run 续办到空队列或不确定状态，再次扫描新增 0 项。status 按入库顺序显示记录，执行顺序按 priority 升序，同优先级按入库顺序。step 只前进一步。退出码 0 表示命令成功，2 表示阻塞或输入错误。

**恢复时复用原来的 $state**，不要重新生成目录。queue.sqlite 保存工单、投递键、聊天标识、完成报告和 events 状态时间戳（UTC）。mock.sqlite 独立保存模拟聊天。保留两个文件，不要手工改库。同一个队列的所有进程须共用同一个本机数据库。不同目录或独立主机之间没有互斥。

## 快照和任务身份

- sample.json 使用虚构单号。每次输入是一位负责人在项目 5029 中全部待修复 Bug 的完整快照，类型 19、状态 14。priority 使用归一化数字，越小越优先。revision 是采集端递增的快照序号，重放同一快照使用原序号。
- 相同单号、相同退回次数、连续在列时仅更新优先级。退回次数改变，或完整扫描发现离开后再次进入时，创建下一轮。不同版本号或日期本身不触发重建。离开的排队项撤回，执行中项仍持有串行位置。
- 拒绝过期、缺页、归属不符、同版本冲突的输入。空的完整快照会撤回全部排队项。增量清单缺少完整范围，不能当作全量快照。
- BEGIN IMMEDIATE 和部分唯一索引共同约束最多一项执行中。先持久化 dispatching 和关联键，再交给 Bot。模拟端按同一键原子取回或创建聊天，允许投递前后进程崩溃后恢复。
