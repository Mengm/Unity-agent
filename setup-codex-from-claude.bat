@echo off
setlocal
if /i "%~1"=="--orca" goto orca
if /i "%~1"=="--orca-all" goto orca
if /i "%~1"=="--orca-check" goto orca
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0.agents\skills\scripts\link-shared-skills.ps1"
if errorlevel 1 exit /b %errorlevel%
python -X utf8 -B "%~dp0scripts\generate_agents.py" %*
if errorlevel 1 exit /b %errorlevel%
echo To provision the local discussion group, run "%~nx0" --orca
exit /b 0

:orca
if not "%~2"=="" exit /b 2
set "script=%~dp0scripts\setup_orca.py"
if /i "%~1"=="--orca-check" goto check
set "roles="
if /i "%~1"=="--orca-all" set "roles=--all-bots"
where uv.exe >nul 2>&1
if errorlevel 1 goto python
uv run --no-project --with pywinauto==0.6.9 --with psutil python -X utf8 -B "%script%" --apply %roles%
exit /b %errorlevel%

:python
python -X utf8 -B "%script%" --apply %roles%
exit /b %errorlevel%

:check
python -X utf8 -B "%script%" --check
exit /b %errorlevel%
