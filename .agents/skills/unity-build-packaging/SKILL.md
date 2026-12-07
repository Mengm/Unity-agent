---
name: unity-build-packaging
description: Unity/JN Workflow 打包流程助手。Use when working on Atom Unity engine upgrade packaging tests, triggering builds on JN Workflow/Alfred, checking Android/iOS build status, downloading Jenkins workspace logs such as BuildPlayer.log, diagnosing Unity/Gradle/Android packaging failures, or analyzing errors like apk miss, CommandInvokationFailure, Gradle build failed, Android namespace/package issues, Unity日志, 构建失败, 打包失败, 触发打包.
---

# Unity Build Packaging

## Core Rules

- 先用 [Alfred OpenAPI](../alfred-issue-analysis/SKILL.md) 的用户名及 Token 查询构建列表、详情、阶段、原始日志和归档产物。
- 面向用户默认用简体中文说明结论。
- 仅在目标文件未归档或操作只在网页提供时使用已登录浏览器。禁止读取浏览器凭据，禁止将 Alfred 认证头转发给 Jenkins。
- 触发新打包前必须向用户确认；只读查看列表、详情、日志、下载日志不需要确认。
- 不要直接打开超大的 `BuildPlayer.log` 文本页；2GB+ 日志会卡住 Chrome 自动化。优先下载 zip 或链接另存为后本地分析。
- 下载或解压日志后，使用容错编码/二进制扫描，不要假设 `BuildPlayer.log` 是纯 UTF-8。
- 输出失败原因时区分“最终现象”和“根因”。例如 `.apk miss` 通常只是产物检查失败，真正根因要看前面的 Unity/Gradle 错误。

## JN Workflow Build Flow

Android trunk 打包页示例：

`https://jn-workflow.bytedance.net/alfred/projects/atom/jobs/atom/game/abp_online/atom_trunk/Android_j1_win12/-/?page=0&size=10`

常用操作：

1. 上例的完整 job 为 `/atom/game/abp_online/atom_trunk/Android_j1_win12`。按 Alfred 助手用 `records` 分页读取最近构建，核对实际分支、参数和构建号。
2. 先用下方 Alfred Token 预检任务权限和表单。仅在用户确认目标和参数后提交一次。
3. 关键参数通常包括 `P4版本`、`清理增量缓存`、`清理BuildCache`、`开启Patch`、`项目配置区域`、`场景模式`、`引擎版本`、`固定版本号`、`PGO优化打包`、`打包平台`。
4. 判定状态：
   - `构建成功`：成功，通常有 `查看包体`，流程跑到 `制作patch / 上传GOPS / 创建ADP应用 / 后置任务处理`。
   - `构建失败`：失败，继续看阶段日志和 `BuildPlayer.log`。
   - `构建中止`：被停止或取消。
   - `打包管线开始 阶段`、`打包 阶段`：仍在进行中。

接口数据与页面入口的对应关系

- `Unity日志` 优先查当前构建的归档文件，缺少时再检查 Jenkins Workspace。
- `打包配置` 对应构建详情的 `payload.__PARAMETERS__`，只展示必要且脱敏的字段。
- `构建产物` 先查 `artifacts`。需要 ADP 包时，使用对应的 [PC ZIP](../download-run-pc-zip/SKILL.md) 或 [APK](../download-install-apk/SKILL.md) Token 下载流程。
- 阶段日志里优先搜索 `ERROR`、`Exception`、`Traceback`、`Build Failed`、`CommandInvokationFailure`、`Gradle`、`apk miss`。

## Alfred 打包预检和提交

将 `$alfredSkillDir` 设为同级 `alfred-issue-analysis` 所在目录，`$jobPath` 使用目标任务带前导斜杠的完整路径。预检只读取任务定义。默认不提交。

```powershell
$buildTool = Join-Path $alfredSkillDir 'scripts/alfred-build.ps1'
& $buildTool -JobPath $jobPath
```

用 `alfred-get.ps1` 查询 `/v1/jobs/{编码后的任务路径}`，从 `payload.params` 核对可编辑字段、类型、选项与默认值。不要打印完整配置、隐藏字段或历史构建参数。将用户确认的参数写入仓库外的 UTF-8 JSON 对象，以表单 `key` 为键。`$valuesFile` 指向该文件。

```powershell
& $buildTool -JobPath $jobPath -ValuesFile $valuesFile
```

预检只校验任务标志与字段可编辑性。确认参数值、默认值和目标分支符合用户要求。仅在用户明确要求实际打包时对同一条命令追加 `-ConfirmBuild`，向 `POST /v1/jobs/{编码后的任务路径}/execute` 提交一次。按返回的 `queueId` 在 `records` 中核对实际构建号。若超时、缺少队列号或返回异常，先核实队列和记录，禁止自动重试或切到网页再次提交。只有尚未提交且表单必须通过网页操作时，才使用已登录的自定义构建页面。

