# 自动化执行器

在 T3 工作区根目录调用。普通任务和 `auto-goal` 共用同一 runner。由主控根据授权、候选及测试计划生成配置，所有自动化开关默认关闭、均位于配置顶层。运行前查看 plan 中的 `adapters`。缺少参数时保持人工验收，禁止用旧归档补当前版本的实测。机器检查成功仍须逐项 `review`，只有 `audit.ready` 且要求覆盖后才通过。

## 构建与测试

以下只示意字段。按现场替换测试名、候选和路径，只选用本轮需要的项。

```json
{
  "mode": "verify",
  "git": {"engine":{"root":"jnunity","base":"T3/unity-2022.3.67f1"}},
  "candidate": "本轮唯一候选标识",
  "environment": "Win64 Release Editor",
  "required": ["editmode"],
  "snapshot": true,
  "build": true,
  "nunit": {
    "editmode": {
      "run": true,
      "editor": "jnunity/build/WindowsEditor/x64/Release/Unity.exe",
      "filter": "MyTests",
      "expected": ["MyTests.Case"]
    }
  }
}
```

- **`snapshot`**：使用 `verify.py candidate create/check`，范围由 `git` 和 `p4` 指定。全仓快照会覆盖其他已打开的改动，混杂任务仍按主手册用 `files` 明确范围并保留人工 `scope`。复核须确认授权、任务归属和产物来源。
- **`build`**：调用共享 `jn-build-test.ps1` 构建 WinEditor Release，并将产物哈希、构建日志和下游使用的 Editor 绑定。与 `native` 同轮运行时可留空 `native.sha256` 由构建填入；预填值必须一致。重编译前确认工作树和 Editor 空闲，按 `unity-engine-test` 固定必测用例及旧版对照。
- **`nunit`（`editmode` / `playmode`）**：`run=true` 时调用共享 `run-test.ps1`，经 `UnityStart_test_local.bat` 保留工程启动参数，批测增加测试参数，日志转入独立目录。需要 `pwsh` 和无空格、ASCII 的批测输出路径，严格核对退出码、完成日志、结果哈希及必测全名。省略 `run` 时仍支持已有 `xml`、`receipt`。
- **`launch`**：交互启动设为 `launch: true` 并提供 `cli.editor`（留空 `pid`、`port`）。检查工程锁，依据 `UnityStart_win.bat` 生成本地脚本，等待 `whoami` 确认路径、进程和端口。仅在确认可临时替换已有本地测试脚本时加 `allow_temp_launcher: true`（原内容另存 `previous.bat` 并在退出启动步骤时恢复）。不关用户进程、不覆盖 `UnityStart_win.bat`、不将临时脚本加入 P4。已有 Editor 用明确的 `cli.editor`、`pid`、`port`，勿再配 `launch`。批测在交互启动前执行。
- **`managed`**：复用 CLI 局部编译探针；完整验收另配顶层 `managed`，提供本次编译 `log`、正向标记 `success` 和 `assemblies`（DLL 文件名到预先核实 SHA-256 的映射），实际核验 `client/Library/ScriptAssemblies`。探针单独成功不放行完整编译。
- **`logs`**：数组，每项提供 `file`、`pattern` 正则数组及可选 `forbid` 正则数组，调用 `verify.py assert log` 校验必需标记与禁用信号。仅用本轮独立日志或固定时间窗导出，禁止以任意无错误日志替代产品验收。

## 红绿对照

`claims` 包含 `fix` 时，配置 `native.red` 或 `nunit` 对应平台的 `red`，自动登记 `VH.redgreen`。原生由已有 NativeTests 适配器执行新旧版；NUnit 旧版在修复前或此前隔离检出运行，配置 `run`、旧 `candidate`、`expected` 及 `red.failures`（测试全名到故障消息特征的映射）。先核对原版产物与环境，在旧版本环境执行以下命令，不切换或回退用户工作树：

```powershell
# $SkillDir 为 verification-harness 的 SKILL.md 所在目录
$vh = Join-Path $SkillDir "scripts/harness.py"
python -B -X utf8 $vh nunit-control $oldSpec editmode $newEvidenceDir
```

旧版必须仅在预定用例失败并以 Unity 测试失败码 2 退出。新版 `red` 指定原版 `xml`、`receipt` 和同一份 `failures`。旧用例必须在新版全部通过，允许新增覆盖。单独重跑测试后须重新核对红绿对照。仅回放时允许用 `archive=true`、`xml`、`log`、`expected` 加载归档，`red` 同样提供 `archive=true`、`xml`、`log`、`failures`，禁止从已通过的 XML 反推预期。

## 包联调

配置顶层 `packages`，例如 `{"com.jngame.render-pipelines":"com.jngame.render-pipelines"}`，值为工作区联接 `jnunity-packages` 内含 `package.json` 的真实相对目录。准备步骤独立于 `run`，在冻结候选前执行，备份目录为仓外新路径：

```powershell
python -B -X utf8 $vh prepare-packages $spec $backup
# 冻结候选，批测或启动，再执行 package，复核并导出审计
python -B -X utf8 $vh restore-packages $spec $backup
```

使用共享 `t3-env.ps1`，先 `p4 edit`，校验只改变指定依赖。运行时对照 `manifest`、`packages-lock` 的 `local` 来源和物理目录。退出后按原字节恢复，若文件已变化则拒绝覆盖。保留原有 P4 打开状态，不提交本地引用；恢复后工作树变化会使旧审计过期，另保留恢复前证据。

## QA 路点渲染（`qa_render`）

先按 `qa-render-test` 完成阶段 0–2，核对已授权的单场景、画质、当前玩家、进程、图形设备、QA 画质回调与环境。用该 Skill 的 `plan_scope.py --scene` 生成完整 `scope_plan.json`。要求已登录并处在场景 100 的目标 Editor，固定 `cli` 的 `pid`、`port`、`editor`。采集阶段独立于构建和启动，多场景或多画质按既有 QA 流程逐次采集。

```json
{
  "qa_render": {
    "scene": 19211,
    "total": 70,
    "quality": 1,
    "capture": true,
    "scope": "本轮/scope_plan.json",
    "environment": "本轮/run_environment.json"
  }
}
```

通过项目 `gm_tools_cli.py` 获取当前实体，复核阶段 0 的 PID、EntityId 和图形 API，复用 `qa-render-test` 的选场、UI 清理、Streaming 等待和停止代码，只归档本轮新增或更新的 Editor PNG。无参考图时只提供异常筛查：近白像素占比 ≥90%、紫色占比 ≥5%、RGB 标准差 <4 为待排查信号；缺图、导航失败、场景结果失败和异常信号均保留阻塞，`metrics.json` 含逐点统计。仅在明确提供参考来源时添加 `baseline` 目录，调用项目 `compare_image_case` 生成差异图，`REVIEW`/`FAIL`/`BLOCKED` 不自动通过。

历史回放将 `capture`、`scope`、`environment` 替换为 `folder`（指向含 `run_environment.json`、`scene_artifacts` 的归档），并提供 `mode=replay`、`inputs`、`files` 以及能选中 `render` 的要求。回放不启动 QA、不发布报告、不更新参考图。
