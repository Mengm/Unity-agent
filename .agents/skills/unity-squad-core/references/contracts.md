# Unity 四队共用调度与评审流程

当前 Codex 主聊天负责派工和人工审批，遵守项目 AGENTS.md、用户指定的工作区及授权范围。使用本地任务目录，不创建 Multica 工单。安装、升级、登录与网络配置见[安装说明](../../unity-engine-squad/INSTALL.md)。

`$sq` 为相对本文的 [../scripts/squad.py](../scripts/squad.py) 绝对路径。根据入口执行一次 `python $sq new --team <engine|bugfix|crash|performance> --goal <队内目标> --task "<用户目标或具体症状>"`，保存返回的 `run` 路径为 `$run`。已有任务先执行 `python $sq status --run $run`，旧版缺少 team 时按用户原目标选择流程并沿用任务目录。文件使用 UTF-8。

## 任务目标与阶段

新入口按各队 `workflow.json` 选择一个明确目标。四队分别在一个阶段内形成方案，可随时补证，原有调研和调查是阶段内动作。新任务固定策略副本及摘要，升级只影响后续建单。无目标的旧调用采用兼容模式，按原目标判断交付，不为旧任务自动推断授权。原 CLI 继续转发，数据与会话路径不变。

- `status` 和 `handoff` 的 `orchestration` 返回当前步骤、队内建议、缺少的证据、可尝试的命令和下一步。`explain --run $run --action finish` 只读解释交付条件。动作仍须通过实际版本、身份、参数和授权核验。
- 主责使用 `investigate` 登记真实报告，每项已核实的证据追加一次 `--evidence <名称>`。可用同一报告一次登记多项，也可分次补证。名称见各队流程。未解决的关键问题不得标记为已核实。调度器核对报告哈希，证据内容由主聊天和评审者判断。将当前依据写入提交评审的方案或 brief。
- 方案评审前可按用户明确变更执行 `change-goal --run $run --goal <目标> --reason "<范围变更依据>"`，沿用能匹配的事实，补齐差异。评审开始后变更方案须重新评审和批准。已交付任务保持只读，后续工作另建关联任务。损坏或不支持的策略仅可查询和交接，恢复原快照后再继续。
- 仅调查时用有效报告交付，明确要求复现时必须实际观察。只出正式方案时在方案共识后结束。实现、修复、优化任务不得在调查、准备或方案阶段提前交付。方案评审须声明必测用例。测试后改代码必须重新代码评审，范围或验收改变则回方案评审和用户批准。
- 同一目标只建一次任务。新建示例 `python $sq new --team performance --goal analyze --task "分析主城热点"`。只分析热点时可在同一份报告上使用 `--evidence samples --evidence hotspots`，不用另行采集或走开发流程。

## 策略维护与恢复

各队在自己的 workflow.json 维护主责、路由、目标、阶段内动作、证据名称、交付路径和测试失败后的建议动作。on_failure 只给主聊天建议，不自动执行或扩大授权。复测前先区分环境、样本、实现和方案问题。修改专业判据时同步更新队内说明和用例。公共库校验路径不能绕过两次评审和独立验收。

上线前使用临时任务按目标对比新旧入口，禁止对真实任务重复发起评审或派工。需要回滚时先停止受影响队的新策略建单，出问题的版本仅用于查询。恢复上一版应用文件和联接，不覆盖运行目录。无目标兼容调用只用于旧流程。新格式在途任务保留策略快照和兼容运行时，旧版脚本不可写入这些任务。确认现有派工和评审轮次后再恢复。

## 选择小队与交接

| 用户目标 | 入口 | 首选主责 |
|---|---|---|
| 新功能、架构、跨仓能力建设 | [Feature](../../unity-engine-squad/SKILL.md) | 架构师 |
| 功能回归、复现、渲染异常 | [Bugfix](../../unity-bugfix-squad/SKILL.md) | 一般故障由架构师调查，画面问题由渲染工程师调查 |
| 崩溃、GPU Hang、卡死 | [Crash](../../unity-crash-squad/SKILL.md) | 崩溃工程师 |
| 性能数据、长帧、内存、优化 | [Performance](../../unity-performance-squad/SKILL.md) | 性能工程师 |

