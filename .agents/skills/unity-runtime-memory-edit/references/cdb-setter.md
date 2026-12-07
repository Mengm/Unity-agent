# 主线程调用 setter

适用于裸写字段不能维护引擎状态的情形。官方语义见 [Microsoft .call 文档](https://learn.microsoft.com/en-us/windows-hardware/drivers/debuggercmds/-call--call-function-)。

## 预检

- `dbh <pdb> 'name Behaviour::SetEnabled'` 验证函数；非侵入式 `x UnityPlayer!*Behaviour::SetEnabled*` 获取活进程地址。
- `dt UnityPlayer!Camera`、`dt UnityPlayer!GameObject` 核对字段；通过当前相机容器、PPtr instance ID 和 Object 的 ID 映射表解析 Camera 指针。对象表容器布局也需核对。
- 无对象地址的 `dt` 输出用于查看类型；静态成员显示的 `(null)` 不能代替实际内存读取。用符号地址的 `dq` 或明确的实时表达式核实当前对象表指针。
- 读取 Camera 的 GameObject 名称，区分 UICamera / MainCamera；记录 `m_Enabled`、`m_IsAdded`。地址与偏移不是跨版本 ABI。
- 检查 setter 源码或反汇编，选择可安全执行操作的主线程位置。2026-10-20 的 game.exe 实例在 `RenderManager::UpdateAllRenderers` 入口调用 `Behaviour::SetEnabled` 成功；这只是定位线索，其他版本仍需核实调用点和不变量。

## 命令序列

把占位符换成已验证的具体数值。十六进制 C++ 参数带 `0x` 前缀。以下是分阶段交互步骤，不能将整段作为无条件 `-cf` 脚本运行：

```text
.reload /f UnityPlayer.dll
bp /1 <safe-main-thread-address>
g
.if (@rip != <safe-main-thread-address>) { qd }
```

确认实际命中预定断点、目标对象身份仍然一致，再单独提交：

```text
.call /v <setter-address>(0x<object-pointer>, 0)
```

只有输出确认 `Thread is set up for call`、参数与原型正确，才继续：

```text
g
db <verified-field-address> L2
qd
```

第一个 `g` 在一次性断点停下，RIP 检查让 Ctrl+C 超时中断直接脱离，不在 break-in 辅助线程执行 setter。`.call` 首参为 this，第二个 `g` 执行函数并在返回时停下。`db ... L2` 仅用于已核实相邻两个 UInt8 字段的案例，其他类型用对应检查。

`.call` 的函数或参数解析错误时，不能继续执行后面的 `g`。执行前完成函数与参数预检；若遇到错误，确认没有 pending call，正常脱离。若已进入 `g` 且未建立调用，则 console break 后核实并脱离。不要强杀附加中的调试器。

自动化时，通过 DbgEng 或可靠的交互会话分阶段读取停止原因和命令结果。工具无法观察并控制中间状态时，先准备可复核命令并说明执行限制，不启动可能留下未完成调用的会话。

命令文件保持平铺，避免在 breakpoint 的双引号命令中嵌套 Windows 路径与 `$$><`。本次实测嵌套文件出现 Win32 error 2，平铺序列成功。

```powershell
$debugger = if ($env:CDB_PATH) { $env:CDB_PATH } else { (Get-Command cdb.exe -ErrorAction Stop).Source }
if (-not (Test-Path -LiteralPath $debugger -PathType Leaf)) { throw 'Check CDB_PATH' }
Start-Process -FilePath $debugger -Verb RunAs -WindowStyle Hidden `
  -ArgumentList @('-y', '<local-symbol-directory>', '-p', '<PID>',
                  '-logo', '<unique-log-path>', '-cf', '<verified-command-file>')
```

上面的 `-cf` 启动形式用于已预检且能独立脱离的 smoke / 只读 / tracepoint 命令文件；setter 用前述分阶段交互控制。先验证最小 `.printf "ATTACH_OK\n"` / `qd`。附加前备好超时中断通路；监视实际命中、call setup、返回、验证和 `qd`，不要把 Start-Process 成功当作修改成功。

## Console break

使用独立 helper 进程，以需要的权限调用以下 Win32 API：

1. `FreeConsole()` 让 helper 脱离自己的控制台。
2. `AttachConsole(cdbPid)`；失败则停止，不发送广播。
3. `SetConsoleCtrlHandler(NULL, TRUE)` 让 helper 忽略自身 Ctrl+C。
4. `GenerateConsoleCtrlEvent(CTRL_C_EVENT=0, groupId=0)`，仅在已连接该 CDB 控制台时发送。
5. 短暂等待后 `FreeConsole()`，结束 helper。

成功标准是日志推进到 `qd`、调试器退出、目标恢复。事件对该控制台的进程组广播，因此必须连接专用于本次 CDB 的控制台，不能对共享用户终端使用。

## 本次案例的验证结果

`UICamera` 经 `Behaviour::SetEnabled(this, 0)` 后 `m_Enabled=0`、`m_IsAdded=0`；`MainCamera` 两者保持 1。之后所有目标线程挂起计数为 0、game.exe 响应正常、CDB 数量为 0。复用方法，不能复用本次 PID、对象地址、模块基址或线程数量。
