@echo off
setlocal
set "script=%~dp0scripts\setup_orca.py"
if "%~1"=="" goto check
if /i "%~1"=="--apply" goto apply
if /i "%~1"=="--check" goto python
if /i "%~1"=="--help" goto python
echo Usage: %~nx0 [--check ^| --apply] [--group-only] [--workspace PATH] [--orca PATH]
exit /b 2

:check
python -X utf8 -B "%script%" --check
exit /b %errorlevel%

:apply
where uv.exe >nul 2>&1
if errorlevel 1 goto python
uv run --no-project --with pywinauto==0.6.9 --with psutil python -X utf8 -B "%script%" %*
exit /b %errorlevel%

:python
python -X utf8 -B "%script%" %*
exit /b %errorlevel%
