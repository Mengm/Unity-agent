# JNPM 单工单执行

## V2.1：单工作区、单 Claude Bot、每单独立 Chat

本机已有 T3 三仓入口需在 Orca 登记。用 Orca 的 **Bots → 新建 Bot** 创建 **Unity工程协调官**，运行位置选这台电脑，Agent 选 **Claude Code**，使用现有 T3 工作区，身份复制[单 Bot 模板](../../bots/claude/unity_coordinator.md)正文。只用一个 Bot，不建群，不修改旧协调官。可用 `--bot <名称>` 或 `JNPM_ORCA_BOT` 指定已有同用途 Claude Bot，例如 `$env:JNPM_ORCA_BOT = 'claudeCode'`；未设置时 `collect` 复用在途单保存的名称和 ID。启动后不要更换 Bot。工具权限和用户问答由 Orca 宿主管理，不能复用 Headless 会话的授权。**新工单的启动模式看 Bot 设置 → 智能体 → 权限，不是上一张工单的聊天权限。** 已打开的支线 Chat 需单独核对。变更若提示下一条消息生效，不会追溯处理旧提示。不要将工具权限视为业务审批。复用已有 Bot 时核对其 SOUL.md 中的原生只读调查职责，避免宿主默认要求 Orca Worker 而本流程禁止 Worker 的冲突。解除阻塞后在原 Chat 续办，再以 `bot wait` 接回收件，不重新派发。

```powershell
$d = 'tools/jnpm-adapter/dispatcher.py'
python -B -X utf8 $d bot check                 # 只核对本机 Bot 和已有工作区
python -B -X utf8 $d bot demo                  # 虚构题，不读取真实工单，不写工程
python -B -X utf8 $d bot status                # 上次本地记录，occupied 表示仍占用
python -B -X utf8 $d bot wait                  # 进程意外退出后，仅接续原单收件，绝不重发
python -B -X utf8 $d bot collect               # 兼容入口：仅对账一次；不要和运行中的收件进程并用
```

**审批人在 Orca → Bots → 选定的 Claude Bot → 对应单号的独立 Chat 中操作。** `needs_tool_permission`（如 `Allow Read?`）是工具访问权限，核对目标后仅按需允许，不是业务批准。`needs_approval` 才是方案待批。两种状态都不会释放工作区。 对照本版方案、授权范围、风险和必测用例，在原生真人问答里明确批准该版、要求修订、继续调查或拒绝。仅有普通聊天、其他 Bot 回复或 gate-resolve 不算授权。没有可核对的真人问答时不允许实施。不要在 Home Chat 或另一个工单下批准。`bot collect` 只收件，不代签、不触发修改；与下节 Headless 的 `approve` 不是同一个入口。若原会话没有真人问答或原生 Agent 能力，演练不通过，不应上线。

完成演练且核实目标宿主真实权限后，以下命令才用于真实任务：

```powershell
python -B -X utf8 $d bot once --issue <ID>     # 新建只读调查 Chat，省略单号取队首
python -B -X utf8 $d bot run --limit 3         # 冻结最多三单串行只读，逐单等双通道交付
python -B -X utf8 $d bot serve --limit 3 --interval 300  # 空闲时等新单，最多自动派三次，只读
python -B -X utf8 $d bot plan --issue <ID>     # 真实只读方案验证，批准也不实施
python -B -X utf8 $d bot resolve --issue <ID>  # 解决目标，先只读再等原聊天真人批准
```

所有派单命令默认在当前进程自动等待专用回信终端（`--peek --wait`，不消费 Bot 消息），并在状态变化时向 stderr 输出进度。`bot status` 从另一个终端查看，不干预收件。审批和权限等待期间仍保留该单；每单默认等 1800 秒，可用 `--timeout` 调整。超时退出 3，原 Chat 不取消，槽位不释放；用 `bot wait` 续收原单，不重派。`blocked` 停止并保留现场。`run` 只在每单正常结算后派发清单下一项；`serve` 每次重新取队首，限额耗尽退出。等待进程中断后不会自动补派其余工单。

**双通道交付**：Bot 先回复机器终态，再在原聊天给出含单号、版号、结论、证据、下一步及同一摘要的中文最终正文。收件器从实际聊天记录核对，不把 `NO_REPLY`、工具结果或用户消息算作报告。`needs_report` 时只在原 Chat 请 Bot 补发中文正文，禁止重发终态；核验后归档 `report`，回收专用终端并释放槽位。

