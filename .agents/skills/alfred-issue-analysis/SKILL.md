---
name: alfred-issue-analysis
description: Alfred / JN Workflow / Jenkins 打包流程、打包任务、打包日志、构建记录、构建产物 Artifacts、构建版本、构建参数、构建失败、构建号和引擎版本追溯。Inspect status, diagnose build failures and retrieve authorized logs and artifacts via Alfred OpenAPI.
---

# Alfred 问题分析

## 事故包追溯

从[ADP 只读查询](../adp-issue-analysis/SKILL.md)已核实的 App ID、包名和 `alfred_build_url` 或其他明确关联标识定位 Job Path 和 Build ID。按下方 OpenAPI 方法查该构建与 Artifacts 列表。构建号缺失时按记录交叉核对分支、时间、平台与构建参数，保留歧义。只记录可验证的引擎 Git Revision、项目 P4 CL、资源版本、Manifest 和 BuildSVT.log 位置。不要用最新成功构建替代事故包。

T3 PC 追溯时从 ADP 的 `alfred_identity` 取得候选，核对响应中的 `job.name` 和 `buildId`。从内层 `payload.__TAGS__` 提取 ADP App ID 和 P4 版本，与来源反向核对。按需对照 `payload.__PARAMETERS__` 中的分支，空值不作证据。构建详情成功但 Artifacts 返回 404 时，单独记录目录不可访问，不能推定构建失败或产物从未生成。

元数据调查只查记录和产物目录。下文的远程日志、文件读取、下载、解压及浏览器操作须在原授权内。不要自动重建、重试或停止任务。只向 Alfred OpenAPI 发送 Alfred 凭据。构建成功、产物存在、上传 ADP、资源发布、事故设备安装须分别举证。报告隐藏临时链接、凭据及敏感参数。

### T3 Windows 引擎 Git Revision