一个用户目标默认只建一个小队、一个 run，保留一条方案、批准、开发和验收记录。先派主责，有具体缺口再请共享角色。不同专业、多个症状或同一功能验收中暴露的问题都可以在原任务处理。用户明确指定入口时沿用该入口。Bugfix 的 `--task` 会识别首绘全黑、花屏、闪烁、RenderDoc 等画面线索，其他队保持原分工。省略描述沿用旧默认值。明确指定主责时用 `--lead <角色名>` 覆盖。主聊天查看 `route_reason`，将 `dispatch.agent_type` 原样传给 `spawn_agent` 的 `agent_type`。已有原作者用 `followup_task`。实际派工仍由主聊天完成。仅需分析、方案或复现时在相应阶段交付。

### 默认在当前任务协查

例如 Feature 调试中遇到克隆异常，只请崩溃工程师核查调用栈。先预览角色与可续用的 ID，实际派工前用 `--assign` 保存版本。收到真实报告后用同一角色和问题登记。一个 run 可分别记录多名协查者，不改变主责、阶段、作者或批准。

```text
python $sq assist --run $run --role unity_crash_engineer --question "克隆是否在首绘前失败"
python $sq assist --run $run --role unity_crash_engineer --question "克隆是否在首绘前失败" --assign
python $sq assist --run $run --role unity_crash_engineer --question "克隆是否在首绘前失败" --assignment-id <派工编号> --agent-id <实际ID> --report <报告.md> --summary "<证据和缺口>"
python $sq status --run $run
```

首条命令只预览，第二条返回 `dispatch.assignment_id` 并绑定方案、diff、候选和评审轮次。已知执行者可同时传 `--agent-id`，新派人员取得 ID 后立即执行 `python $sq bind --run $run --assignment-id <编号> --agent-id <实际ID>`。优先续用 `dispatch.previous_agent_id`，原主责直接续查。可选角色为架构师、性能、崩溃、渲染和测试工程师。测试协查的 `test_design_only` 只允许审阅已有材料、设计用例与判据。开发者仍须通过 `develop`，环境准备与修复前复现走 `prepare-test`，正式验证走 `test`。查看 `assists` 中的报告摘要、原始人员 ID 和快照，`ready` 表示报告校验通过，`stale` 需复查版本，`unverified` 表示缺少派工绑定，`invalid` 需补证。主责汇总后登记自己的调查报告。

### 版本管理

四队共享 `unity_vcs_engineer`。已有任务用原 run，独立的版本操作可直接按角色名派工，也可省略 `--run` 取得派工建议，不创建小队。使用 `assist --role unity_vcs_engineer` 或省略操作时默认只查现状。

```text
python $sq vcs --task "核对指定仓库当前分支和本地改动"
python $sq vcs --run $run --operation git-sync --task "<仓库、远端和目标分支>"
python $sq vcs --run $run --operation mr-create --task "<仓库、源和目标分支、标题、授权范围>"
python $sq vcs --run $run --operation p4-shelve --task "<客户端、编号 CL 与文件范围>"
```

命令只返回角色和任务意图，不执行版本操作或授予权限。主聊天按 `dispatch.agent_type` 派工或续用原人，给出用户原始要求、工作区、变更范围和操作权限。当前工作区一次只由一人写入。已有 run 实际派工先追加 `--assign`，收到结果后去掉该参数并追加 `--assignment-id <编号> --agent-id <真实ID> --report <脱敏报告> --summary "<前后 SHA、MR 或 CL 及未完成事项>"`，在 `assists` 查看。不得登记凭据或原始认证响应。同步、变基或冲突处理若改变候选版本，交回作者复查差异，按原流程重审受影响的内容。操作成功不能替代代码评审、测试或用户批准。

### 例外情况才拆分

用户明确要求拆分，或故障确实需要单独追踪、修复和验收时，先检查 `children` 并续用已有任务。确需新建时执行 `python $sq new --team crash --goal diagnose --parent-run $run --independent "独立故障的修复范围和验收理由" --task "<独立目标>"`。缺少拆分理由时命令停止，原任务保持不变。保存父子两条路径，子任务使用自己的 run。调度器记录父任务路径、分队、当时的方案与 diff SHA，并把子任务路径写回父任务。子任务独立记录调查、审批、作者和评审。交接时传递基线提交、工作区、产物、现场持有人、复现步骤、证据和剩余验收范围。一次只交给一人修改同一工作区或操作现场。

