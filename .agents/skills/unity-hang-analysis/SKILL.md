---
name: unity-hang-analysis
version: 1.0.0
description: "分析 Unity Editor 进程卡死/挂起问题。当用户反映 Unity 进程 CPU 极低但无响应、界面点击无反应、进程 Not Responding 时使用。"
metadata:
  platform: windows
  requires:
    bins: ["powershell", "python"]
    optional: ["WinDbg Preview (Microsoft Store)"]
---

# Unity 进程卡死分析

## 总体流程

```
1. 确认进程状态（Responding=False？）
2. 读 Editor.log 末尾（找卡住前最后一条操作）
3. 生成 minidump（Python + ctypes，需要管理员提权）
4. 用 cdb.exe 加载 dump，分析线程栈
5. 识别死锁模式
6. 在日志/代码里找根因触发点
```

---

## Step 1：确认进程状态

```powershell
Get-Process Unity -ErrorAction SilentlyContinue |
  Select-Object Id, CPU, WorkingSet, Responding, Threads |
  Format-List
```

关键指标：
- `Responding: False` → 主线程卡死
- `CPU` 极低（< 1%）→ 不是死循环，是阻塞等待

查所有线程等待原因：
```powershell
(Get-Process -Id <PID>).Threads |
  Select-Object Id, ThreadState, WaitReason |
  Sort-Object WaitReason | Format-Table
```

典型卡死特征：所有线程 `WaitReason: UserRequest`（即 WaitForSingleObject）。

---

## Step 2：读 Editor.log

从目标进程的 `-projectPath`、`-logFile` 和项目配置确认实际路径。将 `$ProjectDir` 设为包含 Assets 的工程目录，`$EditorLog` 优先采用进程明确指定的文件。没有显式日志路径时，核对项目和当前用户下的候选文件是否属于本次会话。`$RunDir` 使用本次调查的独立输出目录。

```powershell
if (-not $EditorLog) {
  $candidates = @((Join-Path $ProjectDir 'logs/Editor.log'), (Join-Path $env:LOCALAPPDATA 'Unity/Editor/Editor.log'))
  $candidates | Where-Object { Test-Path -LiteralPath $_ } | ForEach-Object { Get-Item -LiteralPath $_ }
  # 核实后将 $EditorLog 设为目标文件。
}
if (-not $EditorLog) { throw 'Select the Editor.log for this process' }
Get-Content -LiteralPath $EditorLog -Tail 150
if (-not $RunDir) { $RunDir = Join-Path ([IO.Path]::GetTempPath()) ("unity-hang-" + [guid]::NewGuid()) }
New-Item -ItemType Directory -Path $RunDir -Force | Out-Null
$dumpPath = Join-Path $RunDir 'unity_hang.dmp'
$dumpScript = Join-Path $RunDir 'dump_unity.py'
```

重点关注：
- 最后一条业务日志是什么操作（场景卸载？地形加载？shader 编译？）
- 是否有 `UnloadUnusedAssets`、`GC cycle`、`ShaderCacheRemote` 等关键字
- 日志是否在某个操作进行中突然停止

---

## Step 3：生成 minidump（管理员提权）

Unity 进程通常以管理员身份运行，直接 OpenProcess 会被拒绝（error 5）。
需要用 PowerShell 提权执行 Python 脚本。

**写入脚本 `dump_unity.py`：**

