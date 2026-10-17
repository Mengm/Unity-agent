[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$PackageDir,

    [Parameter(Mandatory = $true)]
    [string]$UnityBuildRoot,

    [Parameter(Mandatory = $true)]
    [ValidateSet('win64_player_development_il2cpp', 'win64_player_nondevelopment_il2cpp')]
    [string]$PlayerVariation,

    [string]$GeneratedCppDir
)

$ErrorActionPreference = 'Stop'

function Resolve-RequiredPath([string]$Path, [string]$Label) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "$Label not found: $Path"
    }
    (Resolve-Path -LiteralPath $Path).Path
}

function Resolve-FirstExistingPath([string[]]$Paths, [string]$Label) {
    foreach ($path in $Paths) {
        if (Test-Path -LiteralPath $path) {
            return (Resolve-Path -LiteralPath $path).Path
        }
    }
    throw "$Label not found. Checked: $($Paths -join '; ')"
}

$package = Resolve-RequiredPath $PackageDir 'Package directory'
$unityBuild = Resolve-RequiredPath $UnityBuildRoot 'UnityBuild directory'
$packageUnityPlayer = Resolve-RequiredPath (Join-Path $package 'UnityPlayer.dll') 'Package UnityPlayer.dll'
$packageGameAssembly = Resolve-RequiredPath (Join-Path $package 'GameAssembly.dll') 'Package GameAssembly.dll'
$variation = Resolve-RequiredPath (Join-Path $unityBuild "WindowsStandaloneSupport\Variations\$PlayerVariation") 'Player variation'
$candidateUnityPlayer = Resolve-RequiredPath (Join-Path $variation 'UnityPlayer.dll') 'Candidate UnityPlayer.dll'
$il2cpp = Resolve-FirstExistingPath @(
    (Join-Path $unityBuild 'WindowsEditor\Data\il2cpp\build\deploy\il2cpp.exe'),
    (Join-Path $unityBuild 'WindowsEditor\x64\Release\Data\il2cpp\build\deploy\il2cpp.exe')
) 'IL2CPP compiler'

if ([string]::IsNullOrWhiteSpace($GeneratedCppDir)) {
    $GeneratedCppDir = Join-Path (Split-Path -Parent $package) 'BackUpThisFolder_ButDontShipItWithYourGame\il2cppOutput'
}
$generated = Resolve-RequiredPath $GeneratedCppDir 'Generated C++ directory'
$cppCount = @(Get-ChildItem -LiteralPath $generated -Filter '*.cpp' -File).Count
if ($cppCount -eq 0) {
    throw "No generated .cpp files found: $generated"
}

$packageVersion = (Get-Item -LiteralPath $packageUnityPlayer).VersionInfo.ProductVersion
$candidateVersion = (Get-Item -LiteralPath $candidateUnityPlayer).VersionInfo.ProductVersion
$baselibDll = Join-Path $variation 'baselib.dll'
$baselibImportLibrary = Join-Path $variation 'baselib.dll.lib'
$baseLibReady = (Test-Path -LiteralPath $baselibDll) -and (Test-Path -LiteralPath $baselibImportLibrary)

[ordered]@{
    ReadyToAttemptCompile = $baseLibReady
    PackageDir = $package
    GeneratedCppDir = $generated
    GeneratedCppCount = $cppCount
    PlayerVariation = $PlayerVariation
    Il2CppCompiler = $il2cpp
    BaseLibReady = $baseLibReady
    PackageUnityPlayerProductVersion = $packageVersion
    CandidateUnityPlayerProductVersion = $candidateVersion
    EngineRevisionMatches = $packageVersion -eq $candidateVersion
    PackageUnityPlayerSha256 = (Get-FileHash -LiteralPath $packageUnityPlayer -Algorithm SHA256).Hash
    CandidateUnityPlayerSha256 = (Get-FileHash -LiteralPath $candidateUnityPlayer -Algorithm SHA256).Hash
    OriginalGameAssemblySha256 = (Get-FileHash -LiteralPath $packageGameAssembly -Algorithm SHA256).Hash
} | ConvertTo-Json -Depth 3

if (-not $baseLibReady) {
    throw "BaseLib artifacts are incomplete in: $variation"
}
