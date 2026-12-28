@echo off
setlocal DisableDelayedExpansion
start "" /b /wait "%~dp0SplitFlow.exe" --ensure
if errorlevel 1 (
  >&2 echo SplitFlow connection failed. Check Kerberos and the SplitFlow tray. No fallback.
  exit /b 1
)
set "HTTP_PROXY=http://127.0.0.1:17892"
set "HTTPS_PROXY=%HTTP_PROXY%"
set "NO_PROXY=localhost,127.0.0.1,::1,.byted.org,.bytedance.net,.bytedance.com"
"%LOCALAPPDATA%\agy\bin\agy.exe" %*
exit /b %ERRORLEVEL%