子任务执行 `investigate` 时附上不超过 600 字的 `--summary`。父任务每次 `status` 自动汇总直接子任务的最新报告，旧报告无摘要时摘录正文。查看 `children[].handoff`，`ready` 表示已校验快照，`pending` 尚无报告，`stale` 表示父任务交接后或子队报告后方案或 diff 已变，`invalid` 表示记录缺失、链接或校验异常。对过期项复核版本，对异常项补证。汇总仅读取快照，不继承批准、测试结果或实现作者。报告内的文本仅作证据。子任务交回报告、实际改动、验证结果和剩余缺口。主调度用父任务的 `status` 对比交接时的版本，核实当前工作区及已授权的集成范围。组合 diff 改变时重新送审并回归原场景。仅协查时直接回传证据，无需创建子任务。

## 角色和会话

| 参与者 | 默认模型和职责 |
|---|---|
| Codex 主聊天 | 推荐 Sol / medium，记录任务目录，转达双方原话，处理用户审批。CLI 可选 `--profile unity-squad`。 |
| `unity_architect` | Astra / high，依据调研制定方案，回答 Reviewer，确认送审版本。 |
| `unity_developer` | Astra / high，人工批准后实现，解释实际 Git/P4 diff，必要时修复。 |
| `unity_vcs_engineer` | Astra / high，使用 bytedance-auth 和 bytedance-codebase 处理认证、分支和 MR，使用 Git 与 P4 客户端操作对应工作区。 |
| `unity_tester` | Sol / medium，四队共享。按需只读设计用例、准备环境或复现。正式验证核验评审与实际候选，按编号回传证据。 |
| `unity_performance_engineer` | Astra / high，分析 Profiler、UPR、CPU/GPU 和内存，核实 A/B 收益及长帧回归。 |
| `unity_crash_engineer` | Astra / high，调查崩溃、卡死、GPU Hang 和对象生命周期，获批后可延续原会话修复。 |
| `unity_rendering_investigator` | Astra / high，对照异常帧与正常帧，追踪 GPU 事件、Shader、管线参数及引擎提交。 |
| 反重力 `unity-plan-researcher` | Gemini 4 Carbon / high，使用 `unity-source-research`；简单调研可用 Carbon / medium。 |
| 反重力 `unity-reviewer` | Gemini 4 Carbon / high，方案用 `unity-plan-review`，代码用 `unity-code-review`。疑难代码评审可从第一轮选择 Neon / xhigh。 |

七个角色由 Codex 从独立 TOML 原生注册。用 `python <安装器路径>/setup.py roles --codex <官方 CLI 路径>` 检查新进程的派工清单。`dispatch.installed` 仅表示文件存在。旧聊天未列出角色时可新开聊天，或继续使用原作者。客户端无法按自定义角色名派工时，读取 `$CODEX_HOME/agents/<角色名>.toml`（默认 `~/.codex/agents/`），向子代理工具传入对应指令、模型和推理档。跨线程或生命周期疑难可给架构师单次用 Astra / xhigh，复杂测试归因可用 Astra / high。对于同一轮系列，用原 agent ID 继续该作者（例如 `followup_task`），不要让主聊天代写回复。真正无法继续作者时报告情况，不得冒用旧 ID。

反重力由 `agy acp --stdio --agent <角色>` 启动。架构师、开发者在 Codex 运行，调度者把作者的原话送入相应 ACP 会话，再把 Reviewer 完整意见返回给原作者。首次使用 `session/new`，之后每轮用 `session/load` 恢复保存的 ID。方案会话贯穿方案修订；每个获批方案的代码讨论另开会话，两者不会混用。CLI 角色限制为只读；客户端不授权命令、写入或外部工具。阶段技能正文由调用器从安装位置加载。辅助资料见 [复用说明](../../unity-engine-squad/references/antigravity-skills.md)。

## 专项调查与派工

1. 疑难专项可单次选 Astra / xhigh。给主责提供用户目标、已授权操作、项目规则、构建与源码版本、复现条件、原始材料位置和已排除项。协查只接具体问题，指定一人操作现场。优先复用已有进程和证据，按授权使用本机可用工具。调查阶段只读产品源码。
2. 主责合并协查结果，交回 UTF-8 报告，列明事实、候选、反证、证据路径和最小验证实验。性能给出可比区间与尾部耗时，崩溃区分首次失效与检测点，渲染给出首个可证实的异常帧或事件。主聊天用实际角色名和主责 ID 登记。旧版 `investigate --assist` 可继续标注单名协查角色，详细协查记录用上文 `assist`。命令保存报告快照，实际派工由主聊天完成。
   ```text
   python $sq investigate --run $run --lead unity_crash_engineer --agent-id <主责ID> --assist unity_rendering_investigator --report <调查报告.md> --evidence incident_materials --evidence fault_analysis --summary "<结论、证据定位和剩余缺口>"
   ```
