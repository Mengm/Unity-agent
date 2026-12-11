@echo off
setlocal
if not "%~2"=="" exit /b 2
if /i "%~1"=="--orca" "%~dp0setup-orca.bat" --apply --group-only
if /i "%~1"=="--orca-all" "%~dp0setup-orca.bat" --apply
if /i "%~1"=="--orca-check" "%~dp0setup-orca.bat" --check --group-only
echo Use setup-orca.bat for Orca or scripts/install_links.py for client junctions.
exit /b 2
