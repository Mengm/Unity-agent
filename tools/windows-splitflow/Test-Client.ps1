# Run only with the installed tray closed. This never stops a pre-existing instance.
param([string]$InstallDir = "$env:LOCALAPPDATA\SplitFlow")
$ErrorActionPreference = 'Stop'
$exe = Join-Path $InstallDir 'SplitFlow.exe'
if (Get-Process SplitFlow -ErrorAction SilentlyContinue) { throw 'Exit your existing tray first.' }
function Listeners {
    Get-NetTCPConnection -State Listen | Where-Object LocalPort -in 17891,17892
}
function Ready {
    return (Start-Process $exe -ArgumentList '--ready' -PassThru -Wait).ExitCode -eq 0
}
function Wait-State([bool]$Expected, [int]$Seconds) {
    $end = (Get-Date).AddSeconds($Seconds)
    do {
        if ($tray.HasExited) { throw 'Test tray exited early.' }
        if ((Ready) -eq $Expected) { return }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $end)
    throw "Timed out waiting for ready=$Expected"
}
if ((Listeners) -or (Ready)) { throw 'Conflicting local process.' }
$tray = Start-Process $exe -ArgumentList '--connect' -PassThru
try {
    Wait-State $true 55
    $sockets = @(Listeners)
    # Plink can open ::1 in addition to 127.0.0.1. Neither may be a wildcard or a LAN address.
    if (@($sockets | Where-Object { ![Net.IPAddress]::IsLoopback([Net.IPAddress]$_.LocalAddress) }).Count) { throw 'Non-loopback binding' }
    foreach ($port in 17891,17892) {
        if (@($sockets | Where-Object { $_.LocalPort -eq $port -and $_.LocalAddress -eq '127.0.0.1' }).Count -ne 1) { throw "Missing IPv4 listener: $port" }
    }
    $ssh = Get-CimInstance Win32_Process -Filter "Name='plink.exe' AND ParentProcessId=$($tray.Id)"
    if (@($ssh).Count -ne 1 -or @($sockets | Where-Object { $_.LocalPort -eq 17891 -and $_.OwningProcess -ne $ssh.ProcessId }).Count) { throw 'Unexpected SSH owner' }
    'PASS: both listeners bound only to loopback'
    & "$InstallDir\agy.cmd" --version
    if ($LASTEXITCODE -ne 0) { throw 'AGY wrapper failed' }
    'PASS: AGY wrapper started'
    # This process belongs exclusively to the test instance. Simulate the SSH link closing.
    $child = Get-Process -Id $ssh.ProcessId
    if ($child.Path -ne "$env:LOCALAPPDATA\SGDevBox\plink.exe" -or $tray.HasExited) { throw 'Wrong SSH client' }
    $child.Kill()
    Wait-State $false 12
    if (Listeners) { throw 'Stale listener after loss' }
    'PASS: loss cleared readiness and stopped the local gateway'
} finally {
    if (!$tray.HasExited) { $tray.Kill(); [void]$tray.WaitForExit(5000) }
}
$test = Start-Process $exe -ArgumentList '--test' -Wait -PassThru
if ($test.ExitCode -ne 0 -or (Listeners) -or (Ready)) { throw 'Reconnect or cleanup failed' }
'PASS: reconnected, verified both public HTTPS APIs, then released both ports'