`bot plan --issue <ID> --from-attempt <原执行标识>` 是显式迁移：仅允许当前账号及同一工作区、最新已停止的 Headless `needs_input` 轮次。保留原任务键、历史记录和代次，原执行权移交给新 Orca Chat；不继承批准，不能切换到 `resolve`。`planned` 仅表示真人确认了方案，不能当作 Bug 修复。

**等待审批、待补材料、状态不明、回执不全或终端未回收都占住唯一槽位**。不要在旧系统、其他账号或其他机器并行启动同一工程。实际 JNPM 任务使用 V2 账号库；另在同一状态目录的 `orca-host.sqlite` 存本机单通道、Bot ID、原消息及 Chat ID 和脱敏回执。原 Headless 任务不自动换宿主，尤其不要为旧单复建会话。`--worktree path:...` 只是 Orca 选择已有工作区的 CLI 语法，不创建、切换或删除任何 Git 工作树。

[单聊天协议](../../.agents/skills/unity-squad/references/orca-host.md)规定了问答与回执格式。Orca Chat ID 是宿主定位符，不冒充底层 Claude UUID。Python 核实消息线程、Bot 身份、方案版本和终态，不能通过外部 CLI 独立认证真人，`verified` 是 Bot 报告而不是发放权限的信号，不会自动关闭工单。若投递不明，保留原聊天和专用回信终端，只对账、不要重发或删库。没有建立回信地址、原消息丢失或无法确认参与者已停止时需人工核实。

<a id="claude-loop"></a>

## V2：Python 派单，一个任务一个 Claude Code 主会话

[设计与验收条件](../../docs/design/jnpm-single-session.md) · [主会话规则](../../.agents/skills/unity-squad/SKILL.md) · [回执协议](../../.agents/skills/unity-squad/references/session.md)。Python 不循环启动专家、不替开发决定修改方案。主会话使用原生 Subagent，按证据补查、评审、在批准范围内实施和返工。旧入口及历史报告见下文。

依赖 Python 3.11+、PyYAML、MCP Python SDK 1.x（本机验证 1.27.1）、已登录且支持受限运行和显式角色的 Claude Code CLI。`JNPM_LOOP_WORKSPACE` 指向三仓入口的绝对路径；未设置沿用 `~/orca/jnpm-adapter/workspace.json`，再回落仓库内 `T3-FullStack`。需项目 `issue-detail` 及 `jnpm-cli`。不需要 Orca Bot。命令在 Unity-agent 根目录执行；派单会消耗模型额度，请先确认允许在所选客户端处理该单和项目源码。

```powershell
$d = 'tools/jnpm-adapter/dispatcher.py'
python -B -X utf8 $d scan                         # 预览，不启动模型
python -B -X utf8 $d status --issue <ID>          # 查询本账号，含 session、attempt 和报告路径
python -B -X utf8 $d once --issue <ID>            # 只读调查一单；省略单号取队首
python -B -X utf8 $d run --limit 3                # 冻结最多三单，串行独立调查
python -B -X utf8 $d serve --limit 3 --interval 300  # 前台等待新单；最多派三次，非系统服务
```

**同一轮次只选一个目标**：`once` 仅调查；要修复请从 `resolve` 开始，不要先运行 `once` 消耗该轮次。V1 已完成的外部只读调查（例如 #869130）不会自动转为 V2 解决任务。只有原账号、工作区、当前工单轮次和已结算的原会话都匹配，才可一次性使用 `resume --from-investigation --issue <ID> --session <原UUID>` 转入解决目标，首轮强制只读，保留原报告。后续去掉 `--from-investigation`。恢复仍需本机原始会话可用；不得通过换库或假造退回次数重派。`run` 不换单，清单失效即停。`serve` 空闲只查询，不启动模型；执行中不抢占。遇到不确定状态先对账。批量和等待模式只读，不会批量修改工程。不自动在服务器接单、提交、回写或关闭工单。

### 解决一张 Bug

```powershell
# 首轮只读。无 scope 时可先收集证据，之后通过原会话补充 scope。
python -B -X utf8 $d resolve --issue <ID> --scope scope.json --evidence notes.md
# 收到 needs_input 后，补充脱敏材料，仍为只读。不得新开另一主会话。
python -B -X utf8 $d resume --issue <ID> --session <UUID> --scope scope.json --evidence notes.md
```

