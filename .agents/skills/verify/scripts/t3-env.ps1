<#
Local dev environment helper for the T3 workspace.

Actions:
  manifest  Override UPM package entries in Project-T3\client\Packages\manifest.json to local
            worktree paths (file:<packages-root>/<dir>), with a backup for -Restore.
  launch    Start the T3 Editor with an explicit Unity.exe.

Paths come from parameters or environment; nothing is machine-specific:
  -Workspace    workspace root containing Project-T3, jnunity-packages and .runs
                (default: T3_WORKSPACE, else current directory)
  -ProjectRoot  Unity project root (default: <Workspace>\Project-T3)
  -PackagesRepo UPM packages checkout (default: <Workspace>\jnunity-packages)

Examples:
  .\t3-env.ps1 -Action manifest -Override "com.jngame.gpu-driven=com.jngame.gpu-driven"
  .\t3-env.ps1 -Action manifest -Restore
  .\t3-env.ps1 -Action launch -Engine <Unity.exe>
  .\t3-env.ps1 -Action launch -Engine <Unity.exe> -Gfx vulkan -Mode batch
#>
param(
    [ValidateSet('manifest', 'launch')]
    [string]$Action = 'manifest',
    [string[]]$Override = @(),
    [string]$Overrides = '',
    [switch]$Restore,
    [string]$Engine = '',
    [string]$Gfx = 'd3d12',
    [ValidateSet('gui', 'batch')]
    [string]$Mode = 'gui',
    [string]$Log = '',
    [string]$Workspace = '',
    [string]$ProjectRoot = '',
    [string]$PackagesRepo = ''
)

$ErrorActionPreference = 'Stop'
if (!$Workspace) { $Workspace = if ($env:T3_WORKSPACE) { $env:T3_WORKSPACE } else { (Get-Location).Path } }
if (!$ProjectRoot) { $ProjectRoot = Join-Path $Workspace 'Project-T3' }
if (!$PackagesRepo) { $PackagesRepo = Join-Path $Workspace 'jnunity-packages' }
$Project = $ProjectRoot
$Client = Join-Path $Project 'client'
$Manifest = Join-Path $Client 'Packages\manifest.json'
$RunDir = Join-Path $Workspace '.runs'
if ($Overrides) { $Override = @($Override) + @($Overrides -split ';' | Where-Object { $_ }) }

function Invoke-Manifest {
    if ($Restore) {
        $backup = Get-ChildItem -LiteralPath $RunDir -Filter 'manifest.backup.*.json' -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (!$backup) { throw "No manifest backup found under $RunDir" }
        Copy-Item -LiteralPath $backup.FullName -Destination $Manifest -Force
        Write-Output ("Restored {0} from {1}" -f $Manifest, $backup.Name)
        # p4 revert -a only drops files that now match the depot content.
        & p4 revert -a $Manifest 2>&1 | ForEach-Object { Write-Output $_ }
        return
    }
    if (!$Override) { throw '-Override <pkg>=<dir> is required unless -Restore is set.' }

    & p4 edit $Manifest 2>&1 | ForEach-Object { Write-Output $_ }
    New-Item -ItemType Directory -Path $RunDir -Force | Out-Null
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $backupPath = Join-Path $RunDir "manifest.backup.$stamp.json"
    Copy-Item -LiteralPath $Manifest -Destination $backupPath -Force
    Write-Output ("Backup: {0}" -f $backupPath)

    $packagesUrl = ($PackagesRepo -replace '\\', '/')
    $text = Get-Content -LiteralPath $Manifest -Raw -Encoding UTF8
    foreach ($item in $Override) {
        $parts = $item.Split('=', 2)
        if ($parts.Count -ne 2) { throw "Bad -Override value: $item (expected <pkg>=<dir>)" }
        $pkg = $parts[0].Trim()
        $dir = $parts[1].Trim()
        $pattern = '"' + [regex]::Escape($pkg) + '"\s*:\s*"[^"]*"'
        $replacement = '"' + $pkg + '": "file:' + $packagesUrl + '/' + $dir + '"'
        if ($text -notmatch $pattern) { throw "Package not found in manifest: $pkg" }
        $text = [regex]::Replace($text, $pattern, $replacement, 1)
        Write-Output ("Override: {0} -> {1}" -f $pkg, $dir)
    }
    Set-Content -LiteralPath $Manifest -Value $text -Encoding UTF8 -NoNewline
    Write-Output 'Manifest updated. Run -Action manifest -Restore when finished.'
}

function Invoke-Launch {
    if (!$Engine) { throw '-Engine <path to Unity.exe> is required.' }
    if (!(Test-Path -LiteralPath $Engine)) { throw "Engine not found: $Engine" }
    $lock = Join-Path $Client 'Temp\UnityLockfile'
    if (Test-Path -LiteralPath $lock) { throw "Project busy: $lock exists. Close the opened Editor first." }
    if (!$Log) { $Log = Join-Path $RunDir 'Editor.log' }
    New-Item -ItemType Directory -Path (Split-Path -Parent $Log) -Force | Out-Null
    $gfxArgs = switch ($Gfx) {
        'vulkan' { @('-force-vulkan') }
        default  { @('-force-d3d12', '-forceDxcForD3D12') }
    }
    $args = @(
        '-buildTarget', 'win64', '-skipUpgradeDialogs', '-logFile', $Log, '-projectPath', $Client,
        '-jngpuHangDiagnostics', '-force-d3d12-aftermath', '-force-d3d12-aftermath-markers',
        '-force-d3d12-aftermath-shader-debug-info'
    ) + $gfxArgs
    if ($Mode -eq 'batch') { $args = @('-batchmode', '-nographics') + $args }
    Write-Output ("Engine: {0}" -f $Engine)
    Write-Output ("Log:    {0}" -f $Log)
    Start-Process -FilePath $Engine -ArgumentList $args -WorkingDirectory $Project | Out-Null
}

if ($Action -eq 'manifest') { Invoke-Manifest } else { Invoke-Launch }
