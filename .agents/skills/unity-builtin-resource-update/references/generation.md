# 内置资源生成（Windows 主机命令）

通用流程见上级 SKILL.md；此处的 PowerShell 命令只用于 Windows 构建主机。目标平台仍需有对应构建支持与 Shader 编译能力。

## 正式资源生成

在源码根目录执行，先核实脚本存在及其内容，并准备需要更新的 `builtinResourceVersion`。Perl 从当前安装解析；项目的 Bee/Perl 环境按相应构建流程设置。

```powershell
$generator = Join-Path $repoRoot 'BuildScripts\GenerateBuiltinResources.bat'
Get-Item -LiteralPath $generator -ErrorAction Stop
Get-Content -LiteralPath $generator
Push-Location -LiteralPath $repoRoot
try {
    & $generator
    if ($LASTEXITCODE -ne 0) { throw '内置资源生成入口返回失败' }
} finally {
    Pop-Location
}
```

单独检查资源生成和 `--applyBuildsZip` 阶段均成功、输出 ZIP 是本次生成、所需平台资源完整。脚本未严格传播中间退出码时，最后的 `0` 不能替代这些检查。不要为了让命令成功而改用旧 ZIP。

## 临时生成独立资源

仅适用于 SKILL.md 所述的限定验证场景。解析匹配的 `$editorExe`，准备全新的、可写的 `$outputDir` 和 `$editorLog`；通常 Editor 位于 `build/WindowsEditor/x64/Release/Unity.exe`，仍要验证实际构建结果。命令形态：

```text
Unity.exe -batchmode -nographics -force-gfx-direct -forgetProjectPath
  -forceFullStacktrace Assert
  -projectpath <repo>/Runtime/Resources
  -buildBuiltinUnityResources -outputpath <new-output-directory>
  -logFile <writable-log-file> -quit
```

通过支持独立参数的进程接口传参，不将带空格的路径直接拼进 shell 字符串。PowerShell 7 示例：

```powershell
$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = $editorExe
$startInfo.UseShellExecute = $false
$startInfo.CreateNoWindow = $true
$startInfo.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
$startInfo.WorkingDirectory = $repoRoot
$editorArgs = @(
    '-batchmode', '-nographics', '-force-gfx-direct', '-forgetProjectPath',
    '-forceFullStacktrace', 'Assert',
    '-projectpath', ((Join-Path $repoRoot 'Runtime/Resources') -replace '\\', '/'),
    '-buildBuiltinUnityResources', '-outputpath', ($outputDir -replace '\\', '/'),
    '-logFile', ($editorLog -replace '\\', '/'), '-quit'
)
foreach ($argument in $editorArgs) { $startInfo.ArgumentList.Add($argument) }
$resourceProcess = [System.Diagnostics.Process]::Start($startInfo)
$resourceProcess.Id
```

保留进程对象并分次检查退出状态和日志，避免工具调用长时间阻塞进度沟通；完成后核实 `ExitCode == 0`。使用 `Start-Process` 时同样指定 `-WindowStyle Hidden`。日志文件创建失败时先检查指定路径与权限；本次历史案例将输出放到工作区可写目录并使用 `/` 分隔路径后成功，不能据此断言所有反斜杠路径都无效。

从生成目录选择目标平台对应的资源；Editor 的 `unity default resources` 与各 Player 的 `resources_*` 不能混用。若后续打包还会复制资源，继续核实最终消费文件。
