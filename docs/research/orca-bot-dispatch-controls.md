# Orca 四队的执行权限、固定三仓与审批机制

2026-12-08 · Orca 1.4.297 · Unity-agent / orca-cli / 71a246b · [返回主方案](orca-bot-orchestration.md)

## 默认派工与实测权限

Orca 1.4.297 的 workerStart 处理来自 peer 且携带聊天来源的请求时，明确选择 ask，优先于执行端默认配置。将本机默认值重复写成 full-access 无法改变这条路径。四队默认采用 execution-host，远端只接收阶段咨询和结果复核。执行机的协调者通过本地 worker-start 启动 Worker，不带 --on。旧任务保留原派工身份。未修改 Orca 程序或内部数据库。

| 验证场景 | 新会话的 permissionMode | 结果 |
| --- | --- | --- |
| 3070-T3 角色 Bot 直接向 4080-baiyuan 派 Codex | ask | 回报命令等待确认 |
| 执行机专用协调终端启动 Codex 与 Claude | full-access | 两个新会话均已核对 |
| Bugfix → 远端架构师咨询 → 执行机 Codex | full-access | worker_done 自动送达，原 Bot 核对证据并回复 ready |
| Bugfix → 远端架构师咨询 → 执行机 Claude | full-access | 已核对权限，模型不可用，未完成 worker_done |

Claude 角色指定的 opus 和本机 Orca 模型目录返回的 gpt-6-astra[1m] 均出现模型不可用错误。未更改角色模型或供应商配置。换机时需要分别核对权限与实际推理能力。

实测使用现有 T3-FullStack 和合成材料。Bot 咨询超时后复用原请求，启动前重新核验授权。执行机默认值、Agent 覆盖和实际协调会话仍影响结果。此验证不覆盖远端 Bot 本身的权限或旧会话。

## 早期跨机直派验证

**真实跨机只读派工已经通过。** 3070-T3 上的方案架构师 Bot 通过反向配对，在 4080-baiyuan 已注册的 folder 中启动一个 Codex Worker。Dispatch 为 completed，Worker 为 succeeded。两个 Git 仓的 worktree 数量分别保持 13 和 16，Git 状态、已跟踪差异摘要、P4 opened 列表及清单哈希与验证前一致。

| 层级 | 核对结果 |
| --- | --- |
| 执行端默认配置 | 4080-baiyuan 的 Orca 1.4.297 当前 profile 中，nativeChatPermissionMode 与 agentPermissionDefault 均为 full-access，agentPermissionOverrides 为空 |
| 测试会话 | 执行时出现命令审批。会话被单独切换后记录为 full-access，从下一条消息生效。不能据此推断新会话的初始值 |
| 仍需确认 | 3070-T3 各个 Bot 自身的权限设置。另有 Codex Hook 报错，未证实与审批有关 |

第二次通过实际 Bugfix 入口复测，角色 Bot 回传了 Run、Task 和 Dispatch，调度器核对到执行端真实 Codex 会话。新 Worker 首次启动时的 permissionMode 实测为 ask，回报命令触发确认。即使本机默认值为 full-access，仍须核对跨机 Worker 的初始权限。orca-read 输出的 identity_status 只表示身份核验，execution_state 显示本机会话状态。要以实际完成回执和证据判断交付。

所有角色与 Worker 的目标是 Full Access。新建验证会话时，应在任何手动修改之前记录实际权限，与两端默认值和角色覆盖项对照。先查配置和公开设置接口，避免直接改写运行中的 Orca 内部数据库。

## 一、固定工作区怎样复用

### 一次性登记与每轮检查

本次本地快照如下。共享代码应从项目配置读取路径，并在变更时由主聊天重新核对。

