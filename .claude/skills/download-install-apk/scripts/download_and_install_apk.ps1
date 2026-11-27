param(
    [string]$PageUrl,
    [Parameter(Mandatory=$true)][string]$FileName,
    [string[]]$DownloadDirs,
    [string]$Serial,
    [switch]$AllowDowngrade,
    [switch]$OpenPage,
    [switch]$Install,
    [switch]$DryRunInstall,
    [ValidateRange(1,86400)][int]$TimeoutSeconds = 900,
    [datetime]$StartedAfterUtc = [datetime]::MinValue
)
$ErrorActionPreference = 'Stop'
if ($AllowDowngrade -and -not ($Install -or $DryRunInstall)) {
    throw '-AllowDowngrade requires -Install or -DryRunInstall.'
}
if ($OpenPage) {
    if (-not $PageUrl) { throw '-OpenPage requires -PageUrl.' }
    Start-Process $PageUrl
}
Write-Host 'Use the authenticated browser to click the exact APK once; an absent event is not a reason to click again.'
$findArgs = @{ FileName=$FileName; TimeoutSeconds=$TimeoutSeconds; StartedAfterUtc=$StartedAfterUtc }
if ($DownloadDirs) { $findArgs.DownloadDirs = $DownloadDirs }
$findOutput = & (Join-Path $PSScriptRoot 'find_apk_download.ps1') @findArgs
$findOutput | Write-Output
$apkLine = $findOutput | Where-Object { $_ -like 'APK_PATH=*' } | Select-Object -Last 1
if (-not $apkLine) { throw 'Monitor did not return APK_PATH.' }
if (-not ($Install -or $DryRunInstall)) {
    Write-Output 'INSTALL_STATUS=not-requested'
    return
}
$installArgs = @('-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $PSScriptRoot 'install_apk.ps1'),'-ApkPath',$apkLine.Substring(9))
if ($Serial) { $installArgs += @('-Serial',$Serial) }
if ($AllowDowngrade) { $installArgs += '-AllowDowngrade' }
if ($DryRunInstall) { $installArgs += '-DryRun' }
& powershell @installArgs
if ($LASTEXITCODE -ne 0) { throw "APK installation/check failed with exit code $LASTEXITCODE" }
