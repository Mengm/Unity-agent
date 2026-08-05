param(
    [string]$UnitySourceRoot = $env:UNITY_SOURCE_ROOT,
    [string]$OutputPath = ""
)

$ErrorActionPreference = "Stop"

function Find-LmdbDir {
    param([string]$UnityRoot)

    $candidates = New-Object System.Collections.Generic.List[string]
    if ($UnityRoot) {
        $candidates.Add($UnityRoot)
    }
    if ($env:UNITY_SOURCE_ROOT) {
        $candidates.Add($env:UNITY_SOURCE_ROOT)
    }
    $candidates.Add((Get-Location).Path)
    $candidates.Add("G:\agents-source")

    $cursor = (Get-Location).Path
    while ($cursor) {
        $candidates.Add($cursor)
        $parent = Split-Path -Parent $cursor
        if (!$parent -or $parent -eq $cursor) {
            break
        }
        $cursor = $parent
    }

    foreach ($candidate in $candidates) {
        if (!$candidate) {
            continue
        }
        $lmdb = Join-Path $candidate "External\LMDB"
        if ((Test-Path (Join-Path $lmdb "lmdb.h")) -and
            (Test-Path (Join-Path $lmdb "mdb.c")) -and
            (Test-Path (Join-Path $lmdb "midl.c"))) {
            return (Resolve-Path $lmdb).Path
        }
    }

    throw "Cannot find Unity External\LMDB. Pass -UnitySourceRoot <unity-source-root> or set UNITY_SOURCE_ROOT."
}

function Find-VcVars64 {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $install = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if ($LASTEXITCODE -eq 0 -and $install) {
            $vcvars = Join-Path $install "VC\Auxiliary\Build\vcvars64.bat"
            if (Test-Path $vcvars) {
                return $vcvars
            }
        }
    }

    $fallbacks = @(
        "${env:ProgramFiles}\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat",
        "${env:ProgramFiles}\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat",
        "${env:ProgramFiles}\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat",
        "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2019\Professional\VC\Auxiliary\Build\vcvars64.bat",
        "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2019\Community\VC\Auxiliary\Build\vcvars64.bat",
        "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
    )
    foreach ($path in $fallbacks) {
        if (Test-Path $path) {
            return $path
        }
    }
    return $null
}

function Quote-CmdArg {
    param([string]$Value)
    if ($Value -match '[\s"]') {
        return '"' + $Value.Replace('"', '\"') + '"'
    }
    return $Value
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$lmdbDir = Find-LmdbDir $UnitySourceRoot
$source = Join-Path $scriptDir "unity_lmdb_dump.c"
if (!$OutputPath) {
    $OutputPath = Join-Path $scriptDir "unity_lmdb_dump.exe"
}
$objDir = Join-Path $scriptDir "obj"
New-Item -ItemType Directory -Force $objDir | Out-Null

$clArgs = @(
    "/nologo",
    "/O2",
    "/MT",
    "/W2",
    "/D_CRT_SECURE_NO_WARNINGS",
    "/I$lmdbDir",
    "/Fo$objDir\",
    "/Fe:$OutputPath",
    $source,
    (Join-Path $lmdbDir "mdb.c"),
    (Join-Path $lmdbDir "midl.c"),
    "ntdll.lib",
    "advapi32.lib",
    "/link",
    "/INCREMENTAL:NO"
)

Write-Host "LMDB source: $lmdbDir"
Write-Host "Output: $OutputPath"

$clReady = (Get-Command cl.exe -ErrorAction SilentlyContinue) -and $env:INCLUDE -and $env:LIB
if ($clReady) {
    & cl.exe @clArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
} else {
    $vcvars = Find-VcVars64
    if (!$vcvars) {
        throw "cl.exe not found and vcvars64.bat not found. Run from a VS Developer PowerShell or install MSVC C++ tools."
    }
    $cmd = (Quote-CmdArg $vcvars) + " && cl " + (($clArgs | ForEach-Object { Quote-CmdArg $_ }) -join " ")
    & cmd.exe /s /c $cmd
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

if (Test-Path $objDir) {
    Remove-Item -LiteralPath $objDir -Recurse -Force
}

Write-Host "Built $OutputPath"