| 入口 | 实际目标 | 核验结果 |
| --- | --- | --- |
| T3-FullStack | `C:\ForkFolder\Unity-agent\T3-FullStack` | 普通聚合目录。在这里执行 git rev-parse --show-toplevel 得到父仓 Unity-agent |
| jnunity | `C:\JNUnitySourceCode\jnunity` | Junction 最终目标与 Git 根一致 |
| jnunity-packages | `C:\ForkFolder\jnunity-packages-4` | Junction 最终目标与 Git 根一致 |
| Project-T3 | `C:\Perforce\Project-T3-baiyuan-dev` | 客户端 Project-T3-baiyuan-dev，流 //T3/development，p4 where 指向 client/Packages/manifest.json |

当前 shell 的默认 P4 连接失败。显式采用该项目配置的 -p、-u、-c 后，p4 info 和 p4 where 成功。不要更改全局 P4 设置。后续启动 Worker 时也要在实际执行环境复核。

本机已完成注册。以下模板用于换机，注册只做一次，后续任务只查询。禁止自动注册另一个同名目录或在聚合目录初始化 Git。

```powershell
$root = 'C:\ForkFolder\Unity-agent\T3-FullStack'
# 仅首次登记，确认没有现成的同路径项目后执行
orca repo add --environment local --kind folder --path $root --json
# 每次派工前检查 ok、worktree.path、宿主和已登记的项目及工作区 ID
orca worktree show --environment local --worktree "path:$root" --json
```

绑定成功后保留宿主、项目、工作区 ID 与规范路径。ID、路径和实际目标要同时匹配。若 Orca 将目标归到父仓或拒绝嵌套 folder，停止试点，保留原配置。禁止改用父仓、current、active 或新建 worktree 兜底。

### 兼容模式 bot-direct 的派工动作

Bot 在自己的聊天里请求已分配的阶段。受控入口从可信记录生成参数，禁止外部传入任意目录、命令、任务文件或发送者。下例展示入口内部应生成的命令，使用启动检查说明，不含实际写入任务。

```powershell
orca orchestration worker-start --environment local --run $botRun --worktree "path:$root" --agent $agent --spec-file $preflight --keep-open --json
```

- 使用该 Bot 自己绑定的 Run。只有从 Bot 自己的聊天、存在有效开放事项时才附加 `--item <n>`，关联 Item 便于跟踪。它不决定目录或授权。不要伪造 --from。
- 上例适用于 Bot 与执行端同机。跨机时保留 Bot 所在端的 Run，在 worker-start 增加 `--on <执行端配对名称>`，以执行端的绝对路径选择工作区。先核验反向配对、宿主和工作区 ID。Bot 端的 --environment local 单独使用会指向 Bot 所在电脑。详见[跨机部署](orca-bot-multi-machine.md)。
- 不传新建参数，不使用 new-child 或 new-top-level。原作者续办使用核实过的 Dispatch。

- 先按 [三仓规则](../../T3-FullStack/AGENTS.md) 解析三个 Junction 的最终目标，核对真实 Git 根、分支、基线、已有修改、P4 客户端根及文件映射。触及 UPM 或引擎验证时再核对实际包解析、构建产物和 Unity 进程路径。记录工作区快照并以摘要关联派工。
- 启动后复核实际会话、执行主机、初始 cwd 和三仓快照。核对失败立即停止。任务结束检查实际差异及原有改动。
- 四队按任务串行，同一套目录的当前任务完成或明确停止后才切换。启动回执丢失时先对账，保留同一任务的防重和恢复检查。

## 二、一个本地任务如何交给多个 Bot

默认模式下，每单只有一份执行机协调者绑定。角色 Bot 各自维护咨询聊天。不同轮次用请求 ID 区分，续办同时校验 Bot 聊天和 Worker 作者。原始任务、版本、模型及工作区只从本地记录读取。远端答复不能提供启动参数。等待超时重复同一 orca-start，禁止另建 Worker。

```text
本地任务与授权 → 指定 Bot 分析范围 → 本机复查阶段与目录
  → 执行机 Run → Task → Dispatch → Worker
  → 本机核对 worker_done → orca-feedback → 原 Bot 核对证据
```

正式评审使用 CodeReview工程师 Bot 的独立聊天。research 保留 ACP。旧 bot 路径按原始 Run 追踪，禁止覆盖协调者绑定。

