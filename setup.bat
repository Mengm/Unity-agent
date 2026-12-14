@echo off
setlocal
if not "%~2"=="" goto usage
if /i "%~1"=="--check-bot" goto bot
set "mode=--dry-run"
if "%~1"=="" goto agents
if /i "%~1"=="--dry-run" goto agents
if /i "%~1"=="--check" set "mode=--check"
if /i "%~1"=="--apply" set "mode=--install"
if "%mode%"=="--dry-run" goto usage

:agents
python -B -X utf8 "%~dp0scripts\install_links.py" --claude-agents %mode%
exit /b %errorlevel%

:bot
python -B -X utf8 "%~dp0tools\jnpm-adapter\dispatcher.py" bot check
exit /b %errorlevel%

:usage
echo Usage: setup.bat [--dry-run ^| --apply ^| --check ^| --check-bot]
echo Default: preview Claude Code agent installation. --check-bot only checks an existing Orca Bot.
if /i "%~1"=="--help" exit /b 0
exit /b 2
