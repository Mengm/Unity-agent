---
name: download-run-pc-zip
description: ADP / JN Workflow 内网包体链接、包体地址、App ID 或应用详情页。列出 Windows 包体、PC 包体和测试包 ZIP，按授权执行包体下载、解压与启动。Windows/PC ZIP package download, extract and run.
---

# Download And Run PC Zip

## Core Rule

For incident evidence or an ADP search page, use [read-only ADP search](../adp-issue-analysis/SKILL.md) first. Never substitute the default app or newest build. With a verified App ID use only `-AppId $appId -List` for ZIP metadata. Download, extraction and launch each require authorization.

Trigger a given zip download at most once unless the user explicitly approves another click.

Do not treat a missing browser `download` event as proof that no download started. Some internal pages hand the download to Chrome without exposing a standard event to the automation layer.

## Default Page

Only for a generic T3 PC package download request with no specified version, app or URL, use:

```text
https://workflow.jn.bytedance.net/adp/projects/t3/apps/138255
```

## ADP OpenAPI

Use the [shared ADP helper](../download-install-apk/scripts/download_adp_file.ps1) from the matching `download-install-apk` skill. Both clients use the same ADP Token. The helper reads only the current Windows user’s DPAPI-protected `adp` entry in `~/.agents/credentials/unity-workflow.json`. For initial setup or migration, follow [workflow credentials](../jnpm-cli/references/credentials.md). Keep secrets and temporary URLs out of prompts, command arguments, files under version control and logs. JNPM and Alfred credentials are scoped to their own services.

Set `$SkillDir` to the directory containing this SKILL.md. Use the requested ADP page or `-AppId`. Use the default page only for the documented T3 case. First list active ZIPs. If the user supplied a filename, match it exactly. Otherwise select only an unambiguous PC package. Pass `-FileId` when names collide.

```powershell
$pc = Join-Path $SkillDir 'scripts/download_extract_run_pc_zip.ps1'
& $pc -PageUrl $pageUrl -List
# Set $fileName and $fileId from the selected row. Use an existing download folder.
& $pc -PageUrl $pageUrl -FileName $fileName -FileId $fileId -DownloadDirs $downloadDir -NoRun
```

For download only, invoke the shared helper directly with `-FileType zip -AppId $appId -FileName $fileName -FileId $fileId -DownloadDir $downloadDir`. The PC script extracts the downloaded file, then launches the app unless `-NoRun` is set. Only omit `-NoRun` when launch was requested. Use `-ExeName` for a specific executable, `-ExtractRoot` for a fresh destination and `-LogFileName` for a custom Unity log.

## Browser-only files

For an interactive browser-only page, explicitly use `-Browser -PageUrl $pageUrl -FileName $fileName`. Add `-OpenPage` only if needed. Start the monitor before clicking the exact file once. Do not switch to a browser automatically after API errors or an uncertain download. On missing credentials or permission errors, report the problem. Unattended runs must fail clearly.

## Browser Guardrails

- Never click the page-level download button, row download icon, and batch download in sequence for the same filename.
- Never use batch download unless the user asks for batch behavior or explicitly approves it after the row-specific button fails.
- If batch download is approved, first ensure only the target zip checkbox is selected.
- After the single click, wait for local evidence: a completed `.zip`, an in-progress `.crdownload`, or a browser history record.
- If a partial download is visible, keep waiting. Do not click again.
- If there is no local evidence after the timeout, ask the user whether to inspect browser downloads or try one alternative control.

## Running The EXE

- Prefer an exe name supplied by the user.
- If no exe name is supplied, ignore installer/helper executables such as `UnityCrashHandler*.exe`, `CrashHandler*.exe`, `BugReporter*.exe`, `*_BackUpThisFolder_ButDontShipItWithYourGame`, `redist`, and `vcredist`.
- If multiple plausible executables remain, do not guess. Report the candidates and ask which one to run.
- Launch the exe from its containing directory so relative assets resolve correctly.
- Always launch Unity builds with `-logFile <exe directory>\<exe base name>.log` unless the user specifies `-LogFileName`.
- Print `UNITY_LOG_PATH=<path>` before launch so the log file is easy to find.