## 三、如何接入审批

### 当前代码已执行的检查

1. [squad.py](../../.agents/skills/unity-squad-core/scripts/squad.py) 要求先完成 Antigravity research，再做 plan-review。保存方案原文快照及 SHA，按流程声明必测项。方案通过后进入 awaiting_user。
2. [公共契约](../../.agents/skills/unity-squad-core/references/contracts.md) 要求主聊天展示方案 SHA、范围、风险、验收点和评审结论，核实用户后续对当前版本的明确批准。approve 检查快照、阶段、Bot 评审共识、SHA 和非空回复。**脚本没有独立验证回复的发言人或同意语义。** 不能把可调用 approve 的通用 shell 权限交给 Bot 并假定已有防护。
3. develop 核验本次批准并确定实现角色。orca-start 的 develop 槽位再检查阶段、plan_sha 和实施者。现有 dispatch.lock 只保护单个 run 的状态操作。已有 authorized.json 用于原作者续办，首轮派工会直接发送完整 task.md。
4. [lifecycle.py](../../.agents/skills/unity-squad-core/scripts/lifecycle.py) 和 [candidate.py](../../.agents/skills/unity-squad-core/scripts/candidate.py) 核验批准、代码评审、方案及 diff 快照、实际候选和环境。正式测试和验收继续按真实 Worker 身份隔离。

### Full Access 下的阶段控制

1. 调查、设计、独立评审与验收仍按任务范围执行。只读要求写进任务说明。统一使用 Full Access 后，流程检查不能阻止拥有直接系统权限的进程绕开调度器。
2. 主聊天核实发起人对当前方案的明确批准后执行 approve、develop，再咨询开发 Bot 并由执行机派工。保留方案 SHA、范围、必测项、角色、轮次、实际会话及三仓快照，不增加独立授权服务。
3. 方案、范围或验收条件变化需重审重批。候选差异变化需重新代码评审和回归。测试和验收核对实际身份。异常退出要核对原 Worker 与未完成修改后再续办。

### Orca Gate 如何使用

首版建议批准前不创建开发 Worker。需要 Orca 侧展示阻塞时，可先 task-create 建立未执行的 Task，再 gate-create --task 关联问题。主聊天的批准核验完成后由对应协调者解除 Gate，使用 worker-start --task 指向原 Task，同时复核本地方案批准和任务阶段。不可另用 --spec-file 创建一项绕过原 Gate 的新任务。拒绝或过期时不启动，不能把任意 resolution 当成同意。

Gate 是协调者管理的任务阻塞状态。Bot 的 Needs you、Item 状态、聊天权限确认和用户对方案的批准含义各异。Orca 的权限模式由具体 Agent 执行，已有聊天可能沿用旧设置。尤其需要核实现有 Antigravity Bot 的实际权限和子 Worker 行为。

## 四、下一轮验证

| 场景 | 通过标准 |
| --- | --- |
| 新 Bot 聊天与新 Worker | 检查首次运行的权限值，分别验证本机和跨机、Claude 和 Codex。记录是否仍出现命令确认 |
| 目录失效或混淆同名工作区 | 停止派工，不回退到父仓或创建新 worktree |
| 方案未获批准或版本变化 | 正常调度流程不派开发任务，单独解除 Gate 不推进阶段 |
| 两项任务先后到达 | 当前任务完成或明确停止后才开始下一项，重试不重复启动 |
| 作者变化或候选变更 | 进入原有接管或重审流程，避免沿用旧验收记录 |

## 依据

- [Orca Bots](https://orca.dev/docs/bots) 说明默认代码交接、新工作区和事项管理。[Bot security](https://orca.dev/docs/bots/security) 说明身份、审批人和权限模式的边界。
- [Orchestration](https://orca.dev/docs/cli/orchestration) 说明 Run、Dispatch 和 decision gate。另核对本机 repo add、worktree show、orchestration worker-start、task-create、gate-create、gate-resolve 的帮助，以及 orca skills get orchestration --full。
