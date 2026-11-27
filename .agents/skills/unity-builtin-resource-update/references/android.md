# Android 覆盖加载与现场核验

本节描述 jnunity 已验证的 Android 开发版覆盖实现，不是 Unity 所有平台通用的命令行参数。

## 覆盖入口与适用条件

| 内容 | 位置或行为 |
|---|---|
| APK 原始默认资源 | `assets/bin/Data/unity default resources` |
| 独立 Android 产物 | `resources_android` |
| 手机覆盖资源 | `/sdcard/Android/data/<package>/files/patch_so/resources_android` |
| 启动参数 | `-override-default-resources <覆盖文件绝对路径>` |
| 源码入口 | `Runtime/Misc/PlayerPaths.cpp` 的 `AddPathRemapsForBuiltinResources()` |

- 实现编译条件为 `PLATFORM_ANDROID && UNITY_DEVELOPER_BUILD`；`CONFIG=release` 不代表非 Development Player。先核实手机实际加载的 `.so` 包含入口，不能只看源码。
- 在默认资源读取前重映射 `library/unity default resources`，要求绝对路径且文件存在；成功日志为 `Using overridden builtin resources: <path>`，无效路径记录错误并保留默认映射。
- 只覆盖 `unity default resources`，不覆盖 `unity_builtin_extra` 或其他项目资源；更换 `libunity.so` 也不会自动更新 APK 里的 Shader。
- `patch_so` 中的资源不自动生效；每次冷启动需携带参数。通过图标启动、系统回收进程后重建、抓帧回放后恢复应用，都可能遗漏参数，应重新核对加载日志。
- 资源更新到 APK 外部的应用数据目录，不需要重签或重装 APK。正式包仍须按上级流程更新内置资源并重新打包。
- 若缺少入口，先判断任务是否需要在现有 APK 上覆盖；只有确需且在授权范围内时才添加开发版入口，完成仓库规定的编译验证。不能把该参数当作所有 Android Unity 包的现成功能。

以下为参数化命令片段，按任务当前环境填写变量后执行；不是固定设备的自动部署脚本。使用 PowerShell，避免 Git Bash/MSYS 把 `/sdcard/...` 转换为 Windows 路径。

## 解析输入

需要先确定 `$repoRoot`、`$deviceSerial`、`$packageName`、`$activityComponent`、`$resourcesFile`、`$evidenceDir`。`$activityComponent` 为完整的 `package/activity`，而不是只写 activity 类名。

```powershell
$adbExe = (Get-Command adb -ErrorAction Stop).Source
& $adbExe devices
& $adbExe -s $deviceSerial shell cmd package resolve-activity --brief $packageName
& $adbExe -s $deviceSerial shell pidof $packageName
$resourcesFile = (Resolve-Path -LiteralPath $resourcesFile -ErrorAction Stop).Path
$remoteDir = "/sdcard/Android/data/$packageName/files/patch_so"
$remoteResources = "$remoteDir/resources_android"
```

将 serial 固定到每次 adb 调用；不要通过默认设备选择猜测目标。不要用 PowerShell 只读变量 `$PID` 保存应用 PID，使用 `$atomPid` 或 `$appProcessId`。

## 备份、推送、校验

确认 `$evidenceDir` 是任务独立目录并已创建。备份已有远端文件并检查 adb 返回值；如果还需要更新 `.so`，先依当前 NativeLoader 记录并备份原补丁。