## Download Logs

将 `$alfredSkillDir` 设为 Alfred 技能目录，`$jobPath` 为目标完整 job，`$buildId` 为核实后的构建号。`$rawLog` 为本次独立的本地控制台日志文件。

```powershell
$get = Join-Path $alfredSkillDir 'scripts/alfred-get.ps1'
$job = [uri]::EscapeDataString($jobPath)
$build = "/v1/jobs/$job/builds/$buildId"
$record = (& $get -Path $build | ConvertFrom-Json).payload
$record | Select-Object buildId,status,state
$files = (& $get -Path "$build/artifacts" | ConvertFrom-Json).payload
$files | Select-Object name,size
& $get -Path "$build/raw-log" -OutFile $rawLog
```

失败阶段明确时优先查 `nodes/<nodeId>/raw-log`。归档中有目标 `BuildPlayer.log` 或日志 ZIP 时，按 Alfred 助手对返回的 `url` 分段编码，下载到独立文件。控制台日志与 Unity 文件日志分别标注。归档中缺少 Unity 日志时才使用以下网页流程。

Jenkins Workspace 路径示例

`https://jn-jenkins.bytedance.net/job/atom/job/game/job/abp_online/job/atom_trunk/job/Android_j1_win12/<BUILD_ID>/execution/node/5/ws/p4/client/logs/build/<BUILD_ID>/`

仅限 Workspace 的下载步骤

1. 进入 `Unity日志` 打开的 Jenkins workspace 目录。
2. 优先点击底部 `(all files in zip)`。Chrome Playwright `waitForEvent("download")` 可拿到下载对象，随后调用 `download.path()` 获取本地路径。
3. 如果只要单个文件，手动或浏览器右键 `BuildPlayer.log` -> `链接另存为...`。
4. 不要左键打开 `BuildPlayer.log`；Chrome 会尝试加载整个大文本页，容易卡死。
5. 下载后只解出需要的日志：

```powershell
# $zip 为实际下载的 ZIP 路径，$buildId 为本次构建号。
$out = Join-Path (Split-Path -Parent (Resolve-Path -LiteralPath $zip).Path) "build$buildId-log"
New-Item -ItemType Directory -Force -Path $out | Out-Null
tar -xf $zip -C $out "$buildId/BuildPlayer.log"
```

Alfred 或 Jenkins 返回 `401/403` 时先核对目标和账号权限，禁止自动改用其他凭据重试。

## Analyze BuildPlayer.log

优先使用 bundled script：

将 `$SkillDir` 设为本 `SKILL.md` 所在目录的绝对路径。

```powershell
python "$SkillDir\scripts\analyze_buildplayer_log.py" (Join-Path $out "$buildId/BuildPlayer.log")
```

分析顺序：

1. 扫最后一次 `FAILURE:`、`CommandInvokationFailure`、`Build failed`、`Build Failed`。
2. 看 Unity 调用栈对应阶段，例如 `ExportPlayer`、`PostProcessAndroidPlayer`、`Gradle.cs`。
3. 对 Gradle 失败，重点提取 `* What went wrong:`、失败 task、`stderr/stdout`。
4. 对 `.apk miss`，继续往前找 Unity/Gradle 原始错误。
5. 对编码报错，说明日志分析器本身读日志失败，但不要把它误判为打包根因，除非没有更早构建错误。

常见 Android 引擎升级失败模式：

- `Execution failed for task ':launcher:generateDebugBuildConfig'`
- `Package Name not found in ... launcher/src/main/AndroidManifest.xml, and namespace not specified`
- `Please specify a namespace ... via android.namespace`

这类通常表示升级后的 Android Gradle Plugin/Unity Android 构建链要求 `launcher` 模块有 `namespace`，但生成的 `launcher` Manifest 没有可推断 `package`，且 `launcher/build.gradle` 没有显式 `android { namespace ... }`。优先验证生成工程或 Gradle 模板是否补了：

```gradle
android {
    namespace 'com.hermes.atom'
}
```

## Report Format

结论要短而明确：

- 构建号、状态、下载/分析的日志路径。
- 最终现象：例如 `.apk miss`。
- 真正根因：引用关键 Gradle/Unity 错误。
- 修复方向：指出应该查生成的 Gradle 工程、Manifest、Gradle 模板或构建脚本的哪一类问题。
- 若日志里出现 token、ticket、cookie、secret 等环境变量，不要原样贴出。
