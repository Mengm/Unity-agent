[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$Path,

    [string]$OutFile
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$apiRoot = 'https://api.jn.bytedance.net/alfred'
$buildPathPattern = '^/v1/jobs/[^/?#\\]+/builds/[0-9]+(?:/(?:raw-log|artifacts(?:/[^?#\\]+)?|nodes/[^/?#\\]+/(?:raw-log|steps(?:/[^/?#\\]+/raw-log)?)))?$'
if ($Path -cnotmatch $buildPathPattern) {
    throw 'Use a documented Alfred build, artifact, stage, or raw-log API path.'
}

$uri = [uri]($apiRoot + $Path)
if (-not $uri.AbsolutePath.StartsWith('/alfred/', [StringComparison]::Ordinal) -or
    $uri.AbsolutePath.Substring('/alfred'.Length) -cnotmatch $buildPathPattern) {
    throw 'The normalized URL must point to an Alfred build API path.'
}

$credentialPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'alfred.credential.json'
if (-not (Test-Path -LiteralPath $credentialPath -PathType Leaf)) {
    throw 'Alfred credential is missing. Follow the setup instructions in SKILL.md.'
}

try {
    $credential = Get-Content -LiteralPath $credentialPath -Raw -Encoding UTF8 | ConvertFrom-Json
} catch {
    throw 'Alfred credential file could not be read as JSON.'
}
if ([string]::IsNullOrWhiteSpace($credential.username) -or [string]::IsNullOrWhiteSpace($credential.token)) {
    throw 'Alfred credential file must contain a username and token.'
}

$authorization = [Convert]::ToBase64String(
    [Text.Encoding]::UTF8.GetBytes("$($credential.username):$($credential.token)")
)
$request = @{
    Uri = $uri
    Method = 'Get'
    Headers = @{ Authorization = "Basic $authorization" }
    MaximumRedirection = 0
    TimeoutSec = 60
    UseBasicParsing = $true
}

if ($OutFile) {
    $request.OutFile = $OutFile
}

try {
    $response = Invoke-WebRequest @request
} catch {
    if ($_.Exception.Response) {
        throw "Alfred OpenAPI request failed with HTTP $([int]$_.Exception.Response.StatusCode)."
    }
    throw 'Alfred OpenAPI request failed. Check network access and the requested output path.'
}

if (-not $OutFile) {
    $response.Content
}