已有 ADP App ID 且已获日志和 P4 读取授权时，先用 [ADP 引擎追溯脚本](../adp-issue-analysis/SKILL.md#从-app-id-查引擎提交)。同一引擎流按平台分别上传，Mac 构建的上一条提交可能是 Windows 构建。用同流历史作对照，最终按平台文件确认，不能直接取相邻 CL 或假定两个平台的 SHA 一致。

1. 获准读日志时，从打包构建的「更新P4」和「Unity打包」阶段核对项目 CL、实际引擎目录和同步版本。默认目录按当时的项目流映射核对 `unity/...` 导入源，独立 UnityBuild 目录按日志中的覆盖分支和同步 CL 核对。流水线脚本的 checkout 和共享库的 SHA 不能作为引擎提交。
2. ADP 的 `stream_unity_changelist_id` 可能指向同流的 Mac 构建。用只读 `p4 files` 在已核实的同步 CL 查询 `WindowsEditor/Unity.exe` 和对应 `WindowsStandaloneSupport/Variations/<变体>/UnityPlayer.dll` 的最后变更。分别核对，若不一致则报告各自来源。用 `p4 describe -s` 从实际 Windows 文件 CL 的提交说明提取 Git 分支、完整 revision 和构建号。
3. 按提交说明定位引擎构建。在对应 Windows 构建记录中找「更新unitysrc」和「提交P4 workspace」的实际节点 ID，比对前者的 `GIT_REVISION`、后者的 `git revision` 及文件 CL 提交说明。历史日志 404 时单列 P4 依据及缺失环节。只摘录必要标识，不回显完整日志或环境变量。仅在诊断引擎编译失败时再读[引擎构建](../unity-engine-build/SKILL.md)。

## Access and job identity

Use Alfred OpenAPI first for build status, logs, and artifacts. The [Alfred OpenAPI manual](https://bytedance.larkoffice.com/docx/JVxzdIjljo2h9Wx4I1ycGEBcnvf) documents the production API at `https://api.jn.bytedance.net/alfred` and Basic authentication with the Alfred username and token. `scripts/alfred-get.ps1` sends the credential only to this HTTPS origin and refuses redirects.

The helper reads only the current Windows user’s DPAPI-protected `alfred` entry in `~/.agents/credentials/unity-workflow.json`. For initial setup or migration, follow [workflow credentials](../jnpm-cli/references/credentials.md).

Keep tokens out of shell arguments, URLs, logs, and version control. If the API has no access to a requested Jenkins Workspace file or a UI-only view, use the user's authenticated browser session. Use documented browser controls for that session.

Resolve the exact job/build from the user's link or observed job parameters. Track status as queued, running, succeeded, failed or cancelled. A generic stage label alone does not establish completion. A read-only diagnosis does not request a new build/retry/stop; explicit authorization for those actions carries forward without repeated confirmation.

For a job URL take the full job path after `/jobs` up to `/-/`, with its leading slash. Do not include the UI project prefix. Set `$alfredSkillDir` to the loaded Alfred skill directory, independent of the target project. Set `$jobPath` to the decoded job path.

```powershell
$get = Join-Path $alfredSkillDir 'scripts/alfred-get.ps1'
$jobName = [uri]::EscapeDataString($jobPath)
$info = (& $get -Path "/v1/jobs/$jobName" | ConvertFrom-Json).payload
$info | Select-Object name,executable,disabled
$records = & $get -Path "/v1/jobs/$jobName/records?pageNum=1&pageSize=10" | ConvertFrom-Json
$records.payload.list | Select-Object buildId,status,state,createdAt
```

For a packaging preflight, follow [Unity build packaging](../unity-build-packaging/SKILL.md). The job form can contain sensitive defaults. Keep the full response private. Leave `alfred-get.ps1` read-only.

Check the requested job, build ID, branch and parameters before choosing a result. Page through `pageNum` as needed. Keep parameters, URLs and full JSON responses private. HTTP 401/403 or a failed envelope requires an access check. Do not send Alfred credentials to Jenkins, ADP or external download hosts.

URL-encode the complete job name (including its leading slash) as one path segment. For JSON responses, check `errorCode` before reading `payload`.

```powershell
$jobName = [uri]::EscapeDataString('/t3/export_scene/development')
$buildApiPath = "/v1/jobs/$jobName/builds/3787"
& '<skill-dir>\scripts\alfred-get.ps1' -Path $buildApiPath
& '<skill-dir>\scripts\alfred-get.ps1' -Path "$buildApiPath/artifacts"
& '<skill-dir>\scripts\alfred-get.ps1' -Path "$buildApiPath/raw-log" -OutFile '<local-log-path>'
```

For a failed stage, use `/nodes/<nodeId>/raw-log` or `/nodes/<nodeId>/steps` beneath the build path. Step logs use `/nodes/<nodeId>/steps/<stepId>/raw-log`. To download one artifact, select its exact entry from the artifact list and use its `url` field. Remove the leading slash, URL-encode each path segment, and append the result to `$buildApiPath/artifacts/`, preserving the `artifact/` component returned by Jenkins. Use `-OutFile` for large logs and artifact files. If OpenAPI cannot serve a listed file, use its entry in the authenticated Alfred or Jenkins browser view.

## Logs

- Start with the failed stage or step log, then inspect build raw logs and relevant artifacts. Use Jenkins Console Output, Unity日志, or Workspace when needed.
- For large browser-only logs (100 MB+), download through the browser UI and scan the local file.
- Prefer the relevant file or workspace zip. Start one download, retain its identity, and wait for completion before retrying.
- If no download-event API exists, use supported download status or the observed local destination; do not copy cookies to bypass authentication.
- Extract only needed files. Scan with tolerant encoding/binary reads; a UnicodeDecodeError is an analysis-tool problem, not automatically the build's root cause.

The helper is relative to this SKILL.md:

```powershell
python '<skill-dir>\scripts\scan_large_log.py' '<downloaded-log>' --pattern 'clang:' --pattern 'CMake Error'
```

Start with high-signal failure blocks near the failed task, then trace backward to the causal compiler/Gradle/Unity error. `exit code 1`, `.apk miss` and `BUILD FAILED` are often summaries.

Report the exact job/status, root cause, brief supporting lines, local log path and remaining uncertainty. Redact credentials from quoted logs. For a requested ongoing watch, follow the same job with bounded waits rather than scheduling an automation.