### 审批人在哪里操作？

在运行 Dispatcher 的同一台机器、相同 Windows 用户和 JNPM 账号下，打开 **独立 PowerShell 或 VS Code 集成终端**，进入 Unity-agent 根目录。不是在 JNPM 页面、工单评论或机器人聊天中点击批准。

```powershell
$d = 'tools/jnpm-adapter/dispatcher.py'
python -B -X utf8 $d approvals                           # 当前可审批的工单，不启动模型
python -B -X utf8 $d status --issue <ID>                # 状态、方案报告路径及下一步
python -B -X utf8 $d approve --issue <ID> --scope scope.json --evidence notes.md
```

最后一条使用出方案时相同的范围与证据文件（未提供证据时省略 `--evidence`），自动定位原会话。终端先展示本版方案、分支和基线、可修改文件、必测项、脚本路径与哈希。人工审查后，**仅输入终端当次显示的完整确认短语才会立刻续办实施**，其他输入取消并保留待批状态。不要把短语发到聊天。旧 `resume --approve` 同样需要交互确认。通过管道或重定向输入不能批准。此确认基于本机操作者的信任，不提供独立的审批人身份认证或远程审批。

`needs_input` 表示还缺材料，不能批准。先用上面的只读 `resume` 补齐；不得在此阶段直接传 `--approve`。若方案内容、范围、脚本、工单或基线有变化，系统拒绝旧批准，需重新出方案。

`--evidence` 可省略。只传操作者核对过的 UTF-8 摘录（上限 32,000 字符），不要传凭据或整份日志。默认查询工单正文和第一页评论，有限脱敏，不下载附件、不自动登录飞书。通过只读工具查两仓本地 Git 历史与提交差异。缺少关联文档时由操作者补充材料，不扩大网络权限。

`scope.json` 由操作者提供，示例如下。单个独立、干净的 `fix/` 或 `bugfix/` 分支，仓库名为 `jnunity` 或 `jnunity-packages`。如果调查时原检出不适合直接修改，保持原三仓工作区不变，在清单中添加 `"worktree": "D:/worktrees/fix-ticket"` 指向同一 Git 仓库已登记的独立 worktree 的绝对路径。该路径与分支、基线一起绑定审批，不能用它切换到其他仓库。允许跨多个已跟踪源文件，不支持任意 Shell、P4 写入、跨仓写入或自行提交。`products` 与 `generator` 仅在需要重建已跟踪的 ZIP 资源时成对加入。

```json
{
  "repo": "jnunity",
  "files": ["Runtime/Resources/Assets/DefaultResources/Internal-Skinning-Util.cginc", "Runtime/Resources/Assets/DefaultResources/Internal-Skinning.compute", "Runtime/Resources/Assets/DefaultResources/Internal-Skinning-Batch.compute"],
  "required": ["shader_compile", "weight_bounds", "normal_cases"],
  "verifier": "D:/approved-tools/verify.py",
  "products": ["Runtime/Resources/builds.zip"],
  "generator": "D:/approved-tools/build_resources.py"
}
```

路径仅示意，**没有内置真实项目的构建与回归脚本**。操作者必须先审查仓库外的可信 Python 脚本、构建环境和实际用例。它们以操作者权限执行，不是沙箱；不要使用附件、未审查的模型输出或允许任意指令的脚本。外部程序使用 `python -I -B -X utf8 <绝对脚本路径> <候选ID>`，cwd 为获准仓库。生成器只能重建指定资源，输出其他非忽略文件会阻塞；生成结束后重新获取 ID。验证器必须核对实际运行版本，退出 0 时 stdout 仅含 JSON，例如：

```json
{"candidate":"<当前ID>","build":"<实际加载产物标识>","checks":{"shader_compile":"PASS","weight_bounds":"PASS","normal_cases":"PASS"},"evidence":"触发条件、实际观察值与证据引用"}
```

`FAIL/BLOCKED/NOT_RUN/INCONCLUSIVE` 均不通过。测试框架根据问题决定采用实际回归、离线对照或契约测试，不能只回显候选 ID。核对结果时要求实际候选、生成资源、构建、独立评审和测试回执一致。校验能拒绝错版本、缺字段或缺少工具执行的结果，不能替代对真实技术证据的判断。

### 恢复与边界

