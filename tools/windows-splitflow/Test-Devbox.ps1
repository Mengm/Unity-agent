# Check the existing paired Devbox, not a fresh installation. No password prompts or service changes.
[CmdletBinding()]
param([string]$InstallDir = "$env:LOCALAPPDATA\SplitFlow", [switch]$WaitForLogin)
$ErrorActionPreference = 'Stop'
& "$PSScriptRoot\Install-Windows.ps1" -Check -InstallDir $InstallDir -NoShortcuts
$cfg = Get-Content -LiteralPath "$InstallDir\settings.json" -Encoding UTF8 -Raw | ConvertFrom-Json
$sg = Join-Path $env:LOCALAPPDATA 'SGDevBox'
$bin = Join-Path $sg 'Kfw\Kerberos\bin'
$client = Join-Path $sg 'plink.exe'
$envLocal = @{
    KRB5_CONFIG = (Join-Path $sg 'krb5.ini')
    KRB5CCNAME = "FILE:$HOME\.ssh\sg-devbox-krb5cc"
    PATH = "$bin;$env:Path"
}
function New-ClientInfo([string]$Exe, [string]$Arguments) {
    $info = [Diagnostics.ProcessStartInfo]::new($Exe, $Arguments)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    foreach ($name in $envLocal.Keys) { $info.EnvironmentVariables[$name] = $envLocal[$name] }
    return $info
}
function Has-Login {
    $check = [Diagnostics.Process]::Start((New-ClientInfo "$bin\klist.exe" '-s'))
    try {
        if (!$check.WaitForExit(5000)) { throw 'Kerberos status check timed out.' }
        return $check.ExitCode -eq 0
    } finally { $check.Dispose() }
}
if (!(Has-Login) -and $WaitForLogin) {
    $prompt = @(Get-Process kinit -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -eq "$bin\kinit.exe" -and $_.SessionId -eq [Diagnostics.Process]::GetCurrentProcess().SessionId
    })
    if ($prompt.Count -ne 1) { throw 'Open one SplitFlow sign-in window first.' }
    Write-Host 'Waiting for the existing local MIT login window to finish. No credentials are read.'
    if (!$prompt[0].WaitForExit(1800000)) { throw 'Login window is still open. No connection attempted.' }
}
if (!(Has-Login)) { throw 'BLOCKED: sign in via SplitFlow, then rerun this check. No connection attempted.' }
# Refuse profile drift even if the sign-in window was left open for a long time.
& "$PSScriptRoot\Install-Windows.ps1" -Check -InstallDir $InstallDir -NoShortcuts
if ($cfg.Profile -cne 'SGDevBox-Desktop' -or !$cfg.Pins.Count) { throw 'Unexpected profile.' }
$arguments = '-batch -T -noagent -a -x -noshare'
foreach ($pin in $cfg.Pins) {
    if ($pin -cnotmatch '^SHA256:[A-Za-z0-9+/]{43}$') { throw 'Invalid public pin format.' }
    $arguments += ' -hostkey ' + $pin
}
$arguments += ' SGDevBox-Desktop bash -seuo pipefail'
$script = @'
umask 077
stage=$(mktemp -d /tmp/splitflow-check.XXXXXXXX)
trap 'rm -f -- "$stage/install-devbox.sh" "$stage/splitflow.service" "$stage/devbox-config.py"; rmdir "$stage"' EXIT
'@
foreach ($name in 'install-devbox.sh','splitflow.service','devbox-config.py') {
    $content = [IO.File]::ReadAllText((Join-Path $PSScriptRoot $name)).Replace("`r`n","`n")
    if ($content.Contains('__SF_FILE_END__')) { throw 'Unexpected check input' }
    $script += "`ncat > `"`$stage/$name`" <<'__SF_FILE_END__'`n" + $content.TrimEnd("`n") + "`n__SF_FILE_END__`n"
}
$script += @'
bash "$stage/install-devbox.sh" --preview
bash "$stage/install-devbox.sh" --check
systemctl show splitflow.service -p ActiveState -p SubState -p NRestarts
'@
$info = New-ClientInfo $client $arguments
$info.RedirectStandardInput = $true
$proc = [Diagnostics.Process]::Start($info)
try {
    $raw = [Text.Encoding]::UTF8.GetBytes(($script + "`n").Replace("`r`n","`n"))
    $proc.StandardInput.BaseStream.Write($raw,0,$raw.Length)
    $proc.StandardInput.Close()
    if (!$proc.WaitForExit(60000)) { $proc.Kill(); throw 'Devbox check timed out.' }
    if ($proc.ExitCode -ne 0) { throw "Devbox check failed: $($proc.ExitCode)" }
    'PASS: Devbox preview and live installation check (not a fresh install)'
} finally { $proc.Dispose() }
