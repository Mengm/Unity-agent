param([Parameter(Mandatory)][string]$ScriptPath)

$ErrorActionPreference = 'Stop'

function Test-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Assert-MicrosoftSignature([string]$Path) {
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne 'Valid' -or
        $signature.SignerCertificate.Subject -notmatch '(?i)(^|,\s*)CN=Microsoft Corporation(,|$)') {
        throw 'ProcDump 的微软数字签名验证失败，请重新获取。'
    }
}

function Get-ProcDumpPath([string]$ScriptDirectory, [string]$ToolDirectory) {
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -notin 'AMD64', 'ARM64') { throw '此脚本需要 64 位 Windows。' }
    $fileName = if ($architecture -eq 'ARM64') { 'procdump64a.exe' } else { 'procdump64.exe' }
    $localTool = Join-Path $ScriptDirectory $fileName
    if (Test-Path -LiteralPath $localTool -PathType Leaf) {
        Assert-MicrosoftSignature $localTool
        return $localTool
    }

    if ([int](Get-CimInstance Win32_OperatingSystem).BuildNumber -lt 22000) {
        throw "微软当前下载版要求 Windows 11。Windows 10 请把带有效微软签名的兼容版 $fileName（如 ProcDump 11）放在脚本旁边。"
    }

    Write-Host '正在从 Microsoft Sysinternals 官方地址下载 ProcDump。'
    [void][IO.Directory]::CreateDirectory($ToolDirectory)
    $archivePath = Join-Path $ToolDirectory 'ProcDump.zip'
    $toolPath = Join-Path $ToolDirectory $fileName
    try {
        $download = @{
            Uri = 'https://download.sysinternals.com/files/Procdump.zip'
            OutFile = $archivePath
            TimeoutSec = 90
            UseBasicParsing = $true
        }
        Invoke-WebRequest @download
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $archive = [IO.Compression.ZipFile]::OpenRead($archivePath)
        try {
            $entry = $archive.GetEntry($fileName)
            if ($null -eq $entry) { throw "微软下载包中找不到 $fileName。" }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $toolPath)
        } finally {
            $archive.Dispose()
        }
        Assert-MicrosoftSignature $toolPath
        return $toolPath
    } catch {
        throw "无法准备 ProcDump。可以将从 Microsoft Sysinternals 获取的 $fileName 放到脚本旁边。$($_.Exception.Message)"
    } finally {
        [IO.File]::Delete($archivePath)
    }
}

function Find-T3LauncherPlayers([object[]]$Processes) {
    $byId = @{}
    foreach ($process in $Processes) { $byId[[int]$process.ProcessId] = $process }
    foreach ($player in $Processes) {
        if ($player.Name -ine 'Game.exe' -or -not $player.ExecutablePath) { continue }
        $parent = $byId[[int]$player.ParentProcessId]
        if ($null -eq $parent -or $parent.Name -ine 'Game.exe') { continue }
        $launcher = $byId[[int]$parent.ParentProcessId]
        if ($null -ne $launcher -and $launcher.Name -ieq 'ProjectT3.exe' -and
            $launcher.CreationDate -le $parent.CreationDate -and $parent.CreationDate -le $player.CreationDate) {
            $player
        }
    }
}

function Wait-T3LauncherPlayer {
    Write-Host '请通过代号 T3 Launcher 点「开始游戏」。游戏已开的玩家可保留当前游戏窗口。'
    $warned = $false
    while ($true) {
        $processes = @(Get-CimInstance Win32_Process -Filter "Name='Game.exe' OR Name='ProjectT3.exe'")
        $players = @(Find-T3LauncherPlayers $processes)
        if ($players.Count -eq 1) { return $players[0] }
        if ($players.Count -gt 1 -and -not $warned) {
            Write-Host '检测到多个 T3 游戏实例。请只保留要复现的那个客户端。'
        }
        $warned = $players.Count -gt 1
        Start-Sleep -Milliseconds 300
    }
}

function Get-FullDumpExceptionCode([string]$Path) {
    $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Path))
    try {
        if ($reader.BaseStream.Length -lt 32 -or $reader.ReadUInt32() -ne 0x504D444D) { return }
        $reader.BaseStream.Position = 8
        $streamCount = $reader.ReadUInt32()
        $directory = $reader.ReadUInt32()
        $reader.BaseStream.Position = 24
        if (($reader.ReadUInt64() -band 2) -eq 0 -or
            ($directory + 12L * $streamCount) -gt $reader.BaseStream.Length) { return }
        $reader.BaseStream.Position = $directory
        for ($i = 0; $i -lt $streamCount; $i++) {
            $type = $reader.ReadUInt32()
            $size = $reader.ReadUInt32()
            $offset = $reader.ReadUInt32()
            if ($type -eq 6 -and $size -ge 12 -and ($offset + 12L) -le $reader.BaseStream.Length) {
                $reader.BaseStream.Position = $offset + 8L
                return ('0x{0:X8}' -f $reader.ReadUInt32())
            }
        }
    } finally {
        $reader.Dispose()
    }
}

