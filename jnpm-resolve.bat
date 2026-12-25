@echo off
setlocal
chcp 65001 >nul
title JNPM Resolve
pushd "%~dp0" || (
    echo 无法进入 JNPM 启动目录。
    pause
    exit /b 1
)
echo 正在启动 JNPM 持续调度。请保持窗口打开，按 Ctrl+C 停止调度。
call ".\jnpm-local.cmd" resolve
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" (
    echo 本次启动已退出。若上方提示 dispatcher already running，已有调度器正在运行，无需重复启动。
    pause
)
exit /b %rc%
