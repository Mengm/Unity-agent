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
$recordsPattern = '^/v1/jobs/[^/?#\\]+/records\?pageNum=[0-9]+&pageSize=[1-9][0-9]{0,2}$'
$jobPattern = '^/v1/jobs/%2[Ff][^/?#\\]+$'
if ($Path -cnotmatch $jobPattern -and $Path -cnotmatch $buildPathPattern -and $Path -cnotmatch $recordsPattern) {
    throw 'Use a documented Alfred job, records, build, artifact, stage, or raw-log API path.'
}
$uri = [uri]($apiRoot + $Path)
if ($uri.AbsoluteUri -cne ($apiRoot + $Path) -or $Path -match '(?i)%5c|%2e%2e|(?:^|/)\.\.?(?:/|$)') {
    throw 'The normalized URL must point to the specified Alfred API path.'
}

. (Join-Path $PSScriptRoot 'alfred-authorization.ps1')
$authorization = Get-AlfredAuthorization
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
    $content = $response.Content
    if ($content -is [byte[]]) { $content = [Text.Encoding]::UTF8.GetString($content) }
    if ($Path -notmatch '/(?:raw-log|artifacts/.+)$') {
        try { $envelope = ConvertFrom-Json -InputObject $content -ErrorAction Stop }
        catch { throw 'Alfred did not return a JSON response.' }
        if ([string]$envelope.errorCode -cne '0' -or $null -eq $envelope.payload) {
            throw 'Alfred OpenAPI rejected the request or returned no payload.'
        }
    }
    $content
}
