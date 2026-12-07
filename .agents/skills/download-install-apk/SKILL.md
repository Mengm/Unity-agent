---
name: download-install-apk
description: Download one exact Android APK from ADP OpenAPI with a configured token, or through an authenticated browser for browser-only files. Install with adb only when requested.
---

# Download and Optionally Install an APK

Resolve helpers relative to this SKILL.md. Use the exact ADP app and filename or the exact browser page and filename supplied by the user.

## ADP / JN Workflow

Use `scripts/download_adp_apk.ps1` for ADP app files. This entry delegates to `scripts/download_adp_file.ps1`, shared with PC ZIP downloads. The helper reads only the current Windows user’s DPAPI-protected `adp` entry in `~/.agents/credentials/unity-workflow.json`. For initial setup or migration, follow [workflow credentials](../jnpm-cli/references/credentials.md). The script sends the `PRIVATE-TOKEN` header only to the ADP OpenAPI HTTPS endpoint and downloads the selected APK through its temporary file URL. Keep the token and temporary URL out of command-line arguments, tool output, logs and version control. [ADP OpenAPI manual](https://bytedance.feishu.cn/docx/doxcn5lHQoEnfAoChGIpqSUxD4V)

Resolve the exact ADP app ID from the app entry or the numeric ID after `/apps/` in the page URL. Run the helper without `-FileName` to list the app's APKs when needed. Pass the exact filename to download. If multiple files share the filename, pass the exact listed `-FileId` too. The helper uses the specified existing download directory or the user's Downloads directory.

```powershell
& '<skill-dir>\scripts\download_adp_apk.ps1' -AppId 123
& '<skill-dir>\scripts\download_adp_apk.ps1' -AppId 123 -FileName 'app.apk' -DownloadDir '<destination>'
```

The helper checks for an existing or in-progress download and publishes the final APK only after the archive opens and contains AndroidManifest.xml. For explicitly requested installation, pass the returned `APK_PATH` value to `scripts/install_apk.ps1 -ApkPath`. Add `-Serial` when multiple devices exist, `-AllowDowngrade` for an intended downgrade, or `-DryRun` for a readiness check.

## Browser-only files

1. Use the connected browser's documented controls in the user's authenticated session. Select the exact file on the page. Keep temporary signed URLs out of output and logs.
2. Check the exact local destination for a completed or partial download. Reuse an existing file only when its identity is verified and reuse is intended.
3. Start the file monitor before clicking the download control once. Pass the request time as `-StartedAfterUtc`. Use a download handle if available and otherwise monitor the actual destination.
4. Wait for any partial file to complete. On timeout inspect the browser's download state. Retry only after excluding a running download or when the user explicitly requests a retry.

```powershell
& '<skill-dir>\scripts\download_and_install_apk.ps1' -FileName 'app.apk' -DownloadDirs '<actual-download-directory>' -StartedAfterUtc '<ISO-8601-time>'
```

The monitor accepts only an exact nonempty APK with no matching .crdownload, stable size and time, and a successful exclusive read. For explicitly requested installation, add `-Install` and `-Serial` when multiple devices exist. `-AllowDowngrade` requires an intended downgrade. `-DryRunInstall` checks readiness.

Verify the selected app or page entry and package version before installing. Report the final path, download completion and installation status.
