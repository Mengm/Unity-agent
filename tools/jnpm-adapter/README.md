# JNPM 单工单执行

## V2.2 单工作区、单 Claude Bot、每单独立 Chat

在运行 Bot 的同一 Windows 用户和 Claude 配置下，先按下文设置 Bot 名称。从 Unity-agent 根目录运行 `.\setup.bat` 预览，再用 `.\setup.bat --apply` 安装 Claude Code 角色和 [Bot 专用双库查找入口](../orca/templates/claudecode/skills/find-local-skill/SETUP.md)，并按提示完成 [bytedcli 和飞书 CLI 登录](../../.agents/skills/README.md#cli-setup)。`.\setup.bat --check` 核对本地配置、ByteCloud CN 登录和飞书用户文档读取权限。该流程不创建 Orca Bot，也不替代 JNPM 凭据配置。`.\setup.bat --check-bot` 在下文 `bot check` 的基础上核对 Bot 专用入口、Claude 联接及两库检索，不派单。新 Chat 中还要核实 `unity_*` 角色和 `/find-local-skill` 实际可用。

本机已有 T3 三仓入口需在 Orca 登记。用 Orca 的 **Bots → 新建 Bot** 创建 **Unity工程协调官**，运行位置选这台电脑，Agent 选 **Claude Code**，使用现有 T3 工作区，身份复制[单 Bot 模板](../../bots/claude/unity_coordinator.md)正文。只用一个 Bot。可用 `--bot <名称>` 或 `JNPM_ORCA_BOT` 指定已有同用途 Claude Bot，例如 `$env:JNPM_ORCA_BOT = 'claudeCode'`；未设置时 `collect` 复用在途单保存的名称和 ID。启动后不要更换 Bot。工具权限和用户问答由 Orca 宿主管理。**新工单的启动模式看 Bot 设置 → 智能体 → 权限，不是上一张工单的聊天权限。** 已打开的支线 Chat 需单独核对。变更若提示下一条消息生效，不会追溯处理旧提示。不要将工具权限视为业务审批。复用已有 Bot 时核对其 SOUL.md 中的原生只读调查职责，避免宿主默认要求 Orca Worker 而本流程禁止 Worker 的冲突。原 Chat 处理审批、补证、返工和验收。仅在收件进程已退出时用 `bot wait` 接回原任务。

```powershell
$d = 'tools/jnpm-adapter/dispatcher.py'
python -B -X utf8 $d bot check                 # 只核对本机 Bot 和已有工作区
python -B -X utf8 $d bot demo                  # 虚构题，不读取真实工单，不写工程
python -B -X utf8 $d bot status                # 上次本地记录，occupied 表示仍占用
python -B -X utf8 $d bot wait                  # 进程意外退出后，仅续接原单，不重复发送已有目标
python -B -X utf8 $d bot collect               # 兼容入口：仅对账一次；不要和运行中的收件进程并用
```

**审批人在 Orca → Bots → 选定的 Claude Bot → 对应单号的独立 Chat 中操作。** 工具权限只允许相应访问。审批由 Chat 内的协调官核实，等待期间工作区保持占用。对照本版方案、授权范围、风险和必测用例，在原生真人问答里明确批准该版、要求修订、继续调查或拒绝。仅有普通聊天、其他 Bot 回复或 gate-resolve 不算授权。没有可核对的真人问答时不允许实施。不要在 Home Chat 或另一个工单下批准。`bot collect` 只收件，不代签、不触发修改。若原会话没有真人问答或原生 Agent 能力，演练不通过，不应上线。

完成演练且核实目标宿主真实权限后，以下命令才用于真实任务：

```powershell
python -B -X utf8 $d bot once --issue <ID>     # 新建只读调查 Chat，省略单号取队首
python -B -X utf8 $d bot run --limit 3         # 冻结最多三单串行只读，逐单等结束通知
python -B -X utf8 $d bot serve --limit 3 --interval 300  # 空闲时等新单，最多自动派三次，只读
python -B -X utf8 $d bot plan --issue <ID>     # 真实只读方案验证，批准也不实施
python -B -X utf8 $d bot resolve --issue <ID>  # 修复测试，允许取证和复现，改工程前等原聊天批准
python -B -X utf8 $d bot resolve --issue <ID> --bugfix-from-investigation <已完成调查轮次>
```

两种 `resolve` 入口均允许本单查询构建、取日志、下载同版辅助文件及包体、解压、安装、启动、复现与测试。只需查记录时用 `once`。优先在独立目录复用同版文件。修改工程前由原聊天确认具体方案，提交、发布、关闭工单各需单独批准，不自动执行。

最后一条仅用于用户明确要求把已完成的只读调查转入修复测试。轮次取上次交接的 generation，和方案版本、JNPM 退回次数分别记录。派单前重新扫描本账号待修复单，核对同一 Bot、工作区、当前轮次和已归档的 `once / investigated` 结果。原聊天和报告原样保留，新一轮独立占用槽位。重复命令、已退回或转派的单、其他终态不能复用原调查。新聊天按原件复核适用的旧证据，按需选技能并等待本版方案获批，修复后由独立评审和测试核对同一候选。

### 自主调查和原生目标

直接向当前 Agent 提供目标。单个工单的调查不要求分角色、固定调查顺序或中间评审。涉及审批、独立验证与专门演练的约定仍按原协议。四端安装与 Bot 检索入口不会替换已有的 Bot 身份，旧身份中若有强制派工指令，升级时对照[当前模板](../../bots/claude/unity_coordinator.md)保留自定义设置。

新单默认采用 Claude Code 原生 Goal，无需额外参数。`demo`、`once`、`plan`、`resolve` 和批量调查都先用 handoff 建立独立 Chat 和回执地址。核验 Bot、原消息与 Chat 后，派单器使用 `orca agent send` 将完整的 `/goal` 作为独立输入排入同一 Chat。不会在普通邮件里嵌入命令，也不会启动另一个 CLI。审批与验收仍由原协议约束。

`accepted` 仅表示输入已接收。发送前持久化检查点，接受后记录请求 ID。发送结果不明时，只在原 Chat 最近 100 条记录中核对唯一且完全相同的用户输入。无法确认就保留占用并报错，不重复发送，也不切换为普通任务。`bot wait` 能续接已建 Chat 且尚未尝试发送目标的任务。`bot collect` 不启动目标。已在途的普通交接不补发目标。

旧交接路径保留只读兼容说明。调查转修复传递来源轮次，旧 Chat 中结算后新增的材料需要通过获准的原件或摘要提供，不能将旧结论视为批准。

### 派发与恢复

- Python 对外只区分待派 `pending`、在途 `running`、已结算 `done`。无记录时 `bot status` 返回 `idle`。占用和派发、回收中的内部检查点用于故障恢复。方案、权限、等待材料和后台任务留在原 Chat。
- 默认在当前进程用 `--peek --wait` 等待结束，不设 1800 秒上限。可用 `--timeout 秒数` 限制每单等待，超时退出 3，原任务和占用保留。重启后用 `bot wait` 接回原单，`bot collect` 只核对一次。等待进程中断后不自动补派整批。不要同时启动多个收件器。
- `run`、`serve` 在上一单有效结算后派发下一单，分别按冻结清单、实时队首取单，达到限额退出。单张工单明确取消或未解决并结束也算结算。若要停止整批，须停止调度进程。暂停、等待或超时都不会派下一单。
- V2.2 在所有任务结束后先在 Chat 展示中文报告，再向原 handoff 回复一次带标记的 `{"status":"done","result":"verified","summary":"脱敏结果"}`。完整报告和审批证据留在 Chat。收件器核实绑定、结束通知和专用终端。新单还须确认原会话已结束当前回合，有请求 ID 时用 `agent wait` 核对同一 Chat 和请求的独立成功回合。专用终端回收后才归档摘要并释放工作区。单次 Turn 结束、长时间空闲或等待用户都不结算。
- 旧交接继续使用 [V2.1 协议](protocol/orca-host-v2.1.md)。历史中间消息不触发状态切换，旧终态仍需核对原 Chat 的匹配正文。缺失时只补正文，不重发回执。升级期间保留旧库及 Chat，已投递任务不切换协议。

**等待审批、待补材料、状态不明、回执不全或终端未回收都占住唯一槽位**。不要在旧系统、其他账号或其他机器并行启动同一工程。实际 JNPM 任务使用 `~/.unity-agent/jnpm-loop/` 下的账号库；另在同一目录的 `orca-host.sqlite` 存本机单通道、Bot ID、原消息及 Chat ID 和脱敏回执。已绑定会话的历史任务不重新派发，也不能由新 Chat 接管。`--worktree path:...` 只是 Orca 选择已有工作区的 CLI 语法，不创建、切换或删除任何 Git 工作树。

[单聊天协议](protocol/orca-host.md)规定了问答与回执格式。Orca Chat ID 是宿主定位符，不冒充底层 Claude UUID。Python 核实消息线程和 Bot 身份。真人决定仅由原会话核实，`verified` 只用于本地归档，不自动关闭工单。若投递不明，保留原聊天和专用回信终端，只对账、不要重发或删库。没有建立回信地址、原消息丢失或无法确认参与者已停止时需人工核实。

工作区按 `JNPM_LOOP_WORKSPACE`（绝对路径）、`~/orca/jnpm-adapter/workspace.json`、仓库内 `T3-FullStack` 的顺序选取。派单器和 Bot 统一使用 [共享 JNPM CLI 与字段规则](../../.agents/skills/jnpm-cli/SKILL.md)，启动和核单均不依赖项目的工单技能。独立日志和资源清单直接用 [ADP](../../.agents/skills/adp-issue-analysis/SKILL.md) 按文件名获取。仅预览同一账号库的待派清单可运行 `python -B -X utf8 tools/jnpm-adapter/claude.py scan`，不会启动 Bot。

离线回归：`python -B -X utf8 -m unittest discover -s tools/jnpm-adapter/tests`。测试使用模拟 JNPM 和 Orca，不替代真实 Unity 工程验收。

## V1 兼容入口（不用于新任务）

历史只读批次仍用 `claude.py status/report/resume`，旧外部单单入口改名 `dispatcher.py legacy-once`，原 `--stopped-session` 仅供旧协议人工对账。旧 `fix` 改名 `legacy-fix`，不用于 Orca 工单；不要用它绕过原 Chat 的授权或恢复流程。下列参数仅适用于旧单文件验证器。

`legacy-once` 只读。旧 `legacy-fix` 入口可申请修改，**不要让模型自行批准**。只允许一个仍指派给当前账号的待修复 Bug、一个已跟踪的 UTF-8 源文件、一个干净的 `fix/` 或 `bugfix/` Git 分支。先在正确的工程基线上准备隔离工作区，用 `JNPM_LOOP_WORKSPACE` 指向它。不要在已有改动的检出上试跑。暂不支持 P4、跨仓或多文件写入。

```powershell
# 参数为示例，须由操作者选择目标和可信的项目回归脚本。
$params = @('legacy-fix','--issue','<单号>','--repo','jnunity-packages','--file','<仓库相对路径>','--verify','<仓库外绝对路径.py>')
python -B -X utf8 tools/jnpm-adapter/dispatcher.py @params
# 阅读方案、实际候选 diff、风险、回退和用例；仅在用户明确批准这一版后执行：
python -B -X utf8 tools/jnpm-adapter/dispatcher.py @params --approve <64位摘要>
```

1. 首次调用不改工程、不执行验证器。受限开发角色生成文本替换，Python 计算实际候选；独立 Reviewer 复核因果证据、方案与 diff，最多两轮。证据不足、需要扩范围或评审未通过即停止。`needs_approval`（退出码 3）不是开工许可。摘要绑定工单轮次及摘录、检出与分支、基线、文件、候选、复核和验证脚本。摘要是版本标识，不是身份认证，用户批准由操作者核实。
2. `--verify` 必须是操作者审过的可信 Python 文件，**禁止使用工单附件、模型输出或未审查脚本**。批准同时允许执行它的构建、运行和测试动作。调度器以目标仓为工作目录运行 `python -I -B -X utf8 <脚本> before` 和 `after`。脚本要实际覆盖原始用例和相邻正常路径，核查加载版本，构建产物放仓外或忽略目录，不修改受控文件。stdout 只输出一个脱敏 JSON 对象，`source_sha256` 为目标文件原始字节 SHA-256，`build` 为实际运行的产物标识，`evidence` 记录用例、触发和实际观察（可附证据位置），`original`、`adjacent` 各为 `PASS` 或 `FAIL`。结果明确时退出 0，包括复现失败用例；环境异常则非零退出。`--timeout` 限制每次进程，不是总预算。
3. 旧版必须 `FAIL/PASS` 才应用已批准补丁；新版必须 `PASS/PASS`，实际构建不能与旧版相同。随后独立代码评审和测试角色分别核对同一候选及结果；测试角色审查证据，不自行执行命令。只有全部通过才返回 `locally_verified`。这依赖可信验证器，不等于已在生产版本确认修复。没有可信验证入口就不放行。
4. 状态在 `~/.unity-agent/jnpm-loop/repairs/<任务键>/`，方案摘要对应同名 JSON，执行目录有 `result.json` 及写入前的原始字节 `original.txt`。中断时最后阶段不代表成功。一次批准只执行一次，失败保留候选供人工核查，不自动回滚、重放、提交、推送、建 MR、回写 JNPM 或将只读队列标成已完成。项目验收失败后先核实现场，再基于干净基线重新出方案。旧进程及其子任务状态不明时禁止移除占用锁。

Adapter 使用 Python 3.11+；外部 Claude Code 派单另需 PyYAML 解析本地角色。main.py dry-run 只读查询真实 JNPM，其余 main.py 命令只使用离线模拟队列。

默认使用检出目录内的 `T3-FullStack`。如果 Orca 登记的是其他目录，在 `~/orca/jnpm-adapter/workspace.json` 将 `workspace` 设为其绝对路径，例如 `{"workspace":"F:/T3-FullStack"}`。真实工单查询和新投递的提示使用同一目录，已投递任务继续使用原提示恢复。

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

## 离线模拟队列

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
