<#
Runs a T3 Engine test with one command instead of asking a human to open the Editor.

Modes:
  Native    Unity.exe -batchmode -nographics -runNativeTests <Filter> -nativeTestsCategory <Categories>
  EditMode  Unity.exe -batchmode -runTests -testPlatform EditMode -testFilter <Filter> -testResults <Results>
  Editor    Starts the Editor through Project-T3\UnityStart_test_local.bat (or UnityStart_win.bat)
            for interactive checks; returns immediately after launch.

Examples:
  .\run-test.ps1 -Mode Native -Filter "AsyncUploadManager. AsyncUploadTexture." -Log F:\T3-FullStack\.validation\mr1\native.log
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
    [int]$TimeoutMinutes = 120
)

$ErrorActionPreference = 'Stop'
$Project = 'F:\T3-FullStack\Project-T3'
$Client = Join-Path $Project 'client'

function Resolve-Engine([string]$explicit) {
    if ($explicit) {
        if (!(Test-Path -LiteralPath $explicit)) { throw "Engine not found: $explicit" }
        return $explicit
    }
    $candidates = @(
        'F:\jnunity\build\WindowsEditor\x64\Release\Unity.exe',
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
if (!$Log) { $Log = Join-Path $Client "logs\run-test-$stamp.log" }
if (!$Results) { $Results = (Join-Path (Split-Path $Log) "run-test-$stamp.xml") }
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