- 同一账号的旧交互队列和 V2 共用 `~/.unity-agent/jnpm-loop/` 下的 SQLite；V2 的 `sessions/<任务键>/<attempt>/report.md` 由宿主写入。暂停释放执行槽，但保留原 Session；新材料续办不隐含授权。审批摘要绑定本轮方案、任务、工单摘录、材料、基线、文件、生成器与验证器，变更后须重新评审。一个批准只用于本次启动。退出码 3 表示单次派单待输入或批准，2 表示明确阻塞、失败或撤出，1 表示程序异常。
- 超时、权限异常、主进程未正常退出、回执不合格时不重发。`running` 不代表原进程一定存活。必须先确认旧进程、子任务和验证器已停止并核查现场，才可在 `resume` 中附 `--stopped-attempt <原attempt>` 对账续办，仍使用原 UUID 且只读。会话丢失或权限切换失败时转人工处理，不新开会话冒充恢复。已存在未结算旧批次时先走原协议。
- 失败保留工作区现场。改动后意外中断时先只读核实，不自动重放编辑、清理或回滚；若要重新进入获准实施，需准备干净基线并重新核准。`--timeout` 默认及上限为单次 CLI 1800 秒，单个外部生成或验证脚本限时 900 秒。
- 离线回归：`python -B -X utf8 -m unittest discover -s tools/jnpm-adapter/tests`。测试在隔离仓库使用模拟模型、模拟 JNPM、真实本地 Git 与 MCP 子进程。真实 Claude 续办、实际项目验证与正式交付另行验收。

## V1 兼容入口（不用于新任务）

历史只读批次仍用 `claude.py status/report/resume`，旧外部单单入口改名 `dispatcher.py legacy-once`，原 `--stopped-session` 仅供旧协议人工对账。旧 `fix` 改名 `legacy-fix`，不适用于 V2 会话；不要用它绕过 V2 权限或恢复失败。下列参数仅适用于旧单文件验证器。

`once` 和 `/jnpm-loop` 仍然只读。旧 `legacy-fix` 入口可申请修改，**不要让模型自行批准**。只允许一个仍指派给当前账号的待修复 Bug、一个已跟踪的 UTF-8 源文件、一个干净的 `fix/` 或 `bugfix/` Git 分支。先在正确的工程基线上准备隔离工作区，用 `JNPM_LOOP_WORKSPACE` 指向它。不要在已有改动的检出上试跑。暂不支持 P4、跨仓或多文件写入。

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

Adapter 使用 Python 3.11+；外部 Claude Code 派单另需 PyYAML 解析本地角色。main.py dry-run 只读查询真实 JNPM，其余 main.py 命令只使用离线模拟队列。orca_sim.py 调用真实本机 Orca Bot，仅能发送内置的两道虚构算术题。once.py 是单独的真实单单入口，必须明确指定已核对的队首任务键，不回写工单。

默认使用检出目录内的 `T3-FullStack`。如果 Orca 登记的是其他目录，在 `~/orca/jnpm-adapter/workspace.json` 将 `workspace` 设为其绝对路径，例如 `{"workspace":"F:/T3-FullStack"}`。真实工单查询和新投递的提示使用同一目录，已投递任务继续使用原提示恢复。

## 真实 JNPM 待投递队列预览

在仓库根目录使用已配置项目 jnpm-cli 依赖和登录态的 Python 运行

```powershell
python -B -X utf8 tools/jnpm-adapter/main.py dry-run
python -B -X utf8 tools/jnpm-adapter/main.py dry-run --summary
```

只调用 T3-FullStack/Project-T3 下的 getCurrentUser、getIssuePriorities 和 searchIssues，查询全部版本中指派给当前账号的 T3 待修复 Bug。逐条校验项目 5029、类型 19、状态 14 和指派人。按立刻、紧急、高、普通、低、未设置排序，同级保持首次入队顺序。缺页、跨页重叠、优先级定义冲突或范围异常时停止，不输出部分队列。

dry-run 只写本机预览库，不投递、不回写、不标记接单。默认数据库为 `~/orca/jnpm-adapter/jnpm-5029-<账号ID>.sqlite`。可用 `--state <目录>` 指定预览根目录，后续必须复用同一目录。换目录相当于新建独立队列。只有默认目录可用于 once.py。预览库与 queue.sqlite、orca-sim.sqlite 分离，通用 Queue.step 不允许投递此库。