3. 只要求调查时交付结论并停止。要求修复时在同一任务把相关证据写入调研 brief 和方案验收点，继续下方流程。补充调查可在评审或测试期间登记。原有方案、批准与 diff 记录随任务保留，若结论改变范围或验收需重审方案。复用之前的记录时核实版本和现场是否仍匹配。

## ACP 尝试记录

每次实际调用调研、补充调研、方案评审或代码评审前写入独立的 `acp-attempts/序号.json`。`status` 返回 `acp_attempts`，按序查看阶段、时间、模型、超时、输入摘要、版本、会话、错误或裁决。中断遗留的 pending 仅表示结果未知。失败后先核对原因，在授权范围内按原命令重试，保留已有评审会话、工作目录和作者。成功不会清空旧错误。不能从历史成功推导当前批准。旧任务从升级后首次调用起记录，旧版已丢失的错误无法恢复。

## 方案评审和代码评审

重复 `--root` 可传多个相关源码目录；同一讨论保持目录及顺序、模型不变。不要传凭据、无关 diff 或大范围用户目录。

1. **阶段内调研。** 需要送审的任务在形成方案时完成。 沿用当前入口的任务目录，用 `python $sq research --run $run --root <源码目录> --brief <调研要求.md>`。提供已确定的源码、符号和所需上下文，要求真实证据。需要 GPU 资料时使用既有 rdc-cli 和已授权的截帧查询。
2. **方案讨论。** 让架构师提交完整方案、原话和对这一版的立场，保存其 agent ID。调用下列命令。后续每轮把完整意见回送原架构师，拿到回复后沿用同一命令及任务目录；方案修改时提交最新完整方案。作者明确认可该版本才可传 `agree`，有分歧或缺证据传 `discuss`。仅当作者认可且 Reviewer 返回 `pass` 才进入 `awaiting_user`。分歧无法靠证据消除时带上双方意见向用户说明。
   ```text
   python $sq plan-review --run $run --root <源码目录> --plan <proposal.md> --brief <需求和证据.md> --author-id <架构师ID> --author-note <本轮原话.md> --author-position agree
   ```
3. **等待本人批准。** 仅出正式方案的目标在达成共识后交付，不进入开发。需要实施时， 主聊天展示方案 SHA、范围、风险、验收点和 Reviewer 结论，然后停止派工，等发起人随后明确批准该版本。核实发言人和意思后调用 `python $sq approve --run $run --plan-sha <完整SHA> --reply <用户原话>`。任何 Agent 的同意、超时、初始要求和旧版本批准都不能替代这一步。新一轮方案评审撤销旧批准。
4. **开发。** 常规开发、性能优化和渲染修复用 `python $sq develop --run $run`，派 `unity_developer`。已登记的崩溃主责可用 `python $sq develop --run $run --crash-author-id <原主责ID>` 延续专项修复。核对成功返回的 `implementer` 和适用的 `crash_author_id`，向该作者提供门禁结果、批准范围和工作区。每份方案只派一个实现作者，后续代码评审与修订由该作者回答。影响方案范围或验收时回到方案评审和人工审批。保留已有未提交工作。
5. **代码讨论。** 从各授权工作区导出稳定文本 diff，涵盖本次 staged、unstaged、P4 和新增文件，剔除无关改动和易变时间戳。让开发者明确本轮立场并交付原话。下列命令自动附上获批方案和固定 diff 快照。把意见回送原开发者；补证或解释可对同一份 diff 继续，保持字节不变。实际改动有变化时提交新 diff 并加 `--replaces <上一版diff完整SHA>`，沿用代码会话，说明旧问题如何处置。旧版通过不能放行新版。作者反对或 Reviewer 有阻断项时不能派测试。
   ```text
   python $sq code-review --run $run --root <源码目录> --changes <changes.diff> --author-id <开发者ID> --author-note <本轮原话.md> --author-position agree
   ```
