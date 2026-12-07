---
name: unity-engine-build
description: Unity 引擎编译与构建日志诊断助手。Use when inspecting JN Workflow/Alfred engine build jobs such as jne/unity_build/mac_2022, checking Unity engine compile status, diagnosing failed macOS/Windows engine builds, reading Jenkins Console Output/workspace logs for native engine compilation, or analyzing errors from clang, xcodebuild, CMake, MSBuild, Bee, il2cpp, Unity editor/player build artifacts, 引擎编译, 引擎打包, mac_2022, unity_build.
---

# Unity Engine Build

## Coordination

- 使用 [Alfred 只读助手](../alfred-issue-analysis/SKILL.md) 和其已配置的 Alfred 用户名及 Token。正常查询不需要 Chrome。
- 从链接确定完整 job 名。示例 [macOS 2022](https://jn-workflow.bytedance.net/alfred/projects/jne/jobs/jne/unity_build/mac_2022/-/?page=0&size=10) 对应 `/jne/unity_build/mac_2022`。有构建号时直接查详情，否则用 `records` 分页查询并核对分支、参数和状态。
- 将 `$alfredSkillDir` 设为 Alfred 技能目录，`$jobPath` 为目标 job，`$buildId` 为核实后的构建号，`$logPath` 为新的本地日志路径。

```powershell
$get = Join-Path $alfredSkillDir 'scripts/alfred-get.ps1'
$job = [uri]::EscapeDataString($jobPath)
$build = "/v1/jobs/$job/builds/$buildId"
$record = (& $get -Path $build | ConvertFrom-Json).payload
$record | Select-Object buildId,status,state
$artifacts = (& $get -Path "$build/artifacts" | ConvertFrom-Json).payload
$artifacts | Select-Object name,size
& $get -Path "$build/raw-log" -OutFile $logPath
```

- 失败阶段明确时，优先下载 `$build/nodes/<nodeId>/raw-log`。只在缺少目标 Workspace 文件或仅网页提供相关操作时使用已登录浏览器。认证错误先核对权限，不向 Jenkins 转发 Alfred 凭据。
- 查询和诊断不触发、停止或重试构建。执行这些操作须有用户明确授权，核对任务和参数后只执行一次。

## Engine Build Diagnosis

优先搜索这些关键词：

- Native/C++：`clang: error`、`fatal error:`、`ld: error`、`Undefined symbols`、`duplicate symbol`
- Xcode/macOS：`xcodebuild`、`** BUILD FAILED **`、`CodeSign`、`provisioning profile`
- CMake：`CMake Error`、`CMake Generate step failed`
- Windows/MSBuild：`MSB`、`error C`、`LINK : fatal error`
- Unity build system：`Bee`、`Jam`、`il2cpp`、`UnityEditor`、`BuildFailedException`
- Environment：`No space left on device`、`Permission denied`、`file is locked`、`timeout`

判断顺序：

1. 先确认失败阶段：拉代码、准备环境、编译 C++、构建 Editor/Player、打包/归档、上传产物。
2. 再定位第一个真正导致构建停止的 compiler/build-system error。
3. 最后的 `exit code 1`、`BUILD FAILED`、`script returned exit code` 只是汇总，不当作根因。
4. 如果同一日志里有大量 warning，只引用最终失败 task 周围的 fatal/error 片段。
5. 对引擎升级相关问题，尽量区分：
   - 项目代码不兼容新引擎 API。
   - PackageRepo/包版本不兼容。
   - 引擎源码或构建脚本问题。
   - 机器环境/证书/缓存/磁盘问题。

## Report Format

输出：

```text
构建：<job/#build>
状态：<失败/成功/进行中>
失败阶段：<阶段名>
根因：<一句话>
关键日志：<短片段>
归类：<项目代码 / PackageRepo / 引擎源码 / 构建环境 / 暂不确定>
建议：<下一步检查或修复点>
```

如果只是学习一个新构建流程，记录：

- 入口 URL。
- 触发按钮/构建参数。
- 成功判定。
- 失败日志入口。
- 产物入口。
- 常见日志文件名和下载方式。
