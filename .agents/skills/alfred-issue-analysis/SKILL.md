---
name: alfred-issue-analysis
description: Inspect Alfred build status and download logs and artifacts using Alfred OpenAPI token authentication. Diagnose JN Workflow or Jenkins build failures from stage logs, Workspace files, and local log scanning.
---

# Alfred 问题分析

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
