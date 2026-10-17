[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$RepositoryPath,

    [Parameter(Mandatory = $true)]
    [ValidateSet('tracker', 'domain', 'research', 'handoff')]
    [string]$ArtifactKind,

    [string]$Feature,

    [string]$RegistryPath = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) '.codex\projects\registry.md')
)

$ErrorActionPreference = 'Stop'

function Normalize-Remote([string]$Remote) {
    $value = $Remote.Trim() -replace '\\', '/'
    $value = $value -replace '^git@([^:]+):', '$1/'
    $value = $value -replace '^ssh://(?:git@)?', ''
    $value = $value -replace '^https?://', ''
    $value = $value -replace '^([^/]+):', '$1/'
    $value = $value -replace '\.git$', ''
    return $value.TrimEnd('/').ToLowerInvariant()
}

function Read-Setting([string]$Text, [string]$Name) {
    $escaped = [regex]::Escape($Name)
    $pattern = '(?m)^\-\s+{0}:\s+`?([^`\r\n]+)`?\s*$' -f $escaped
    $match = [regex]::Match($Text, $pattern)
    if (-not $match.Success) {
        throw "Missing project setting '$Name'."
    }
    return $match.Groups[1].Value.Trim()
}

function Assert-OutsideRepository([string]$RepositoryRoot, [string]$Target) {
    $repo = [System.IO.Path]::GetFullPath($RepositoryRoot).TrimEnd('\', '/')
    $candidate = [System.IO.Path]::GetFullPath($Target).TrimEnd('\', '/')
    if ($candidate.Equals($repo, [System.StringComparison]::OrdinalIgnoreCase) -or
        $candidate.StartsWith($repo + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Artifact root must be outside the repository: $candidate"
    }
}

$repoRoot = (& git -C $RepositoryPath rev-parse --show-toplevel).Trim()
if ($LASTEXITCODE -ne 0 -or -not $repoRoot) {
    throw "Not a Git working tree: $RepositoryPath"
}

$origin = (& git -C $repoRoot remote get-url origin 2>$null).Trim()
$normalizedOrigin = if ($LASTEXITCODE -eq 0 -and $origin) { Normalize-Remote $origin } else { $null }

if (-not (Test-Path -LiteralPath $registryPath -PathType Leaf)) {
    throw "Project registry not found: $registryPath"
}

$entries = @()
foreach ($line in Get-Content -LiteralPath $registryPath) {
    $match = [regex]::Match($line, '^\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|\s*(?:`([^`]*)`|—)\s*\|\s*`([^`]+)`\s*\|')
    if ($match.Success) {
        $entries += [pscustomobject]@{
            ProjectKey = $match.Groups[1].Value
            RemoteMatcher = Normalize-Remote $match.Groups[2].Value
            RootFallback = $match.Groups[3].Value
            ConfigPath = $match.Groups[4].Value
        }
    }
}

$matches = if ($normalizedOrigin) {
    @($entries | Where-Object { $_.RemoteMatcher -eq $normalizedOrigin })
} else {
    @()
}
if ($matches.Count -eq 0) {
    $matches = @($entries | Where-Object {
        $_.RootFallback -and
        [System.IO.Path]::GetFullPath($_.RootFallback).Equals([System.IO.Path]::GetFullPath($repoRoot), [System.StringComparison]::OrdinalIgnoreCase)
    })
}
if ($matches.Count -ne 1) {
    $identity = if ($normalizedOrigin) { $normalizedOrigin } else { [System.IO.Path]::GetFullPath($repoRoot) }
    throw "Expected one project registry match for '$identity'; found $($matches.Count)."
}

$configPath = [System.IO.Path]::GetFullPath($matches[0].ConfigPath)
if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
    throw "Project configuration not found: $configPath"
}
$config = Get-Content -LiteralPath $configPath -Raw
$policy = Read-Setting $config 'Markdown policy'
if ($policy -ne 'external-only') {
    throw "Project Markdown policy must be 'external-only'; found '$policy'."
}

$settingName = switch ($ArtifactKind) {
    'tracker' { 'Tracker root' }
    'domain' { 'Domain root' }
    'research' { 'Research root' }
    'handoff' { 'Handoff root' }
}
$artifactRoot = [System.IO.Path]::GetFullPath((Read-Setting $config $settingName))
Assert-OutsideRepository $repoRoot $artifactRoot

$featureRoot = $artifactRoot
if ($Feature) {
    $featureRoot = if ($ArtifactKind -eq 'domain') {
        Join-Path (Join-Path $artifactRoot 'features') $Feature
    } else {
        Join-Path $artifactRoot $Feature
    }
    Assert-OutsideRepository $repoRoot $featureRoot
}

[pscustomobject]@{
    projectKey = $matches[0].ProjectKey
    repositoryRoot = [System.IO.Path]::GetFullPath($repoRoot)
    normalizedRemote = $normalizedOrigin
    projectConfig = $configPath
    markdownPolicy = $policy
    artifactKind = $ArtifactKind
    artifactRoot = $artifactRoot
    featureRoot = [System.IO.Path]::GetFullPath($featureRoot)
} | ConvertTo-Json -Compress
