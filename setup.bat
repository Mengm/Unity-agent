@echo off
setlocal
if not "%~2"=="" goto usage
set "mode=--dry-run"
if /i "%~1"=="--check-bot" set "mode=--check-bot"
if "%~1"=="" goto agents
if /i "%~1"=="--dry-run" goto agents
if /i "%~1"=="--check" set "mode=--check"
if /i "%~1"=="--apply" set "mode=--install"
if "%mode%"=="--dry-run" goto usage

:agents
set "runner=python"
python -B -c "import sys,yaml; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 goto run
set "runner=py -3"
%runner% -B -c "import sys,yaml; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 (
    echo Python 3.11+ with PyYAML is required. 1>&2
    exit /b 1
)
:run
%runner% -B -X utf8 "%~dp0scripts\install_links.py" --claude-agents --with-bot %mode%
exit /b %errorlevel%

:usage
echo Usage: setup.bat [--dry-run ^| --apply ^| --check ^| --check-bot]
echo Default: preview Claude roles and the configured Orca Bot finder. --check-bot checks the live Bot and finder.
if /i "%~1"=="--help" exit /b 0
exit /b 2
