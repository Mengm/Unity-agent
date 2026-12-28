# T3 Verification Harness

保持任务工作目录不变。配置和证据写入仓外任务目录，主控根据现场生成 JSON，不让用户手写。脚本负责选测、执行已接通的检查、保存证据和阻止误放行。主控负责构建、修复业务代码、处理其他检查并复核。`plan` 会自动附带本次命中工具的 `tool_entries`（无需整份读取 `tools.json`）；选测规则与 `CLAIMS` 定义见 [selector.py](../scripts/selector.py)。

工具清单中的 `skills/` 相对本技能所在的技能库，`workspace/` 相对启动时的工作目录。使用 T3 工具或运行 `tests/test_executors.py` 时，从包含 `Project-T3` 等联接的 T3 工作区根目录启动。

## 生成计划

1. 遵照工作区 AGENTS 解析涉及的联接和基线。记录任务前差异，保护无关改动。只在差异属于本任务时按整个仓或变更单选测。改动归属混杂时，从本次补丁及新增文件提取完整路径，用 `files` 指定且每轮重新核对，手填列表不会发现列表外新增文件。
2. 用实际构建标识或内容摘要填 `candidate`，用平台、设备、图形 API 等填 `environment`。把构建清单、目标产物等纳入 `inputs`。保留用户每一条验收要求。以下是结构示例，路径相对任务工作区，替换示例值后再运行。

```json
{
  "mode": "verify",
  "git": {"engine":{"root":"jnunity","base":"T3/unity-2022.3.67f1"}},
  "candidate":"实际候选标识",
  "environment":"Win64 Editor Release D3D12",
  "claims":["fix"],
  "inputs":["实际构建清单路径"]
}
```

- `git` 支持 `engine` 和 `packages`，`base` 取与 `HEAD` 的共同祖先，省略时从 `HEAD` 起算，包含暂存、未暂存、未忽略的新文件及删除。P4 用 `"p4":{"root":"Project-T3","change":"default"}` 或具体编号。显式文件使用 `engine/…`、`packages/…`、`project/client/…`，删除项另列入 `deleted`。跨仓按用户要求确认范围，分仓执行时标 `cross_repo:true`。
- 按实际任务补 `symbols`、`claims`（可用键以 [selector.py](../scripts/selector.py) 的 `CLAIMS` 为准，支持 `bug` 复现验证、`fix` 红绿对照、`tai`/`tai-camera`、玩法专项及性能/内存/崩溃排查等），用 `required` 增补检查，用 `independent` 指定需独立复核的检查。均为字符串数组，检查名不带 `VH.`。未知变更需复核 `classify` 并补全范围。
- 从计划的 `gates[].why`（超过 3 项自动折叠，完整列表在 `plan.json` 或加 `--full`）和 `tool_entries` 核对命中原因与测试执行入口（`role=test` 只做测试执行，`role=diagnostic` 仅在失败 `error.json` 或显式排障声明时提示；同一检查有多个候选工具时按场景择一，不必全读）。仅规划时可只提供 `files`、`git` 或 `p4` 和验收声明；执行时用完整配置，脚本默认从当前工作区解析路径。

## 选择一个入口

普通对话直接调用独立脚本。没有原生 Goal 或 auto-goal 时也能使用。仅请求选测时停在 `plan`。

```powershell
# $SkillDir 为 verification-harness 的 SKILL.md 所在实际目录
$vh = Join-Path $SkillDir "scripts/harness.py"
$cli = "Project-T3/tools/client_tools/unity-cli/unity_cli.py"
$client = "Project-T3/tools/cli/t3_client"
python -B -X utf8 $vh --brief plan $spec
$session = python -B -X utf8 $vh --brief start $spec | ConvertFrom-Json
$id = $session.id
```

已有 auto-goal 任务时，保留原任务 ID 和工作目录，改用以下入口。不要再建独立会话。建档时已有完整配置也可直接用 `new '目标' --scope '范围' --verification $spec`。

```powershell
$vh = Join-Path $SkillDir "../auto-goal/scripts/task.py"
python -B -X utf8 $vh --brief harness $id $spec
```

两个入口都支持 `--brief show ID`。已登记检查缺少操作信息时，用 `show ID --gate VH.render`（替换为实际检查名）只查该项的标准、适用攻略路径和工具能力。已有 `adapter` 时不列备选工具。该查询不执行检查，不改变验收范围。计划失效先刷新。

以下为独立会话示例。auto-goal 的 `run` 由受派测试线程执行，最终 `audit` 由主控执行。在 `machine` 非空时执行 `run`。只有人工或 Agent 检查时，直接按下文收集并登记证据。机器项也需要复核。

```powershell
if ($session.machine.Count) { python -B -X utf8 $vh --brief run $id }
python -B -X utf8 $vh --brief show $id
# 在完成每项检查和复核后审计
python -B -X utf8 $vh --brief audit $id
```

独立会话默认保存在 Codex 主目录下的 `verification-harness/runs`。恢复用同一入口、工作目录和 ID。独立入口用 `verification.json` 存储状态，`auto-goal` 仍用 `state.json`。可在子命令前加 `--root 仓外目录` 指定隔离位置，后续命令保持相同参数。脚本不会操作原生 Goal。

## T3 功能地图

