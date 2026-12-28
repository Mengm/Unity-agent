$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'SplitFlow - Kerberos Login'
$sg = Join-Path $env:LOCALAPPDATA 'SGDevBox'
$bin = Join-Path $sg 'Kfw\Kerberos\bin'
$env:Path = "$bin;$env:Path"
$env:KRB5_CONFIG = Join-Path $sg 'krb5.ini'
$env:KRB5CCNAME = "FILE:$HOME\.ssh\sg-devbox-krb5cc"
$cfg = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'settings.json') | ConvertFrom-Json
$profileKey = "HKCU:\Software\SimonTatham\PuTTY\Sessions\$($cfg.Profile)"
$user = (Get-ItemProperty -LiteralPath $profileKey).UserName
if ($user -notmatch '^[A-Za-z0-9._-]+$') { throw 'Invalid Devbox login name.' }
Write-Host 'Only enter your password at the MIT Kerberos prompt. Typing is invisible.'
# Request a renewable ticket. The corporate KDC controls both limits.
& "$bin\kinit.exe" -F -l 24h -r 7d "$user@$($cfg.Realm)"
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Sign-in failed. Check the MIT error above. Do not type a password here.' -ForegroundColor Red
    Start-Sleep -Seconds 8
    exit 1
}
& "$bin\klist.exe" -s
if ($LASTEXITCODE -ne 0) { throw 'No valid Devbox login.' }
Write-Host 'Signed in. SplitFlow will resume automatically.' -ForegroundColor Green
