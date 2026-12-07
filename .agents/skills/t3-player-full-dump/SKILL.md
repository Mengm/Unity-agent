---
name: t3-player-full-dump
description: Capture a full Windows process dump on an unhandled exception in a T3 Launcher-started Player using bundled ProcDump. Use for T3 崩溃/闪退 Full Dump 采集 or as the process-dump step of GPU-hang investigations. Does not capture pure hangs or GPU execution history.
---

# T3 Player Full Dump

将 T3 Player 的未处理异常现场保存为完整进程转储，供上层 GPU-hang 排查流程分析。

## 入口与资源

- 玩家入口：[scripts/T3-FullDump.cmd](scripts/T3-FullDump.cmd)，右键以管理员身份运行。
- 实现：[scripts/Capture-T3FullDump.ps1](scripts/Capture-T3FullDump.ps1)，要求 ScriptPath 参数，优先通过 CMD 入口启动。
- 同目录 scripts/procdump64.exe：原工具包中的 ProcDump 11.0 x64，脚本使用前验证微软数字签名。
- GPU-hang 流程接入时读取 [references/gpu-hang-integration.md](references/gpu-hang-integration.md)。

运行文件已随 skill 保存，不依赖 Downloads 原目录。准备玩家工具包时，将 scripts 中上述三个文件复制到同一个独立目录，再按需压缩；不要只复制 CMD。

## 适用条件

先区分准备工具包、实际监控和分析已有 dump。创建或接入 skill 本身不意味着启动游戏监控。

本入口匹配 `ProjectT3.exe → Game.exe → Game.exe`，选择最后一层 Player，并检查创建时间；多个匹配实例时等待只保留目标实例。直接启动的 Game.exe、Editor、其他项目或不同 Launcher 结构不适用此自动入口，不能任取同名进程。

使用源码、符号路径或工程配置前遵循个人 AGENTS.md 的 registry 匹配流程；没有匹配时报告需要项目配置。T3 名称不能代替项目匹配。本采集工具不内置仓库路径。

## 执行

1. 沿用上层提供的游戏版本、复现动作和采集目的；缺少必要目标信息时再询问。
2. 在已授权的实际采集任务中，使用管理员交互终端运行 T3-FullDump.cmd。首次使用由工具显示微软许可并请求输入 Y，不代替用户绕过许可提示。入口有 Read-Host，不适合隐藏后台执行。
3. 通过 T3 Launcher 启动游戏，已开启的目标游戏可保留。脚本每 300 ms 查找进程；显示“已挂接”后复现，保持窗口打开。取消使用该监控控制台的 Ctrl+C，不通过杀死游戏取消。
4. 根据脚本打印的本次会话路径收集结果：`%LOCALAPPDATA%\T3\FullDumps\<时间戳>-<随机后缀>\`，不要混用旧 dump。
5. 交回 .dmp、procdump.log、procdump.stderr.log 的绝对路径，及实际 PID/可执行文件路径、采集时间、异常码、大小、复现结果。未获得的信息明确标注。

核心命令为 `procdump64.exe -accepteula -ma -e <PID> <输出目录>`。-ma 请求完整进程内存；-e 仅在未处理异常时触发，没有启用 first-chance、窗口无响应或进程退出触发。

脚本检查日志完成标记、dump 签名、完整内存标记和异常流，并显示异常码。这是采集完整性初检，不代表调试器已解析成功或找到根因。某些未采集分支可正常返回，不能只凭退出码判断成功。

## GPU-hang 证据边界

- GPU hang 后发生未处理异常时，此入口可补充 CPU 线程和进程内存现场。
- 纯卡死、TDR/设备丢失但异常被处理、主动退出或强制结束，当前配置可能没有 dump。反馈“未触发”，不能据此排除 GPU hang，也不要无期限重复等待。
- 本 skill 没有纯 hang 的即时快照入口。需要手动 hang dump 时，交回上层选择相应采集流程；这种无异常快照不能套用这里必须有异常流的成功标准。
- Full Dump 是用户态进程现场，不是 GPU 显存、GPU 指令轨迹或 RenderDoc 帧捕获。DRED、Aftermath 等证据由上层关联；不能仅从 CPU 等待栈认定 GPU 根因。
- 分析需要对应构建的二进制和 PDB。dump 可能较大并含进程内数据，按用户指定方式交付，不自动上传。

## 兼容性与失败处理

随附 EXE 为 x64。ARM64 分支选择 procdump64a.exe，当前包未包含它。缺少本机架构工具时，脚本仅在其 Windows 版本检查通过后尝试微软官方下载并验证签名。离线或下载失败应保留错误与日志，不关闭签名验证或静默替换版本。脚本分支本身不能证明工具的实际平台支持。

挂接前游戏退出时，可根据当前复现任务重试；没有异常转储时，先检查日志和实际退出方式，不声称成功。监控等待期间保持响应用户。