默认输出待投递项的单号、优先级、标题和退回次数。加 `--summary` 查看数据库位置、扫描版本 revision、命中 matched、新建 added、复用 reused、待投递 pendingCount，以及每单的稳定 key 和轮次 generation。连续运行时即使 added 为 0，未投递的单仍会显示在 pending 中。扫描只保存队列元数据，不存工单标题、正文、附件或登录凭据。单单模式还会保存该单的派工指令、消息标识和最终报告。

**恢复方式**。直接重跑原命令。完整快照、任务变更和扫描版本在同一 SQLite 事务中提交。查询或写入中断时保留上一次提交，下一次从第一页重新读取，避免动态分页偏移造成漏单。提交后进程即使未能输出结果，重跑也会复用原键。并发扫描的旧版本或同版本冲突不会覆盖已提交数据。优先级、标题或返回顺序改变不会新建任务。退回次数改变，或完整扫描确认离开后重新进入待修复时，才开始下一轮。

## 真实单单模式

先运行 dry-run --summary，核对当前账号和 pending 第一项。仅在已获准投递该单时，将第一项的 key 原样用于下面的命令。不要在重试时自动读取新的队首键。

```powershell
python -B -X utf8 tools/jnpm-adapter/once.py --key $approvedKey --orca $orca
```

- 首次投递前重新查询 JNPM，核对原键仍为队首，且无其他活动任务。选择失效时不替换。用数据库事务记录专用回信终端、固定指令和投递意图，只有首次成功占用的进程可发送一次 handoff。只传本单标识、核验条件和任务说明，不转发原始描述。
- Adapter 只向 Unity任务协调官发送本单目标、只读授权边界及最终回执格式。协调官先用 issue-detail 核实范围，根据自身配置选择 Engine、Bugfix、Performance、Crash 工作流，自主决定是否协作、找谁、何时复核或追加调查。范围不符时停止调查并说明原因。
- 所有子任务结束后，协调官先在本单 Orca 聊天里展示脱敏中文报告，包含单号、结论、根因状态、证据、复核意见、缺口和下一步。随后向原 handoff 回复一次 v2 JSON。聊天报告供人查看，只有机器回执参与调度。Adapter 不检查界面是否已显示报告。
- 每单只接受原 handoff 收件会话向专用终端发出的原线程 status，正文为 `FINAL-JNPM-<单号>-<key>` 加空格和一个 JSON 对象。协议 v2 示例

```json
{
  "conclusion": "两例的调用位置不同",
  "evidence": "两份日志的调用栈",
  "root_cause": "unconfirmed",
  "limitations": "缺少对应转储",
  "next_steps": "补充同次转储",
  "children_complete": true
}
```

- root_cause 可为 confirmed、unconfirmed、not_applicable。其余四个文字字段必须非空，children_complete 必须为布尔值 true。只有带原键的最终回执可以结束任务。verified 表示回执通过验证，根因状态单独保存在 result_data，不自动触发修改、重查或回写。
- 从原始 handoff 开始沿 question、handoff、dispatch 递归收集关联会话。允许零个、任意多个、嵌套、并行和复用会话，不查询 Bot 角色。最终回执后仍有新协作、会话未结束、非聊天参与者无法核验、原始消息超出最近 200 条或回执异常，均不放行。中间消息不要求特定格式。升级前已发出的旧版真实任务按原始投递指令兼容旧版文本回执，已完成的任务直接读取原凭证。
- 成功后在 single_runs 中保存消息标识、时间、参与会话及脱敏报告，标记该任务 done，回收核实身份后的专用终端，退出。其余任务不会自动投递。重复同一个键只恢复或返回原结果。如需处理另一单，须单独核对和授权。
- 等待超时（默认 1800 秒）、响应丢失或证据不全不会重发或放行其他单。保留原终端和任务键，用同一命令恢复。若进程在记录意图后、实际发送前退出，或原消息已不在最近 200 条中，需人工对账。不得通过删库或换键重试。其他独立入口不受本库互斥保护。

## 真实批量串行模式

先用默认目录运行 dry-run --summary，人工核对并保存本次获准的全部任务键，按 pending 顺序传给 batch.py。至少两项，禁止在重试时动态取新的队首。以下示例限定两单。

```powershell
python -B -X utf8 tools/jnpm-adapter/batch.py --keys $firstKey $secondKey --orca $orca
```

