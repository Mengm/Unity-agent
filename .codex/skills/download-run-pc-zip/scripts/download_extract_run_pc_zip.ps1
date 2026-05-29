param(
    [string]$PageUrl = 'https://workflow.jn.bytedance.net/adp/projects/t3/apps/138255',

    [Parameter(Mandatory = $true)]
    [string]$FileName,

    [string]$ExeName,

    [string]$LogFileName,

    [string[]]$DownloadDirs,

    [string]$ExtractRoot,

    [switch]$OpenPage,

    [switch]$NoRun,

    [switch]$ForceExtract,

    [int]$TimeoutSeconds = 900
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

function Get-SafeDirectoryName {
    param([string]$Name)
    $base = [System.IO.Path]::GetFileNameWithoutExtension($Name)
    foreach ($char in [System.IO.Path]::GetInvalidFileNameChars()) {
        $base = $base.Replace($char, '_')
    }
    if ([string]::IsNullOrWhiteSpace($base)) {
        return "pc_zip_$([guid]::NewGuid().ToString('N'))"
    }
    return $base
}

function Resolve-Executable {
    param([string]$Root, [string]$Name)

    if ($Name) {
        $matches = Get-ChildItem -LiteralPath $Root -Recurse -File -Filter '*.exe' |
            Where-Object { $_.Name -ieq $Name -or $_.FullName -like "*$Name" }
        if ($matches.Count -eq 1) {
            return $matches[0].FullName
        }
        if ($matches.Count -gt 1) {
            Write-Output 'Multiple matching executables:'
            $matches | ForEach-Object { Write-Output $_.FullName }
            throw "ExeName is ambiguous: $Name"
        }
        throw "Executable was not found after extraction: $Name"
    }

    $excluded = @(
        'UnityCrashHandler*.exe',
        'CrashHandler*.exe',
        'BugReporter*.exe',
        'vcredist*.exe',
        '*setup*.exe',
        '*install*.exe',
        '*unins*.exe'
    )
    $candidates = Get-ChildItem -LiteralPath $Root -Recurse -File -Filter '*.exe' | Where-Object {
        $candidate = $_
        $isExcluded = $false
        foreach ($pattern in $excluded) {
            if ($candidate.Name -like $pattern) {
                $isExcluded = $true
                break
            }
        }
        if ($candidate.FullName -like '*_BackUpThisFolder_ButDontShipItWithYourGame*') { $isExcluded = $true }
        if ($candidate.FullName -like '*\redist\*') { $isExcluded = $true }
        -not $isExcluded
    }

    if ($candidates.Count -eq 1) {
        return $candidates[0].FullName
    }
    if ($candidates.Count -eq 0) {
        throw 'No plausible executable was found after extraction.'
    }

    Write-Output 'Multiple plausible executables were found. Re-run with -ExeName set to one of:'
    $candidates | ForEach-Object { Write-Output $_.FullName }
    throw 'Executable auto-detection is ambiguous.'
}

if (-not $FileName.EndsWith('.zip', [StringComparison]::OrdinalIgnoreCase)) {
    throw "Expected a .zip filename, got: $FileName"
}

if ($OpenPage -and $PageUrl) {
    Write-Output "Opening page: $PageUrl"
    Start-Process $PageUrl
}

Write-Output 'If the page requires authentication, use the already logged-in browser/plugin to click the exact ZIP download button once.'
Write-Output 'After that click, do not click any other download control unless this script times out and the user approves a retry.'

$findArgs = @(
    '-ExecutionPolicy', 'Bypass',
    '-File', (Join-Path $scriptDir 'find_zip_download.ps1'),
    '-FileName', $FileName,
    '-TimeoutSeconds', $TimeoutSeconds
)
if ($DownloadDirs -and $DownloadDirs.Count -gt 0) {
    $findArgs += '-DownloadDirs'
    $findArgs += $DownloadDirs
}

$findOutput = & powershell @findArgs
$findCode = $LASTEXITCODE
$findOutput | ForEach-Object { Write-Output $_ }
if ($findCode -ne 0) {
    exit $findCode
}

$zipLine = $findOutput | Where-Object { $_ -like 'ZIP_PATH=*' } | Select-Object -Last 1
if (-not $zipLine) {
    Write-Error 'Download completed but ZIP_PATH was not reported.'
    exit 1
}
$zipPath = $zipLine.Substring('ZIP_PATH='.Length)

if (-not $ExtractRoot) {
    if ($env:USERPROFILE) {
        $ExtractRoot = Join-Path $env:USERPROFILE 'Downloads\ExtractedPcPackages'
    } else {
        $ExtractRoot = Join-Path $env:TEMP 'ExtractedPcPackages'
    }
}

$extractDir = Join-Path $ExtractRoot (Get-SafeDirectoryName -Name $FileName)
if ((Test-Path -LiteralPath $extractDir) -and $ForceExtract) {
    Remove-Item -LiteralPath $extractDir -Recurse -Force
}
if (-not (Test-Path -LiteralPath $extractDir)) {
    New-Item -ItemType Directory -Force -Path $extractDir | Out-Null
}

Write-Output "Extracting ZIP: $zipPath"
Write-Output "Extract dir: $extractDir"
Expand-Archive -LiteralPath $zipPath -DestinationPath $extractDir -Force
Write-Output "EXTRACT_DIR=$extractDir"

if ($NoRun) {
    exit 0
}

$exePath = Resolve-Executable -Root $extractDir -Name $ExeName
$workDir = Split-Path -Parent $exePath
$exeBaseName = [System.IO.Path]::GetFileNameWithoutExtension($exePath)
if (-not $LogFileName) {
    $LogFileName = "$exeBaseName.log"
}
$logPath = Join-Path $workDir $LogFileName
Write-Output "EXE_PATH=$exePath"
Write-Output "UNITY_LOG_PATH=$logPath"
Write-Output "Starting executable from: $workDir"
Start-Process -FilePath $exePath -ArgumentList @('-logFile', $logPath) -WorkingDirectory $workDir
