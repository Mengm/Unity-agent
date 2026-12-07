@echo off
setlocal DisableDelayedExpansion
set "T3_FULLDUMP_SOURCE=%~dp0Capture-T3FullDump.ps1"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -Command "$p=$env:T3_FULLDUMP_SOURCE; if (-not [IO.File]::Exists($p)) { Write-Host 'Extract both files into the same folder, then run this command again.'; [void](Read-Host 'Press Enter to close'); exit 1 }; & ([scriptblock]::Create([IO.File]::ReadAllText($p))) $p"
exit /b %errorlevel%