```python
import ctypes, ctypes.wintypes as wt, sys

PROCESS_ALL_ACCESS = 0x1F0FFF
MiniDumpWithFullMemory = 0x2
TOKEN_ADJUST_PRIVILEGES = 0x0020
TOKEN_QUERY = 0x0008
SE_PRIVILEGE_ENABLED = 0x00000002

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
dbghelp  = ctypes.WinDLL('dbghelp',  use_last_error=True)

class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]

class LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", LUID), ("Attributes", wt.DWORD)]

class TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wt.DWORD), ("Privileges", LUID_AND_ATTRIBUTES * 1)]

def enable_debug_privilege():
    hToken = wt.HANDLE()
    advapi32.OpenProcessToken(kernel32.GetCurrentProcess(),
                              TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
                              ctypes.byref(hToken))
    luid = LUID()
    advapi32.LookupPrivilegeValueW(None, "SeDebugPrivilege", ctypes.byref(luid))
    tp = TOKEN_PRIVILEGES()
    tp.PrivilegeCount = 1
    tp.Privileges[0].Luid = luid
    tp.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED
    advapi32.AdjustTokenPrivileges(hToken, False, ctypes.byref(tp), ctypes.sizeof(tp), None, None)
    kernel32.CloseHandle(hToken)

pid = int(sys.argv[1])
dump_path = sys.argv[2]

enable_debug_privilege()
hProcess = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, pid)
hFile = kernel32.CreateFileW(dump_path, 0x40000000, 0, None, 2, 0x80, None)
dbghelp.MiniDumpWriteDump(hProcess, pid, hFile, MiniDumpWithFullMemory, None, None, None)
kernel32.CloseHandle(hFile)
kernel32.CloseHandle(hProcess)
print("Dump written:", dump_path)
```

**提权运行（UAC 弹窗）：**

```powershell
# 将上面的脚本保存到 $dumpScript，$TargetPid 为已核实的 Unity 进程号。
$result = Start-Process -FilePath (Get-Command python.exe -ErrorAction Stop).Source `
  -ArgumentList ('"{0}" {1} "{2}"' -f $dumpScript, [int]$TargetPid, $dumpPath) `
  -Verb RunAs -Wait -PassThru -WindowStyle Hidden
Write-Output "Exit: $($result.ExitCode)"
```

---

## Step 4：用 cdb.exe 分析 dump

### 找 cdb.exe（动态查最新版 WinDbg Preview）

```powershell
$cdb = if ($env:CDB_PATH) { $env:CDB_PATH } else { (Get-Command cdb.exe -ErrorAction SilentlyContinue).Source }
if (-not $cdb) {
  $cdb = Get-AppxPackage Microsoft.WinDbg | ForEach-Object {
    Join-Path $_.InstallLocation 'amd64/cdb.exe'
  } | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $cdb) { throw 'Set CDB_PATH to the installed x64 cdb.exe' }
```

### 生成命令文件并分析

将 `$PdbDir` 设为与目标 Editor 构建匹配的本地符号目录。通过 `-y` 传入符号路径，避免把目录写入命令文件。

```powershell
if (-not $PdbDir) { throw 'Select matching Editor symbols' }
$cache = Join-Path $env:LOCALAPPDATA 'Unity/Symbols'
$cmdFile = Join-Path $RunDir 'cdb_cmds.txt'
$cdbLog = Join-Path $RunDir 'cdb_out.txt'
@'
.echo === Main Thread (Thread 0) ===
~0s
kn 40
.echo === All threads brief (RIP) ===
~*e .if (1) { .echo ---TID @$tid---; kn 5 }
q
'@ | Set-Content -LiteralPath $cmdFile -Encoding ASCII
& $cdb -y "$PdbDir;srv*$cache*https://msdl.microsoft.com/download/symbols" -z $dumpPath -cf $cmdFile -logo $cdbLog
Select-String -LiteralPath $cdbLog -Pattern 'Unity!|DynamicHeap|GarbageCollect|AGCThread|ShaderCache|Unload|RtlEnter' |
  Select-Object -First 60
```

找到关键 TID 后，单独对其全栈分析：
```
# 追加到 cdb 命令脚本
~~[0x<TID>]s
kn 30
```

---

## Step 5：识别死锁模式

### 模式一：GarbageCollectSharedAssets 阻塞（最常见）

```
主线程:
  ntdll!NtWaitForSingleObject
  KERNELBASE!WaitForSingleObjectEx
  Unity!Semaphore::WaitForSignalNoProfile
  Unity!AGCThread::WaitForTask         ← 等 AGC 线程完成
  Unity!WaitJobs
  Unity!GarbageCollectSharedAssets
  Unity!UnloadUnusedAssetsOperation::IntegrateMainThread
  Unity!PreloadManager::UpdatePreloading
  Unity!PlayerLoop → WinMain
```

触发条件：`Resources.UnloadUnusedAssets()` 或场景卸载时的自动 GC。