```powershell
& $adbExe -s $deviceSerial shell test -f $remoteResources
$existingResourceStatus = $LASTEXITCODE
if ($existingResourceStatus -eq 0) {
    & $adbExe -s $deviceSerial pull $remoteResources (Join-Path $evidenceDir 'resources_android.before')
    if ($LASTEXITCODE -ne 0) { throw '旧资源备份失败，停止部署' }
} elseif ($existingResourceStatus -ne 1) {
    throw '无法确认远端资源状态，停止部署'
}

& $adbExe -s $deviceSerial shell am force-stop $packageName
if ($LASTEXITCODE -ne 0) { throw '应用停止失败' }
& $adbExe -s $deviceSerial shell mkdir -p $remoteDir
if ($LASTEXITCODE -ne 0) { throw '无法创建覆盖目录' }
$remoteStaging = "$remoteResources.pending-$([Guid]::NewGuid().ToString('N'))"
& $adbExe -s $deviceSerial push $resourcesFile $remoteStaging
if ($LASTEXITCODE -ne 0) { throw '资源推送失败' }
$localHash = (Get-FileHash -LiteralPath $resourcesFile -Algorithm SHA256).Hash.ToLowerInvariant()
$remoteHashLine = & $adbExe -s $deviceSerial shell sha256sum $remoteStaging
if ($LASTEXITCODE -ne 0 -or $remoteHashLine -notmatch '^([a-fA-F0-9]{64})\s') {
    throw '无法读取远端资源哈希'
}
if ($Matches[1].ToLowerInvariant() -ne $localHash) { throw '资源哈希不一致，禁止启用' }
& $adbExe -s $deviceSerial shell mv $remoteStaging $remoteResources
if ($LASTEXITCODE -ne 0) { throw '启用覆盖资源失败' }
```

此片段以已核实的标准包名及不含空格、引号或 shell 元字符的 Android 路径为前提；不直接插入任意用户字符串。失败时保留证据并恢复匹配的旧状态，不在错误之后继续启动未经验证的资源组合。

## 冷启动与加载证据

保留项目需要的其他参数。本例只演示资源覆盖；远端 shell 命令作为单个参数交给 adb，`unity` extra 内部用引号保留空格。

```powershell
$unityArgs = "dummy -override-default-resources $remoteResources"
$launchCommand = 'am start -W -n {0} --es unity "{1}"' -f $activityComponent, $unityArgs
& $adbExe -s $deviceSerial shell $launchCommand
if ($LASTEXITCODE -ne 0) { throw 'Activity 启动失败' }
```

待进程初始化后读取实际主进程 PID，若有多个 PID 先区分进程；不要把多个 PID 拼成一个 `--pid` 参数。日志收集无需清空全设备 logcat：

```powershell
$appProcessId = (& $adbExe -s $deviceSerial shell pidof $packageName).Trim()
if ($appProcessId -notmatch '^\d+$') { throw '未取得唯一的应用主进程 PID' }
$startupLog = Join-Path $evidenceDir 'startup-logcat.txt'
& $adbExe -s $deviceSerial logcat -d "--pid=$appProcessId" -v threadtime > $startupLog
Select-String -LiteralPath $startupLog -SimpleMatch "Using overridden builtin resources: $remoteResources"
```

初始化尚未结束时继续等待相应证据；Activity 启动成功不是资源加载成功。若同时替换引擎，可以在 debuggable 应用允许时补充核验：

```powershell
& $adbExe -s $deviceSerial shell run-as $packageName cat "/proc/$appProcessId/maps"
& $adbExe -s $deviceSerial shell run-as $packageName sha256sum files/libunity.so
```

结合当前 loader 的实际路径判定；`run-as` 不可用时披露证据缺口，不尝试为验证而提权。结束后保存生成命令、部署文件哈希、加载日志、实际场景截图，以及任务要求的 RDC/数值校验结果。

## Android 回滚补充

回到 APK 原资源前先确认当前引擎与原资源兼容，再不带覆盖参数冷启动，检查没有本次覆盖日志。恢复先前覆盖方案则还原备份资源、匹配引擎及先前参数。

本仓库 NativeLoader 的 `.so` 热补丁可能先从外部 `patch_so/libunity.so` 复制到应用内部 `files/libunity.so` 再加载；只删除外部文件不能证明内部补丁已撤销。查当前 loader 代码和进程 maps，准确处理本任务创建的补丁文件，避免清应用数据或删除整个应用目录。
