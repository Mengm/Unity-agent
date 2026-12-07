@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0.agents\skills\scripts\link-shared-skills.ps1"
if errorlevel 1 exit /b %errorlevel%
python -X utf8 -B "%~dp0scripts\generate_agents.py" %*
exit /b %errorlevel%