### 模式二：AGCThread 被堆锁阻塞

```
AGC 线程:
  ntdll!NtWaitForAlertByThreadId
  ntdll!RtlpWaitOnCriticalSection     ← 等堆锁
  ntdll!RtlEnterCriticalSection
  Unity!DynamicHeapAllocator::Allocate
  Unity!MemoryManager::Reallocate
  Unity!dynamic_array::push_back
  Unity!PhysicsManager::Transfer<RemapPPtrTransfer>  ← 遍历 PhysX 对象
  Unity!MarkDependencies
  Unity!MarkAllDependencies
  Unity!AGCThread::Run → AGCThread::RunThread
```

说明：场景中 PhysX 对象（Terrain Collider 等）越多，`MarkAllDependencies` 越慢。

### 模式三：IOService 线程持有堆锁（Shader Cache 上传）

```
IOService 线程:
  Unity!remove_free_block / Unity!tlsf_free
  Unity!DynamicHeapAllocator::Deallocate   ← 持有堆锁
  Unity!operator delete
  Unity!CacheServer::PutRequest::~PutRequest
  Unity!AcceleratorClient::InternalPut     ← shader cache 上传回调
  Unity!asio::detail::win_iocp_io_context::run
  Unity!IOService::Run
```

说明：shader cache 上传完成后销毁 protobuf 对象，持有堆锁，卡住 AGC 线程。

### 完整死锁链

```
主线程 ──等信号量──► AGC 线程
                         │
                     等堆锁
                         │
                    IOService 线程
                    (持有堆锁，处理 shader cache 上传)
```

---

## Step 6：从日志和代码里找触发点

### 日志里找 UnloadUnusedAssets

```powershell
Select-String -LiteralPath $EditorLog -Pattern 'Unload|GC cycle|UnloadScene' | Select-Object -Last 40
```

典型触发序列：
```
14:53:12  UnloadScene CustomAvatar
14:53:14  Unloading 1699 unused Assets
14:53:16  UnloadScene SuperComputingCenter
14:53:23  Unloading 1083 unused Assets         ← 同时大量 Terrain Collider 加载中
14:53:26  Unloading 480 Unused Serialized files ← 这次 GC 卡死
```

### 代码里找调用点

```powershell
# $LuaDir 为项目配置中实际的 Lua 源码目录。
$sourceDirs = @((Join-Path $ProjectDir 'Assets/Scripts'), $LuaDir) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }
foreach ($dir in $sourceDirs) { rg -n 'UnloadUnusedAssets' -- $dir }
```

已知调用点：
| 文件 | 位置 | 条件 |
|------|------|------|
| `Avatar.lua:149` | `afterAllModelFinish()` | `#if UNITY_EDITOR` |
| `GameScene.cs:980` | 场景加载完成回调 | `#if UNITY_EDITOR` |
| `GameScene.cs:1052` | 场景卸载完成回调 | `#if UNITY_EDITOR` |

> **注意**：以上均为 Editor-only，生产环境不触发。但 Editor 调试时可能在 Terrain 流式加载高峰期触发，造成长时间卡顿。

---

## 常见结论与修复建议

| 症状 | 根因 | 修复方向 |
|------|------|---------|
| GC 时 PhysX 对象多 → 慢 | `MarkAllDependencies` 遍历 PhysicsManager 太慢 | 避免在大量 Terrain Collider 活跃时触发 `UnloadUnusedAssets` |
| IOService 反复争堆锁 | Shader cache 上传回调与 AGC 内存分配竞争 | 可降低 shader cache 并发上传数，减少堆锁争用 |
| Editor 调试时频繁卡住 | `#if UNITY_EDITOR` 路径在不合适时机触发 GC | 加 Guard：StreamingTerrain 活跃期间跳过或延迟 `UnloadUnusedAssets` |

---

## 关键路径速查

| 资源 | 路径 |
|------|------|
| Editor.log | `$EditorLog` |
| Dump 输出 | `$dumpPath` |
| PDB 目录 | `$PdbDir` |
| Symbol cache | `$cache` |
| cdb.exe | `$cdb` |