- 开始前核对完整队首顺序并持久化清单，首键标识批次。批次占用期间禁止其他批次或单单入口新建调查。每次只给协调官当前一张工单。
- 沿用单单模式的只读约束、原始消息核验和每单超时。前单 FINAL 验收、所有关联会话结束、凭证落库且回信终端关闭后，才重新查询并检查下一键仍为队首。按清单执行完即退出，输出含原始消息序号和时间的 JSON，不监听新单。
- 出错后使用完全相同的有序键恢复，已完成的单复用凭证。未确认投递、回执缺失、账号变化、下一单撤回或排序变化均不跳过、不补位。若原键永久失效，批次保持阻塞并需人工核对。不要删库重试。单独运行的旧 Automation 不受此数据库约束。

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

## 真实 Orca、虚构工单

需要本机 Orca 已启动并登录、主目录已注册为工作区、Unity任务协调官可用。若 orca 不在 PATH 中，将 $orca 设置为本机 Orca CLI 的完整路径。

从仓库根目录运行一次即可完成整批模拟调查。请保存 $dir 的值，以便中断后继续。

```powershell
$orca = (Get-Command orca).Source
$dir = Join-Path $env:TEMP ('orca-sim-' + [guid]::NewGuid())
$simArgs = @('-B','-X','utf8','tools/jnpm-adapter/orca_sim.py','--state',$dir,'--orca',$orca)
python @simArgs run
```

- run 自动创建专用回信终端，把地址和队列保存在 orca-sim.sqlite，初始化两题并串行处理。当前单验收后立即启动下一单。两单完成后自动 audit，成功返回 verified 并关闭本次创建的终端。进度写到标准错误，标准输出包含最终 JSON 证据和 UTC 时间线。运行期间可在另一终端用相同参数执行 status。
- 通过 orchestration check --peek --wait 阻塞等待专用终端消息，不标记已读。每次通知或等待窗口到期后对账，旧通知重复出现时退避。通知本身不触发放行。--timeout 默认每单每次运行 1800 秒，限制等待预算，已开始的 CLI 调用可能额外占用时间。超时退出不会取消 Orca 中的调查。
- 中断、超时或 CLI 报错后，用原来的 $dir 重新执行 run。不要创建新目录或手动关闭回信终端。投递前先持久化唯一关联键。dispatching / unknown 仅按原发件人、主题及题面找回已有聊天。缺少证据时保留串行位置，不自动重投。若发送前崩溃且 Orca 没有记录，须人工对账。
- 仅使用本机 CLI。模拟题也由协调官自主安排，复用 v2 回执及关联会话结束校验。conclusion 须为正确答案的整数字符串，evidence 写明理由。使用此版演练请新建模拟目录，不混用旧版算术题回执。
- `python @simArgs audit` 可再次只读复查原始消息。若需使用已有专用终端，可额外传 --sender term_…，Adapter 不关闭外部提供的终端。保留 init 和 step 供单步调试。run 是一次启动后自动处理当前批次的前台命令，不安装定时器或系统服务。
- 此入口不接受工单号、外部快照、任意提示词或真实队列。正常 Bot 所在运行环境和账号权限仍然有效，题面只允许本机消息。不要将真实 JNPM 工作流指向此演练入口。

## 注入式接口测试

connectors.py 提供可注入的 search_issues 和 OrcaBot。preview.py 只使用查询接口。以下为注入式测试协议，once.py 直接核验 Orca 原生消息。

OrcaBot 的 call 接收 CLI 参数列表，一次只向 Unity任务协调官提交一个只读 handoff，关联键写入主题。lookup(key) 由可信的回执提供者实现，未知时返回 None。返回值应为同一时点的累计证据，例如

```json
{
  "key": "与投递键一致",
  "issue": 99000002,
  "chat": "fixture-chat",
  "report": "模拟调查报告",
  "final": true,
  "published": true,
  "children_complete": true,
  "children": ["done", "done"]
}
```

仅在可信来源确认最终报告非空且已发布、子任务清单完整且全部结束后放行。无子任务时 children 为 []。不得把聊天文本、接单确认、单轮结束或 Automation completed 转换成这些证明。真实回执应核对原始请求、聊天身份、所有子任务和发布记录。

超时、回执丢失、状态冲突或未确认结束时保留当前任务，禁止自动重投或跳过。恢复只查原键。真实投递前崩溃且无可信凭证时需人工对账。此策略优先防重，不能保证外部服务异常时自动完成。上线前还需要用隔离的测试 Bot 验证真实回执，并确保旧的批量入口不会同时调度。此工具不会更改现有 Automation。