function Read-ProcDumpLog([string]$Path) {
    $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try {
        # 支持 ProcDump 11 的普通文本以及 12.02 的无 BOM UTF-16LE 输出。
        $null = $stream.ReadByte()
        $secondByte = $stream.ReadByte()
        $stream.Position = 0
        $encoding = if ($secondByte -eq 0) { [Text.Encoding]::Unicode } else { [Text.Encoding]::Default }
        $reader = [IO.StreamReader]::new($stream, $encoding, $true)
        try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
    } finally {
        $stream.Dispose()
    }
}

function Invoke-PlayerCapture([string]$ProcDumpPath, [int]$TargetId, [string]$OutputDirectory) {
    $stdout = Join-Path $OutputDirectory 'procdump.log'
    $stderr = Join-Path $OutputDirectory 'procdump.stderr.log'
    # 共享控制台，让 Ctrl+C 同时通知 ProcDump 停止监控。
    $monitorOptions = @{
        FilePath = $ProcDumpPath
        ArgumentList = ('-accepteula -ma -e {0} "{1}"' -f $TargetId, $OutputDirectory)
        WorkingDirectory = $OutputDirectory
        NoNewWindow = $true
        PassThru = $true
        RedirectStandardOutput = $stdout
        RedirectStandardError = $stderr
    }
    $monitor = Start-Process @monitorOptions
    $ready = $false
    while (-not $monitor.WaitForExit(300)) {
        if (-not $ready -and (Read-ProcDumpLog $stdout) -match 'Press Ctrl-C') {
            Write-Host '已挂接。请切回游戏复现崩溃，保持此窗口打开。按 Ctrl+C 可取消。'
            $ready = $true
        }
    }

    $log = Read-ProcDumpLog $stdout
    if ($log -match 'Dump \d+ complete') {
        foreach ($dump in Get-ChildItem -LiteralPath $OutputDirectory -Filter '*.dmp' -File) {
            $code = Get-FullDumpExceptionCode $dump.FullName
            if ($code) {
                Write-Host ('已生成 Full Dump，异常码 {0}，大小 {1:N1} MB。' -f $code, ($dump.Length / 1MB))
                Write-Host $dump.FullName
                return
            }
        }
    }
    $log -split '\r?\n' | Select-Object -Last 8 | ForEach-Object { Write-Host $_ }
    throw '未生成带异常上下文的完整转储。若游戏正常退出，这属于预期。若发生崩溃，请保留输出文件夹里的 ProcDump 日志。'
}

try {
    if (-not (Test-Administrator)) {
        Write-Host '请关闭此窗口，右键点击本脚本并选择「以管理员身份运行」。' -ForegroundColor Yellow
    } else {
        $license = Get-ItemProperty -LiteralPath 'HKCU:\Software\Sysinternals\ProcDump' -Name EulaAccepted -ErrorAction SilentlyContinue
        if ($license.EulaAccepted -ne 1) {
            Write-Host 'Microsoft Sysinternals 许可条款 https://learn.microsoft.com/sysinternals/license-terms'
            if ((Read-Host '同意许可并继续抓取请输入 Y') -ine 'Y') { return }
        }

        $baseDirectory = Join-Path $env:LOCALAPPDATA 'T3\FullDumps'
        $sessionName = '{0}-{1}' -f (Get-Date -Format 'yyyyMMdd-HHmmss'), ([guid]::NewGuid().ToString('N').Substring(0,6))
        $outputDirectory = Join-Path $baseDirectory $sessionName
        [void][IO.Directory]::CreateDirectory($outputDirectory)
        Write-Host "输出文件夹：$outputDirectory"
        $toolPath = Get-ProcDumpPath ([IO.Path]::GetDirectoryName($ScriptPath)) (Join-Path $outputDirectory 'Tool')
        $player = Wait-T3LauncherPlayer
        Write-Host "游戏进程：$($player.ExecutablePath)（PID $($player.ProcessId)）"

        $current = Get-CimInstance Win32_Process -Filter "Name='Game.exe' AND ProcessId=$($player.ProcessId)"
        if ($null -eq $current -or $current.CreationDate -ne $player.CreationDate) {
            throw '游戏在挂接前已退出。请重新运行脚本再试。'
        }
        Invoke-PlayerCapture $toolPath $player.ProcessId $outputDirectory
    }
    [void](Read-Host '按 Enter 关闭窗口')
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    [void](Read-Host '按 Enter 关闭窗口')
    exit 1
}
