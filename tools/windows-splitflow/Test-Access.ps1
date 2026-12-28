# Non-disruptive: never starts/stops the tray, changes networks, or closes other clients.
[CmdletBinding()]
param(
    [string]$InstallDir = "$env:LOCALAPPDATA\SplitFlow",
    [switch]$HomeWithCorpLink,
    [switch]$RunModel,
    [switch]$ObserveDesktop
)
$ErrorActionPreference = 'Stop'
$cfg = Get-Content -LiteralPath (Join-Path $InstallDir 'settings.json') -Raw -Encoding UTF8 | ConvertFrom-Json
function Check-Route {
    $route = Find-NetRoute -RemoteIPAddress $cfg.Host | Where-Object DestinationPrefix | Select-Object -First 1
    if (!$route) { throw 'Devbox route unavailable.' }
    $adapter = Get-NetAdapter -InterfaceIndex $route.InterfaceIndex -IncludeHidden
    $vpn = $adapter.Status -eq 'Up' -and ($adapter.Name + ' ' + $adapter.InterfaceDescription) -match 'CorpLink'
    Write-Host "Devbox via active CorpLink adapter: $vpn"
    if ($HomeWithCorpLink -and !$vpn) { throw 'BLOCKED: the Devbox route is not on an active CorpLink adapter. No home-network pass.' }
    return $route.InterfaceIndex
}
$initialRoute = Check-Route
$tray = Get-Process -Name SplitFlow | Where-Object Path -eq (Join-Path $InstallDir 'SplitFlow.exe')
if (@($tray).Count -ne 1 -or (Start-Process $tray.Path -ArgumentList '--ready' -Wait -PassThru).ExitCode -ne 0) { throw 'Connect this SplitFlow installation first.' }
function Child-Listener($file, $port) {
    $listener = Get-NetTCPConnection -LocalAddress '127.0.0.1' -State Listen -LocalPort $port
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    if ($process.Name -ne $file -or $process.ParentProcessId -ne $tray.Id) { throw "Unexpected listener on $port" }
    return $process.ProcessId
}
$sshId = Child-Listener 'plink.exe' 17891
$gatewayId = Child-Listener 'sing-box.exe' 17892
if (!(Get-NetTCPConnection -OwningProcess $sshId -State Established -RemoteAddress $cfg.Host -RemotePort 22)) { throw 'No SSH connection to configured Devbox.' }
$curl = Join-Path $env:SystemRoot 'System32\curl.exe'
foreach ($url in 'https://accounts.google.com/.well-known/openid-configuration','https://generativelanguage.googleapis.com/$discovery/rest?version=v1beta') {
    $code = & $curl -q -sS --max-time 20 --proxy 'http://127.0.0.1:17892' --noproxy 'localhost,127.0.0.1' -o NUL -w '%{http_code}' $url
    if ($LASTEXITCODE -ne 0 -or $code -ne '200') { throw "Public API check failed: $code" }
    Write-Host "PASS: $(([uri]$url).Host) HTTP $code"
}
if ($RunModel) {
    # Only the fixed synthetic request is sent. Neither prompts from disk nor project files are supplied.
    $work = Join-Path ([IO.Path]::GetTempPath()) ('splitflow-check-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    $nonce = 'OK-' + [guid]::NewGuid().ToString('N').Substring(0,8)
    $cmd = Join-Path $InstallDir 'agy.cmd'
    $si = [Diagnostics.ProcessStartInfo]::new()
    $si.FileName = $env:ComSpec
    $si.Arguments = '/d /s /c ""' + $cmd + '" --disable-slash-commands --print-timeout 75s --print "No tools or files. Respond with exactly ' + $nonce + '""'
    $si.WorkingDirectory = $work
    $si.UseShellExecute = $false
    $si.CreateNoWindow = $true
    $si.RedirectStandardOutput = $true
    $si.RedirectStandardError = $true
    $si.RedirectStandardInput = $true
    $process = [Diagnostics.Process]::Start($si)
    $process.StandardInput.Close()
    $stdout = $process.StandardOutput.ReadToEndAsync()
    $stderr = $process.StandardError.ReadToEndAsync()
    $agyPath = $false; $sgPath = $false
    try {
        $deadline = [DateTime]::UtcNow.AddSeconds(100)
        while (!$process.WaitForExit(75)) {
            if ([DateTime]::UtcNow -gt $deadline) { throw 'AGY timed out; no successful result.' }
            if ($agyPath -and $sgPath) { continue }
            $conns = Get-NetTCPConnection -RemoteAddress 127.0.0.1 -RemotePort 17891,17892 -State Established -ErrorAction SilentlyContinue
            foreach ($c in $conns) {
                if ($c.RemotePort -eq 17891 -and $c.OwningProcess -eq $gatewayId) { $sgPath = $true }
                if ($c.RemotePort -eq 17892 -and !$agyPath) {
                    $a = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction SilentlyContinue
                    if ($a.Name -eq 'agy.exe' -and $a.ParentProcessId -eq $process.Id) { $agyPath = $true }
                }
            }
        }
        $answer = $stdout.GetAwaiter().GetResult().Trim()
        $err = $stderr.GetAwaiter().GetResult()
        $match = $answer -ceq $nonce
        Write-Host "AGY CLI: exit=$($process.ExitCode) exactReply=$match appToGateway=$agyPath gatewayToSSH=$sgPath"
        if (!$match -or $process.ExitCode -ne 0) {
            $categories = [regex]::Matches("$err $answer",'(?i)timeout|failed|error|unsupported|invalid|proxyconnect|unauthenticated|permission_denied|location_not_eligible|quota|unavailable|not logged in|sign in|\b[45]\d\d\b') | ForEach-Object Value | Sort-Object -Unique
            throw "No verified model reply. Diagnostics: $($categories -join ', ')"
        }
        if (!$agyPath -or !$sgPath) { throw 'Model replied but route evidence is incomplete.' }
    } finally {
        $process.Dispose()
        # A CLI helper can retain the working directory for a moment after the reply.
        for ($attempt = 0; $attempt -lt 8; $attempt++) {
            if (Get-ChildItem -LiteralPath $work -Force) { Write-Warning 'Test directory contains files; retained.'; break }
            try { [IO.Directory]::Delete($work); break }
            catch [IO.IOException] {
                if ($attempt -eq 7) { Write-Warning 'Test directory still in use; retained.'; break }
                Start-Sleep -Milliseconds 250
            }
        }
    }
}
if ($ObserveDesktop) {
    $desktop = @(Get-CimInstance Win32_Process -Filter "Name='Antigravity.exe'" | Where-Object {
        $_.ExecutablePath -eq "$env:LOCALAPPDATA\Programs\antigravity\Antigravity.exe" -and
        $_.CommandLine -match '(?:^|\s)--proxy-server=http://127\.0\.0\.1:17892(?:\s|$)' -and $_.CommandLine -notmatch '--type='
    })
    if ($desktop.Count -ne 1) { throw 'BLOCKED: save work, exit the old Desktop process and launch Antigravity Desktop from SplitFlow.' }
    $nonce = 'OK-' + [guid]::NewGuid().ToString('N').Substring(0,8)
    Write-Host "In a new Desktop chat send: No tools or files. Reply only with $nonce"
    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    $seenApp = $false; $seenSSH = $false
    do {
        $family = @($desktop[0].ProcessId)
        $children = Get-CimInstance Win32_Process -Filter "Name='Antigravity.exe' OR Name='language_server.exe'"
        for ($depth = 0; $depth -lt 4; $depth++) {
            $next = @($children | Where-Object { $_.ParentProcessId -in $family -and $_.ProcessId -notin $family } | ForEach-Object ProcessId)
            if (!$next.Count) { break }
            $family += $next
        }
        foreach ($c in (Get-NetTCPConnection -RemoteAddress 127.0.0.1 -RemotePort 17891,17892 -State Established -ErrorAction SilentlyContinue)) {
            if ($c.RemotePort -eq 17892 -and $c.OwningProcess -in $family) { $seenApp = $true }
            if ($c.RemotePort -eq 17891 -and $c.OwningProcess -eq $gatewayId) { $seenSSH = $true }
        }
        if ($seenApp -and $seenSSH) { break }
        Start-Sleep -Milliseconds 300
    } while ([DateTime]::UtcNow -lt $deadline)
    if (!$seenApp -or !$seenSSH) { throw 'Desktop route evidence incomplete.' }
    if ((Read-Host 'Type the exact reply shown in the Desktop window, or press Enter if none') -cne $nonce) { throw 'Desktop reply not confirmed.' }
    Write-Host 'PASS: Desktop route observed; exact model reply confirmed by operator.'
}
if ((Check-Route) -ne $initialRoute -or $tray.HasExited) { throw 'Network or tray changed during validation.' }
if ($HomeWithCorpLink) { Write-Host 'CorpLink path verified. Home location must be confirmed by the operator.' }
if ($RunModel) { 'PASS: AGY CLI model reply (not Desktop or IDE)' }
if (!$RunModel -and !$ObserveDesktop) { 'PASS: connectivity only; no model request sent' }
