@echo off
REM Build unity_lmdb_dump.exe from Unity's vendored OpenLDAP LMDB sources.
REM Output: %~dp0unity_lmdb_dump.exe
REM
REM Usage: build-mdb_dump.bat [Unity source root]. Requires x64 MSVC.

setlocal
if not "%~1"=="" set "UNITY_SOURCE_ROOT=%~f1"
if not defined UNITY_SOURCE_ROOT (
  echo Pass the Unity source root as argument 1 or set UNITY_SOURCE_ROOT.
  exit /b 1
)
set "SRC=%UNITY_SOURCE_ROOT%\External\LMDB"
set "OUT=%~dp0"
if defined VCVARS goto init_msvc
if defined VSCMD_VER if /i "%VSCMD_ARG_TGT_ARCH%"=="x64" goto check_source
if defined VSINSTALLDIR set "VCVARS=%VSINSTALLDIR%\VC\Auxiliary\Build\vcvars64.bat"
if defined VCVARS goto init_msvc
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if exist "%VSWHERE%" for /f "usebackq delims=" %%I in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VCVARS=%%I\VC\Auxiliary\Build\vcvars64.bat"
:init_msvc
if not exist "%VCVARS%" (
  echo Set VCVARS to vcvars64.bat or use an x64 Developer Command Prompt.
  exit /b 1
)
call "%VCVARS%" >nul || ( echo vcvars64 failed & exit /b 1 )

:check_source
if not exist "%SRC%\mdb.c" (
  echo ERROR: LMDB sources not found at "%SRC%"
  exit /b 1
)

pushd "%OUT%"

echo Building unity_lmdb_dump.exe...
cl /nologo /O2 /MT /W2 /D_CRT_SECURE_NO_WARNINGS /Fe:unity_lmdb_dump.exe ^
   /I"%SRC%" ^
   unity_lmdb_dump.c "%SRC%\mdb.c" "%SRC%\midl.c" ^
   ntdll.lib advapi32.lib /link /INCREMENTAL:NO
if errorlevel 1 ( echo build failed & popd & exit /b 1 )

del /q *.obj 2>nul

echo.
echo Built:
dir /b unity_lmdb_dump.exe

popd
endlocal
