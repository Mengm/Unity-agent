# 直接读写数据字段

脚本仅处理 Windows x64 进程的一段连续数据，最长 4096 字节；不提供代码补丁、页面提权或自动暂停目标功能。先通过匹配 PDB 和当前对象确认地址、类型、生命周期与同步方式。

## 读取与编码

```powershell
# $SkillDir 为本技能 SKILL.md 所在目录。
$tool = Join-Path $SkillDir 'scripts/Edit-ProcessMemory.ps1'
# 以下 PID 和地址必须从当前目标重新获取。
& $tool -Mode Read -TargetProcessId <PID> -Address '0x<field-address>' -Length 4

# 常见数值编码为小端；宽度以 PDB 为准。
[BitConverter]::ToString([BitConverter]::GetBytes([int]123))
[BitConverter]::ToString([BitConverter]::GetBytes([single]1.5))
# native bool 通常 1 byte，不能套到所有 managed / packed 布局。
```

## 写入

```powershell
& $tool -Mode Write -TargetProcessId <PID> -Address '0x<field-address>' `
  -ExpectedHex '00-00-80-3F' -NewHex '00-00-C0-3F' `
  -ExpectedStartTimeUtc '<Read 输出的 StartTimeUtc>' `
  -RecordPath (Join-Path ([IO.Path]::GetTempPath()) ("write-{0}.json" -f [guid]::NewGuid()))
```

示例字节是 float 1.0 → 1.5，只有字段确实是独立 float 时才适用。成功读回表示字节匹配；还需观察运行几帧后的状态，确定应用未立即覆盖。

访问拒绝时，按正常 UAC 路径在独立的管理员 PowerShell 中执行相同的已核实参数。将参数写入脚本再 `Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -ArgumentList ... -File <script>`，避免多层 shell 拼接。

## 恢复记录

写入前记录状态为 `prepared`，包含原值、目标新值、PID、启动时间与地址。成功后为 `verified`；异常时为 `failed`，记录错误。记录创建使用独占新建，拒绝覆盖已有文件。

恢复时重新确认当前进程与对象仍是同一实例、地址布局未变；读取当前值。以当前值作为 `ExpectedHex`、记录中的原值作为 `NewHex`，指定新的记录路径。多个字段依赖同一事务时，应改用系统自身的 setter 或受同步保护的操作。