`plan` 和登记后的 `plan.json` 在 `features` 中列出功能 ID、关联 gates 和 recipe 文件，索引见 [features/README.md](../features/README.md)（映射数据见 [features/catalog.json](../features/catalog.json)）。普通条目推荐验证路径，不自动启动 Editor 或替代原有门禁；登记时绑定索引、映射表与命中条目，文件变化后需刷新计划并重验。TAI 任务的声明、顺序约束和取证规则见 [SKILL.md#tai-验证](../SKILL.md#tai-验证) 及 [tai.md](../features/tai.md) / [tai-camera.md](../features/tai-camera.md)。

在 `verify` 配置顶层按需加入以下离线查询字段中的一项或两项。示例值仅用于对应样例，使用前按本轮验收目标独立确定，实际目标来自当前工作区 `Project-T3`，并保留原有候选、`files`、环境和必测项。

```json
{
  "qa_scope": {"scene":19211,"block":"四维","total":70},
  "silk_layers": {"scene":"TaijiBase_ConstructedArmor_Objective_01a","layer":"BossFight02","id":-1603526523,"hits":6}
}
```

分别生成 `VH.qa_scope` 和 `VH.silk_layers` 机器检查，可用 `run --only qa_scope` 或 `run --only silk_layers` 重试。前者保存场景与板块回执及 `scope_plan.json`，后者保存清单和按名称、ID 查询的两份回执。核对原始输出并 `review`。工具、Lua 配置、导出数据或证据改变后须重验。两者只读现有数据，不接受 `replay` 模式，不证明画质、运行时加载或资产完整性。

## 接通检查

[自动化执行器配置与操作顺序](adapters.md) 涵盖共享 `verify` 脚本、候选快照（`snapshot`）、批测（`nunit`）、红绿对照、包准备与恢复（`packages`）、T3 本地启动（`launch`）、QA 路点渲染（`qa_render`）和日志断言（`logs`）；其余已接通适配器与人工项如下：

- **T3 Unity CLI**。遵守本工作区的测试启动脚本、包指向和解析路径规则。先用下列只读命令取身份，核对 `DataPath`、PID、端口、实际进程路径，明确唯一目标后填写 `cli` 对象的 `client`、`editor`、`pid` 和 `port`。无服务时按项目流程启动授权环境，避免关闭用户已有实例。不要回退到 Unity MCP 或默认 Editor。

```powershell
python -B -X utf8 Project-T3/tools/client_tools/unity-cli/unity_cli.py --cwd Project-T3/client --json whoami
```

  计划自动选取符合条件的命令。资源用 `guid` 和预期 `asset` 路径，编译用 `target=Windows64-PUBLISH_VERSION`，渲染快照用预期类型 `pipeline`，StreamingLOD 用项目的 Edit Mode 专项命令。每个探针都复查身份。资源映射、局部编译和快照仅提供辅助证据，完整业务检查仍需执行。
- **Native**。配置 `native` 对象的 `editor`、`sha256`、`suite`、`expected`（完整测试名数组）及 `repeat`。需要反例时加同结构 `red`，补 `red_case`。仅在候选构建已核实时运行。严格核对用例、重复次数、目标失败、完成事件和进程退出。只对已识别的日志时间戳前缀生成规范化副本再解析，保留原件。
- **EditMode / PlayMode**。可配置 `run=true` 由 Harness 调用共享启动器。外部运行时由主控运行实际 Unity Test Framework，在 `nunit.editmode` 或 `nunit.playmode` 配置 XML 路径 `xml`、运行回执路径 `receipt`、必测全名数组 `expected`。回执来自当次运行，含 `candidate`、`environment`、`platform`、`xml_sha256`、`exit_code`，不能用待验 XML 推定退出码或用例清单。此适配器负责验收文件。
- **其余项**。主控按计划调用既有工具，核对范围、包路径、业务断言、场景、性能、真机或交付证据。执行后用 `verify ID VH.scope '证据说明' --author 真实执行者 --file 实际证据` 等逐项登记。没有有效证据则保持未通过。不要把工具索引当作已接通的执行器。

## 修复与复核

1. `run` 返回 0 仅表示本轮所选机器检查已可复核。1 表示未通过，2 表示配置或执行错误。查看 `harness.last` 和对应目录的 `result.json`、`error.json` 或 `reading.json`。机器检查不能用手工 `verify` 覆盖。
2. 核实例外来自环境、采集范围还是候选。恢复正确实例或采集条件，保留原断言。业务问题先在旧版复现，主控在授权范围内做最小修复并重建。不得仅为通过而换基线、减用例或改预期。相同检查和失败类别再次出现时，先以 `pivot ID VH.检查名 '新证据及策略'` 记录调整。跨仓连续失败三轮停止并报告，不能换记录绕过。
3. 变更输入或工具后重新生成配置，用 `harness` 刷新，保留既有检查及反例。必要时用 `run ID --only native` 定位，交付前跑完整计划。源文件、工具、配置或证据变化会阻止旧结果放行。没有文件反映的环境变化需主控主动重验。
4. 核对原始输出后用 `review ID VH.检查名 '核对结果' --reviewer self` 登记自查。需独立验收时由实际复核人执行并提供证据。只在 `audit.ready` 为真、候选一致、无未决事项且用户要求全部满足后完成。涉及人类裁决、扩大范围和外部交付时遵守用户授权。
5. **历史回放**单独用 `--root` 存放，`mode=replay`，提供 `inputs` 或 `patches.engine.file` 及可选 `manifest`。可复跑 `native` 或 CLI，也支持 `archived_native`、`preview877525`、`scene`、`batch`、`pump` 专项适配器。`pump` 只在隔离目录应用 #868635 已知补丁。运行前将环境变量 `T3_WIN_REPLAY_FIXTURE` 指向原始 `harness.cpp`，脚本会核对文件哈希。报告 `audit.harness.not_replayed` 的缺口。回放通过仅说明已执行的专项证据成立，绝不能关闭当前产品验收。
