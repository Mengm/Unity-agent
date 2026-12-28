<#
Builds the jnunity engine and optionally runs native tests in one command.

Paths come from parameters or environment; nothing is machine-specific:
  -Workspace    workspace root containing Project-T3 and jnunity (default: T3_WORKSPACE, else current directory)
  -EngineRepo   engine checkout (default: <Workspace>\jnunity)
  -ProjectRoot  Unity project root (default: <Workspace>\Project-T3)

Examples:
  .\jn-build-test.ps1 -Target editor
  .\jn-build-test.ps1 -Target editor -NativeFilter "AsyncUploadManager." -Log <workspace>\.validation\<task>\<check>\logs\run.log
  .\jn-build-test.ps1 -Target editor -JamTarget WinPlayerIL2CPPNoDevelopment -JamConfig master

Notes:
  - Only the editor target mapping (WinEditor -sCONFIG=release) is taken from the documented
    build command. Other targets must be passed explicitly with -JamTarget / -JamConfig.
  - The native test run needs the built editor Unity.exe. Pass -Engine to override the path.
#>
param(
    [ValidateSet('editor', 'custom')]
    [string]$Target = 'editor',
    [string]$JamTarget = '',
    [string]$JamConfig = 'release',
    [string]$NativeFilter = '',
    [string]$NativeCategories = 'Unit Regression Integration',
    [string]$Engine = '',
    [string]$Log = '',
    [int]$TimeoutMinutes = 180,
    [string]$Workspace = '',
    [string]$ProjectRoot = '',
    [string]$EngineRepo = ''
)

$ErrorActionPreference = 'Stop'
if (!$Workspace) { $Workspace = if ($env:T3_WORKSPACE) { $env:T3_WORKSPACE } else { (Get-Location).Path } }
if (!$EngineRepo) { $EngineRepo = Join-Path $Workspace 'jnunity' }
if (!$ProjectRoot) { $ProjectRoot = Join-Path $Workspace 'Project-T3' }
$Project = $ProjectRoot
$Client = Join-Path $Project 'client'

if ($Target -eq 'editor') {
    if (!$JamTarget) { $JamTarget = 'WinEditor' }
    if (!$Engine) { $Engine = Join-Path $EngineRepo 'build\WindowsEditor\x64\Release\Unity.exe' }
} else {
    if (!$JamTarget) { throw '-JamTarget is required for -Target custom.' }
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outDir = Join-Path $Workspace '.runs'
New-Item -ItemType Directory -Path $outDir -Force | Out-Null
$buildLog = if ($Log) { $Log } else { Join-Path $outDir "build-$stamp.log" }
New-Item -ItemType Directory -Path (Split-Path -Parent $buildLog) -Force | Out-Null

Write-Output ("Build: jam {0} -sCONFIG={1}" -f $JamTarget, $JamConfig)
$jam = Join-Path $EngineRepo 'jam.bat'
$buildArgs = @($JamTarget, "-sCONFIG=$JamConfig")
$proc = Start-Process -FilePath $jam -ArgumentList $buildArgs -WorkingDirectory $EngineRepo -PassThru -NoNewWindow -RedirectStandardOutput $buildLog -RedirectStandardError "$buildLog.err"
if (!$proc.WaitForExit($TimeoutMinutes * 60 * 1000)) {
    $proc.Kill()
    throw "Build timed out after $TimeoutMinutes minutes. See $buildLog"
}
$buildCode = $proc.ExitCode
Write-Output ("Build exit: {0}" -f $buildCode)
if ($buildCode -ne 0) {
    Select-String -LiteralPath $buildLog -Pattern '(?i)(error|fatal)' | Select-Object -First 10 | ForEach-Object { Write-Output $_.Line.Trim() }
    exit $buildCode
}

if (!$NativeFilter) {
    Write-Output 'No -NativeFilter given; build only.'
    exit 0
}

if (!(Test-Path -LiteralPath $Engine)) { throw "Engine not found: $Engine" }
$lock = Join-Path $Client 'Temp\UnityLockfile'
if (Test-Path -LiteralPath $lock) { throw "Project busy: $lock exists. Close the opened Editor first." }

$testLog = Join-Path (Split-Path -Parent $buildLog) "native-$stamp.log"
$unityArgs = @('-batchmode', '-nographics', '-runNativeTests', $NativeFilter, '-nativeTestsCategory', $NativeCategories, '-logFile', $testLog)
Write-Output ("Test:  {0}" -f $NativeFilter)
$test = Start-Process -FilePath $Engine -ArgumentList $unityArgs -WorkingDirectory $Project -PassThru -NoNewWindow
if (!$test.WaitForExit($TimeoutMinutes * 60 * 1000)) {
    $test.Kill()
    throw "Native tests timed out after $TimeoutMinutes minutes. See $testLog"
}
$testCode = $test.ExitCode
Write-Output ("Test exit: {0}" -f $testCode)
if (Test-Path -LiteralPath $testLog) {
    Select-String -LiteralPath $testLog -Pattern '(?i)(FAILED|Exception|Error:)' | Select-Object -First 5 | ForEach-Object { Write-Output $_.Line.Trim() }
}
exit $testCode