6. **测试。** 有 UPM 目标时先按下文派环境准备。按评审范围重新生成业务 diff，排除已登记的临时包引用，运行 `python $sq test --run $run --changes <当前diff>`。四队均使用这条命令。仅按本次返回的 `dispatch.agent_type=unity_tester` 和 `mode=verification` 或 `regression` 派独立测试人员，附上匹配的 `changes_sha`。核实其 ID 与实现作者不同，只执行用户授权的验证。历史状态或设计用例不构成测试放行。测试后修改代码须重新评审。交付实际验证和剩余缺口。

   派发项目内测试时，附上已核实的游戏项目根目录和 Unity 工程目录，以及目标场景或用例、引擎和包版本。让测试工程师从游戏项目根目录读取项目规则，选择并使用匹配的自动化测试 skill。专项问题附原始复现条件和验收指标，由测试工程师独立执行，原主责可协助分析新证据。发现新故障时保存现场，优先请相关角色在当前任务协查。

   例如，T3 的项目根包含 `AGENTS.md` 和 `.claude/skills/`，Unity 工程在其 `client/` 下。主城冒烟先按 `qa-env-setup` 从项目根运行只读环境探测 `python .claude/skills/qa-env-setup/scripts/env_probe.py`，核对目标 Editor，再按项目的 `test` 流程进场，以客户端场景就绪和帧推进为据。副本战斗自动化才选 `auto-test`。

用 `python $sq status --run $run` 读取最近一次完整状态。任务目录的 `dialogue/plan/` 和 `dialogue/code-<方案SHA>/` 各存作者 ID、ACP 会话 ID 及每轮作者原话、版本、结论或错误；内容仅留在本机任务目录，包含业务材料时不要随安装包分发。恢复失败、额度不足或输出无效时停在未通过状态，不新建会话假装续聊，不用 Codex 代审。旧单轮任务保留记录；尚未批准的旧方案须经 ACP 讨论，已有的明确批准仍保留；若已有旧代码通过记录，按新流程重新取得 ACP 代码共识才能派测试。

## 候选、派工与验收

### 任务范围和版本

- 新任务可加 `--scope "<范围与停止条件>"`、重复的 `--case <必测项>` 和 `--workspace <本地JSON>`。纯调查需要绑定构建、采样或源码时在派工前提供清单。方案评审时用 `plan-review --case` 列全验收项，与方案正文一起交给用户核实。未指定时沿用任务清单。新策略送审必须列出用例，旧调用兼容默认用例。测试只能增加覆盖。
- `code-review` 自动识别直接传入的 Git 仓库根，默认核验整仓。大仓建议在 `--workspace` 明确相对范围。非 Git 工作区须提供清单，后续默认复用。任务目录和报告放在核验范围之外。主调度核对清单覆盖全部改动，传入同一范围的真实 diff。清单只含涉及的对象，路径从当前工作区解析，不保存凭据。
- `git` 是对象数组，每项给绝对 `root` 和相对 `paths` 数组，记录分支、HEAD、暂存差异、工作树与新增文件。`p4` 给绝对 `root`、`port`、`user`、`client` 和相对文件名数组 `files`，通过只读 info 和 fstat 核实映射、stream、have、CL、动作与本地字节。
- `upm` 给绝对 `manifest` 和 `packages`（包名到预期目录的映射）。同时核对本地 file 引用、相邻 packages-lock 和 package.json。Unity 运行时实际加载目录另由测试人员取证。`artifacts` 数组接受绝对文件路径，或含 `path`、实际加载文件 `loaded`、构建配置 `configuration`、来源 `source` 的对象。提供 loaded 时比较两份文件内容。来源和加载路径需从构建或进程证据取得。
- `python $sq check --run $run` 只读重采清单。正式派测、结果回填、验收和交付也核对版本。换包、改基线、替换 DLL 或更换评审轮次后，旧结果不可用于新候选。发现漂移用 `resume` 复核。业务源码或基线变化须重审，只有包源或产物变化时保留代码共识并重新准备、重新测试。受影响范围变化时同步修订方案和清单。旧任务缺候选或评审身份时先重新代码评审。

### 代码评审后的包源准备

