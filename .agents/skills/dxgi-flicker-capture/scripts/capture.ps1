param(
    [Parameter(Mandatory)][ValidateSet('Start','Status','Stop')][string]$Action,
    [Parameter(Mandatory)][string]$OutDir,
    [string]$Python,
    [ValidateRange(0.1,86400)][double]$SegmentSeconds = 60,
    [ValidateRange(0,31536000)][double]$Seconds = 0,
    [ValidateRange(0,32)][int]$OutputIndex = 0,
    [switch]$Synthetic
)
$ErrorActionPreference = 'Stop'
$captureDir = [IO.Path]::GetFullPath($OutDir)
$statusPath = Join-Path $captureDir 'status.json'
$instancePath = Join-Path $captureDir 'capture-instance.json'

function Read-CaptureStatus {
    if (Test-Path -LiteralPath $statusPath) {
        return Get-Content -Raw -LiteralPath $statusPath | ConvertFrom-Json
    }
    return $null
}
function Get-CaptureProcess($instance) {
    $candidate = Get-Process -Id $instance.pid -ErrorAction SilentlyContinue
    if ($null -eq $candidate) { return $null }
    $expected = ([datetime]$instance.process_start_utc).ToUniversalTime()
    if ([math]::Abs(($candidate.StartTime.ToUniversalTime() - $expected).TotalSeconds) -gt 0.1) { return $null }
    return $candidate
}

if ($Action -eq 'Start') {
    if (-not $Python) {
        # No interpreter fixed here: pick the first one that can import av/numpy/PIL.
        $Python = & (Join-Path $PSScriptRoot 'resolve-python.ps1')
        if (-not $Python) { throw 'No Python interpreter with av/numpy/PIL. Run scripts\resolve-python.ps1 -Bootstrap.' }
    }
    $pythonCommand = Get-Command $Python -CommandType Application -ErrorAction Stop
    $pythonPath = $pythonCommand.Source
    if ((Test-Path -LiteralPath $captureDir) -and @(Get-ChildItem -LiteralPath $captureDir -Force).Count -gt 0) {
        throw 'Use a new or empty output directory.'
    }
    New-Item -ItemType Directory -Path $captureDir -Force | Out-Null
    $captureScript = Join-Path $PSScriptRoot 'record-dxgi-continuous.py'
    $culture = [Globalization.CultureInfo]::InvariantCulture
    $captureArguments = @('--out-dir', $captureDir,
        '--segment-seconds', $SegmentSeconds.ToString($culture), '--seconds', $Seconds.ToString($culture),
        '--output-index', $OutputIndex.ToString($culture))
    if ($Synthetic) { $captureArguments += '--synthetic' }
    # close_fds in the helper prevents a detached child from retaining the caller's pipes.
    $launchResult = & $pythonPath (Join-Path $PSScriptRoot 'launch-capture.py') @captureArguments
    if ($LASTEXITCODE -ne 0) { throw 'Detached recorder launch failed.' }
    $launched = $launchResult | ConvertFrom-Json
    $captureProcess = Get-Process -Id $launched.pid -ErrorAction Stop
    $instance = [ordered]@{pid=$captureProcess.Id; process_start_utc=$captureProcess.StartTime.ToUniversalTime().ToString('o');
        python=$pythonPath; script=$captureScript; directory=$captureDir; stop_file=(Join-Path $captureDir 'STOP')}
    $instance | ConvertTo-Json | Set-Content -LiteralPath $instancePath -Encoding utf8
    $deadline = [datetime]::UtcNow.AddSeconds(15)
    do {
        $captureStatus = Read-CaptureStatus
        if ($captureStatus -and $captureStatus.state -ne 'error' -and $captureStatus.total_frames -gt 0) {
            $captureStatus | ConvertTo-Json -Depth 4
            exit 0
        }
        $captureProcess.Refresh()
        if ($captureProcess.HasExited) {
            throw ('Recorder exited before startup completed. ' + (Get-Content -Raw -LiteralPath (Join-Path $captureDir 'error.log')))
        }
        Start-Sleep -Milliseconds 200
    } while ([datetime]::UtcNow -lt $deadline)
    throw "No recording heartbeat within 15 seconds. Process may still be running; inspect $captureDir before retrying."
}

if (-not (Test-Path -LiteralPath $instancePath)) { throw 'No capture-instance.json in this output directory.' }
$instance = Get-Content -Raw -LiteralPath $instancePath | ConvertFrom-Json
if ($Action -eq 'Stop') {
    New-Item -ItemType File -Path (Join-Path $captureDir 'STOP') -Force | Out-Null
    $deadline = [datetime]::UtcNow.AddSeconds(30)
    do {
        $captureProcess = Get-CaptureProcess $instance
        $captureStatus = Read-CaptureStatus
        if ($null -eq $captureProcess) {
            if ($captureStatus -and $captureStatus.state -eq 'stopped') {
                $captureStatus | ConvertTo-Json -Depth 4
                exit 0
            }
            throw 'Recorder is not running but no successful stopped status exists. Inspect error.log and segment metadata.'
        }
        Start-Sleep -Milliseconds 200
    } while ([datetime]::UtcNow -lt $deadline)
    throw 'Graceful stop requested but recorder has not exited within 30 seconds. Do not treat the last MP4 as finalized.'
}
$captureStatus = Read-CaptureStatus
[ordered]@{process_running=($null -ne (Get-CaptureProcess $instance));status=$captureStatus;
    error_log=(Join-Path $captureDir 'error.log')} | ConvertTo-Json -Depth 5
