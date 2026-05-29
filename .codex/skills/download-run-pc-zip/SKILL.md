---
name: download-run-pc-zip
description: Download a Windows/PC zip package from ADP/JN Workflow, extract it, and launch the packaged .exe. Use when the user provides an ADP/JN Workflow app detail URL, a PC zip package filename, or asks to download, unzip, and run a Windows build/package from an ADP apps URL.
---

# Download And Run PC Zip

## Core Rule

Trigger a given zip download at most once unless the user explicitly approves another click.

Do not treat a missing browser `download` event as proof that no download started. Some internal pages hand the download to Chrome without exposing a standard event to the automation layer.

## Default Page

When the user asks for the T3 PC package without a URL, use:

```text
https://workflow.jn.bytedance.net/adp/projects/t3/apps/138255
```

## Workflow

1. Identify the ADP/JN Workflow app detail URL and the exact `.zip` filename when possible.
2. For ADP/JN Workflow app detail URLs, prefer the authenticated API path over coordinate clicking:
   - Extract the numeric app id from `/apps/<id>`.
   - In the already logged-in Chrome page, execute JavaScript to fetch `https://api.jn.bytedance.net/adp/v1/projects/apps/<id>` with `credentials:"include"`.
   - Find a file object whose `fullName` matches the requested zip. If no filename was given, list candidate `.zip` file objects and pick the most likely PC package only when unambiguous.
   - Fetch `https://api.jn.bytedance.net/adp/v1/projects/apps/<id>/file-objects/<fileObjectId>/url` with `credentials:"include"`.
   - Download the returned temporary `payload.url` with `curl.exe -L --fail -o <Downloads>\<filename> <url>`. Do not print the URL because it contains a temporary credential.
3. If the API path is unavailable, start `scripts/download_extract_run_pc_zip.ps1` before clicking anything. Use `-OpenPage` only if the page is not already open.
4. In Chrome, locate the row or control for the exact zip filename. Prefer the row-specific download icon for that file.
5. Click one download control exactly once.
6. Stop clicking. Let the script monitor download folders and browser history until the completed zip appears.
7. If the script times out, report that no completed zip was detected and ask before trying another control.
8. Extract the completed zip to a fresh destination directory, then run the requested exe or auto-detect one executable when unambiguous.

```powershell
powershell -ExecutionPolicy Bypass -File "$env:CODEX_HOME\skills\download-run-pc-zip\scripts\download_extract_run_pc_zip.ps1" `
  -PageUrl "https://workflow.jn.bytedance.net/adp/projects/t3/apps/138255" `
  -FileName "WindowsPackage.zip" `
  -ExeName "Game.exe" `
  -OpenPage
```

Omit `-ExeName` only when the package contains a single obvious app `.exe`. Use `-ExtractRoot <dir>` to control where the zip is unpacked. Use `-NoRun` to download and extract without launching. Use `-LogFileName <name>` to override the Unity log filename.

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

## Scripts

- `scripts/download_extract_run_pc_zip.ps1`: opens the page optionally, waits for the zip, extracts it, and starts the exe unless `-NoRun` is set.
- `scripts/find_zip_download.ps1`: waits for the completed zip, reports in-progress `.crdownload` files, and checks Chrome/Edge history when available.

For a dry run:

```powershell
powershell -ExecutionPolicy Bypass -File "$env:CODEX_HOME\skills\download-run-pc-zip\scripts\download_extract_run_pc_zip.ps1" `
  -FileName "WindowsPackage.zip" -NoRun
```