1. 在工作区清单的 `upm.packages` 中只列本次要联调的包及目标目录。源码范围仍用 `git` 和 `p4` 声明。建任务、代码评审可保留旧包源，Editor 和 DLL 也可稍后准备。评审固定源码、目标包身份和清单中的其他依赖。
2. 评审通过后，主聊天执行 `python $sq prepare-test --run $run --mode environment --scope "<获准切换的包、现场和停止条件>"`，派 `unity_tester` 并绑定 ID。沿用评审清单。查看 `dispatch.upm` 的原始快照、预期目录及逐包 switch 标志。环境准备也可以在方案评审前独立执行。
3. 测试工程师确认授权后，对需要修改的 P4 受控 manifest 先执行项目规定的 `p4 edit`。执行 `python $sq switch-upm --run $run --assignment-id <编号> --agent-id <实际ID>`，仅替换本次目标的已有 file: 引用。命令不修改 packages-lock，不批量切包。原文件被他人修改时先复核，禁止强行覆盖。
4. 等 Unity 同步依赖，读取目标包的 `PackageInfo.resolvedPath`，在环境报告中填写 `resolved_packages`（包名到实际绝对目录的映射）及证据。不要手改锁文件。环境通过时调度器核对 manifest、锁文件、实际解析目录和声明的产物。缺项时仍可沿用原派工补证，也可登记 blocked 后重派。成功返回 code_pass，继续用原评审 diff 执行 test。环境报告不能直接交付代码任务。
5. 新一轮环境准备使上轮测试与验收失效。保留原始快照，按授权恢复或交接临时引用，勿提交本机路径。可用 `python -B tests/smoke_upm.py --editor <Unity可执行文件> --version <版本> --revision <构建短SHA>` 在本技能目录运行独立冒烟。它创建临时工程，离线模拟评审，三次启动指定 Editor 验证切换前、切换后和正式测试的实际解析目录。

### 修复前与修复后

以下各命令均以 `python $sq` 调用并传入 `--run $run`。返回派工信息后由主聊天派人，未知执行者用 `bind` 补录。始终遵守原授权，脚本不会启动游戏或直接执行版本操作。

| 目标 | 命令与结果 |
|---|---|
| 接管环境 | `prepare-test --mode environment --scope "<现场和停止条件>"`，用例名 environment |
| 只摆现场 | `prepare-test --mode reproduction --goal setup_only --scope "<场景、位置和保护项>"`，用例 setup_only 成功填 ready |
| 观察原问题 | `prepare-test --mode reproduction --goal observe --scope "<触发步骤及对照>"`，用例 observe 填 reproduced 或 not_reproduced |
| 正式验证或补测 | `test --changes <当前diff> --mode verification` 或 `--mode regression`。仅在批准与代码共识有效时派工。 |
| 登记 | `test-result --assignment-id <编号> --agent-id <实际ID> --report <JSON>`。每轮独立归档，重复报告幂等，迟到报告保留在原编号。 |
| 验收、交付 | `accept --agent-id <独立验收者ID> --summary "<核实内容>"`，随后 `finish --summary "<交付和遗留项>"`。纯调查、调研、已达共识的方案或完成的环境与复现可直接 finish。 |

正式报告示例，逐项填写 pass、fail、blocked、not_run 或 inconclusive 及证据或原因。手动观察使用 null 退出码。复现条件不足填 blocked、not_run 或 inconclusive。临时变更可在 temporary_changes 中记录原始快照、归属、恢复结果和现场接管人。

```json
{"environment":"Editor 和场景版本","command":"实际命令或操作","exit_code":null,"uncovered":["Player"],"cases":{"Editor":{"status":"pass","evidence":"日志位置与判据"},"Player":{"status":"not_run","evidence":"设备未连接"}}}
```

同一评审轮次按用例合并最后一次实测结果。失败交还原作者或补测，未通过项见 `progress.remaining`。验收者逐项阅读证据，须与实现者和测试者不同。调度器校验报告快照，不代替人工判读附件。

### 恢复和交接

`list` 可带 `--base` 查任务，`status` 或 `handoff --run $run` 在长评审期间也可读。以 progress 的实际主责、执行者、版本、阻塞和下一步为准。推荐角色仅作初始路由。开发时可用 `develop --agent-id <实际作者>` 登记，崩溃专项沿用原参数。

`block --reason "<阻塞>" --owner "<现场持有人>" --until "<恢复条件>"` 保留中断阶段。核实现场后用 `resume --scene "<恢复证据>"`。只有已登记的实现作者无法继续时，显式追加 `--takeover <接管ID> --scope "<重审范围>"`，保留原对话和作者记录，接管后重新评审和测试。不要用接管跳过未完成的审批。
