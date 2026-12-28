<#
Runs one T3 Unity test invocation without asking a human to open the Editor.

Modes:
  Native    Unity.exe -batchmode -nographics -runNativeTests <Filter> -nativeTestsCategory <Categories>
  EditMode  Unity.exe -batchmode -runTests -testPlatform EditMode -testFilter <Filter> -testResults <Results>
  PlayMode  Unity.exe -batchmode -runTests -testPlatform PlayMode -testFilter <Filter> -testResults <Results>
  Editor    Starts the Editor through Project-T3\UnityStart_test_local.bat (or UnityStart_win.bat)
            for interactive checks; returns immediately after launch.

Paths come from parameters or environment; nothing is machine-specific:
  -Workspace    workspace root containing Project-T3, jnunity and .validation
                (default: T3_WORKSPACE, else current directory)
  -ProjectRoot  Unity project root (default: <Workspace>\Project-T3)
  -EngineRepo   engine checkout (default: <Workspace>\jnunity)

Examples:
  .\run-test.ps1 -Mode Native -Filter "AsyncUploadManager." -Log <workspace>\.validation\<task>\<check>\logs\run.log
  .\run-test.ps1 -Mode EditMode -Filter "JNGame.RenderPipeline.Rendering.RDGSubmissionBoundaryTests"
  .\run-test.ps1 -Mode Editor
#>
param(
    [ValidateSet('Native', 'EditMode', 'PlayMode', 'Editor')]
    [string]$Mode = 'EditMode',
    [string]$Engine = '',
    [string]$Filter = '',
    [string]$Categories = 'Unit Regression Integration',
    [string]$Log = '',
    [string]$Results = '',
    [int]$TimeoutMinutes = 120,
    [string]$Workspace = '',
    [string]$ProjectRoot = '',
    [string]$EngineRepo = ''
)

$ErrorActionPreference = 'Stop'
if (!$Workspace) { $Workspace = if ($env:T3_WORKSPACE) { $env:T3_WORKSPACE } else { (Get-Location).Path } }
if (!$ProjectRoot) { $ProjectRoot = Join-Path $Workspace 'Project-T3' }
if (!$EngineRepo) { $EngineRepo = Join-Path $Workspace 'jnunity' }
$Project = $ProjectRoot
$Client = Join-Path $Project 'client'
$Validation = Join-Path $Workspace '.validation\standalone'

function Resolve-Engine([string]$explicit) {
    if ($explicit) {
        if (!(Test-Path -LiteralPath $explicit)) { throw "Engine not found: $explicit" }
        return $explicit
    }
    $candidates = @(
        (Join-Path $EngineRepo 'build\WindowsEditor\x64\Release\Unity.exe'),
        (Join-Path $Project 'unity\WindowsEditor\Unity.exe')
    )
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c) { return $c }
    }
    throw 'No Unity.exe found. Pass -Engine <path to Unity.exe>.'
}

function Assert-ProjectFree {
    $lock = Join-Path $Client 'Temp\UnityLockfile'
    if (Test-Path -LiteralPath $lock) {
        throw "Project busy: $lock exists. Close the opened Editor first."
    }
}

if ($Mode -eq 'Editor') {
    $bat = Join-Path $Project 'UnityStart_test_local.bat'
    if (!(Test-Path -LiteralPath $bat)) { $bat = Join-Path $Project 'UnityStart_win.bat' }
    Assert-ProjectFree
    Start-Process -FilePath $bat -WorkingDirectory $Project | Out-Null
    Write-Output "Started $bat. Follow the Editor log under $Client\logs."
    exit 0
}

$engineExe = Resolve-Engine $Engine
Assert-ProjectFree
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
if (!$Log) { $Log = Join-Path $Validation "run-test-$stamp.log" }
New-Item -ItemType Directory -Path (Split-Path -Parent $Log) -Force | Out-Null
if (!$Results) { $Results = (Join-Path (Split-Path $Log) "run-test-$stamp.xml") }
New-Item -ItemType Directory -Path (Split-Path -Parent $Results) -Force | Out-Null
if ($Mode -ne 'Native' -and !$Filter) { throw "-Filter is required for $Mode." }

$common = @('-buildTarget', 'win64', '-projectPath', $Client, '-logFile', $Log)
$extra = switch ($Mode) {
    'Native' {
        if (!$Filter) { throw '-Filter is required for Native.' }
        @('-batchmode', '-nographics', '-runNativeTests', $Filter, '-nativeTestsCategory', $Categories)
    }
    default {
        @('-batchmode', '-runTests', '-testPlatform', $Mode, '-testFilter', $Filter, '-testResults', $Results)
    }
}

Write-Output ("Engine: {0}" -f $engineExe)
Write-Output ("Log:    {0}" -f $Log)
$unityArgs = $common + $extra
$proc = Start-Process -FilePath $engineExe -ArgumentList $unityArgs -WorkingDirectory $Project -PassThru -NoNewWindow
if (!$proc.WaitForExit($TimeoutMinutes * 60 * 1000)) {
    $proc.Kill()
    throw "Timed out after $TimeoutMinutes minutes. See $Log"
}
$code = $proc.ExitCode
Write-Output ("Exit:   {0}" -f $code)
if (Test-Path -LiteralPath $Log) {
    $failed = Select-String -LiteralPath $Log -Pattern '(?i)(FAILED|Exception|Error:)' | Select-Object -First 5
    if ($failed) { $failed | ForEach-Object { Write-Output $_.Line.Trim() } }
}
if ($Mode -ne 'Native') { Write-Output ("Results: {0}" -f $Results) }
exit $code
