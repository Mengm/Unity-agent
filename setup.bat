@echo off
setlocal
if not "%~3"=="" goto usage
if not "%~2"=="" if /i not "%~2"=="--skip-cli" goto usage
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
set "links_result=%errorlevel%"
if "%mode%"=="--check-bot" exit /b %links_result%
if /i "%~2"=="--skip-cli" exit /b %links_result%
if not "%links_result%"=="0" if not "%mode%"=="--check" exit /b %links_result%
%runner% -B -X utf8 "%~dp0scripts\setup_cli.py" %mode%
if not "%links_result%"=="0" exit /b %links_result%
exit /b %errorlevel%

:usage
echo Usage: setup.bat [--dry-run ^| --apply ^| --check] [--skip-cli]
echo Preview Claude roles, the Orca finder, bytedcli and lark-cli. --apply installs missing tools and signs in.
echo --check verifies login. Add --skip-cli for local setup only. --check-bot checks only the live Bot and finder.
if /i "%~1"=="--help" exit /b 0
exit /b 2
