@echo off
setlocal
set "here=%~dp0"
set "mode="
set "skipcli="
set "adopt="

:parse
if "%~1"=="" goto parsed
if /i "%~1"=="--dry-run" (set "mode=--dry-run") else if /i "%~1"=="--check" (set "mode=--check") else if /i "%~1"=="--apply" (set "mode=--install") else if /i "%~1"=="--check-bot" (set "mode=--check-bot") else if /i "%~1"=="--skip-cli" (set "skipcli=1") else if /i "%~1"=="--adopt" (set "adopt=1") else goto usage
shift
goto parse

:parsed
if not defined mode set "mode=--dry-run"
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
set "extra="
if defined adopt set "extra=--adopt"
%runner% -B -X utf8 "%here%scripts\install_links.py" --with-bot %extra% %mode%
set "links_result=%errorlevel%"
if "%mode%"=="--check-bot" exit /b %links_result%
if defined skipcli exit /b %links_result%
if not "%links_result%"=="0" if not "%mode%"=="--check" exit /b %links_result%
%runner% -B -X utf8 "%here%scripts\setup_cli.py" %mode%
if not "%links_result%"=="0" exit /b %links_result%
exit /b %errorlevel%

:usage
echo Usage: setup.bat [--dry-run ^| --apply ^| --check] [--skip-cli] [--adopt]
echo Preview and install roles, instructions and shared skills for Claude Code, Codex, Gemini CLI and Antigravity.
echo --apply installs missing CLIs and signs in. --check verifies. Add --skip-cli for local setup only.
echo --adopt backs up reviewed conflicts before linking. --check-bot checks only the live Bot and finder.
if "%~1"=="" exit /b 2
if /i "%~1"=="--help" exit /b 0
exit /b 2
