<#
.SYNOPSIS
    Print a Python interpreter that can run this skill's scripts.

.DESCRIPTION
    Search order: -Python, $env:DXGI_CAPTURE_PYTHON, the skill's private venv,
    $env:VIRTUAL_ENV, $env:CONDA_PREFIX, python/python3 on PATH, the py launcher,
    then standard install roots discovered by glob. A candidate is accepted only
    when it imports every module in -Modules, so a stray interpreter on PATH is
    skipped instead of failing later inside a recording.

    On stdout, prints exactly the resolved path (nothing else), so callers can do
    `$py = & .\scripts\resolve-python.ps1`. Diagnostics go to the verbose stream.

.PARAMETER Python
    Explicit interpreter to try first.

.PARAMETER Bootstrap
    When no candidate qualifies, create a private venv under
    $env:LOCALAPPDATA\dxgi-flicker-capture\venv and install this skill's
    dependencies into it, then print that interpreter.

.PARAMETER Modules
    Import names a candidate must provide. Defaults to av, numpy, PIL.

.PARAMETER Force
    With -Bootstrap, rebuild the private venv even if it already qualifies.

.EXAMPLE
    $py = & "$skill\scripts\resolve-python.ps1"
.EXAMPLE
    & "$skill\scripts\resolve-python.ps1" -Bootstrap
#>
[CmdletBinding()]
param(
    [string]$Python,
    [switch]$Bootstrap,
    [switch]$Force,
    [string[]]$Modules = @('av', 'numpy', 'PIL')
)
$ErrorActionPreference = 'Stop'

$venvRoot = Join-Path (Join-Path $env:LOCALAPPDATA 'dxgi-flicker-capture') 'venv'
$venvPython = Join-Path $venvRoot 'Scripts\python.exe'
$venvMarker = Join-Path $venvRoot 'pyvenv.cfg'
$probe = 'import ' + ($Modules -join ', ') + "; print('SKILL_PROBE_OK')"

function Test-SkillPython {
    param([string]$Candidate)
    if ([string]::IsNullOrWhiteSpace($Candidate)) { return $false }
    if (-not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { return $false }
    try {
        $output = & $Candidate -c $probe 2>$null
        return ($LASTEXITCODE -eq 0) -and (@($output) -contains 'SKILL_PROBE_OK')
    } catch {
        return $false
    }
}

function Test-AnyPython {
    param([string]$Candidate)
    if ([string]::IsNullOrWhiteSpace($Candidate)) { return $false }
    if (-not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { return $false }
    try {
        $null = & $Candidate -c "import sys; print(sys.version_info[0])" 2>$null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

function Get-PythonCandidates {
    $list = New-Object System.Collections.Generic.List[string]
    # Optional locations are appended only when set, so a missing env var cannot break resolution.
    if ($Python) { $list.Add($Python) }
    if ($env:DXGI_CAPTURE_PYTHON) { $list.Add($env:DXGI_CAPTURE_PYTHON) }
    $list.Add($venvPython)
    if ($env:VIRTUAL_ENV) { $list.Add((Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe')) }
    if ($env:CONDA_PREFIX) { $list.Add((Join-Path $env:CONDA_PREFIX 'python.exe')) }
    foreach ($name in 'python', 'python3') {
        foreach ($command in @(Get-Command $name -CommandType Application -ErrorAction SilentlyContinue)) {
            $list.Add($command.Source)
        }
    }
    $launcher = Get-Command 'py' -CommandType Application -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $launched = & $launcher.Source -3 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $launched) { $list.Add((@($launched) | Select-Object -First 1)) }
        } catch {
            Write-Verbose 'py launcher probe failed.'
        }
    }
    $patterns = New-Object System.Collections.Generic.List[string]
    if ($env:LOCALAPPDATA) { $patterns.Add((Join-Path $env:LOCALAPPDATA 'Programs\Python\*\python.exe')) }
    if ($env:ProgramFiles) { $patterns.Add((Join-Path $env:ProgramFiles 'Python*\python.exe')) }
    if (${env:ProgramFiles(x86)}) { $patterns.Add((Join-Path ${env:ProgramFiles(x86)} 'Python*\python.exe')) }
    if ($env:SystemDrive) { $patterns.Add((Join-Path $env:SystemDrive 'Python*\python.exe')) }
    foreach ($pattern in $patterns) {
        Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue |
            Sort-Object -Property FullName -Descending |
            ForEach-Object { $list.Add($_.FullName) }
    }
    # Microsoft Store aliases live in WindowsApps and open the Store instead of running Python.
    return @($list | Where-Object { $_ -and ($_ -notmatch '\\WindowsApps\\') } | Select-Object -Unique)
}

$candidates = Get-PythonCandidates
Write-Verbose ("Candidates: " + ($candidates -join '; '))

$resolved = $null
foreach ($candidate in $candidates) {
    if (Test-SkillPython $candidate) {
        $resolved = $candidate
        break
    }
    Write-Verbose "Skipped (missing $($Modules -join '/')): $candidate"
}

if (-not $resolved -and $Bootstrap) {
    if ($Force -and (Test-Path -LiteralPath $venvRoot)) {
        Write-Verbose "Removing existing venv: $venvRoot"
        Remove-Item -LiteralPath $venvRoot -Recurse -Force
    }
    if (-not (Test-Path -LiteralPath $venvMarker)) {
        $base = $null
        foreach ($candidate in $candidates) {
            if (Test-AnyPython $candidate) { $base = $candidate; break }
        }
        if (-not $base) { throw 'No usable Python found to seed the skill venv. Install Python 3.9+ and retry.' }
        Write-Verbose "Creating venv at $venvRoot from $base"
        & $base -m venv $venvRoot
        if ($LASTEXITCODE -ne 0) { throw "venv creation failed with $base" }
    }
    if (-not (Test-SkillPython $venvPython)) {
        $packages = @{ 'av' = 'av'; 'numpy' = 'numpy'; 'PIL' = 'Pillow' }
        $wanted = @($Modules | ForEach-Object { if ($packages.ContainsKey($_)) { $packages[$_] } else { $_ } })
        Write-Verbose ("Installing into venv: " + ($wanted -join ' '))
        & $venvPython -m pip install --quiet --disable-pip-version-check @wanted
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation into the skill venv failed.' }
    }
    if (Test-SkillPython $venvPython) { $resolved = $venvPython }
}

if (-not $resolved) {
    Write-Error ("No Python interpreter imports $($Modules -join '/'). Tried: " + ($candidates -join '; ') +
        ". Rerun with -Bootstrap to create a private venv, or pass -Python <path>.")
    exit 1
}

Write-Verbose "Resolved: $resolved"
Write-Output $resolved
