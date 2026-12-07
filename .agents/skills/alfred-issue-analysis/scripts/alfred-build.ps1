[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$JobPath,
    [string]$ValuesFile,
    [switch]$ConfirmBuild
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($JobPath -notmatch '^/[^/?#%\\\x00-\x1f]+(?:/[^/?#%\\\x00-\x1f]+)*$' -or
    $JobPath -match '(?:^|/)\.{1,2}(?:/|$)') {
    throw 'Pass a decoded full Alfred job path with a leading slash.'
}
$job = [uri]::EscapeDataString($JobPath)
$path = "/v1/jobs/$job"
$get = Join-Path $PSScriptRoot 'alfred-get.ps1'
$info = (& $get -Path $path | ConvertFrom-Json).payload
if ($info.name -cne $JobPath) { throw 'Alfred returned a different job.' }
if ($info.executable -isnot [bool] -or -not $info.executable -or
    $info.disabled -isnot [bool] -or $info.disabled) {
    throw 'Alfred job is disabled or not executable by this identity.'
}

# Match the UI's flat values object. Never replay a previous build's environment.
$keys = @()
if ($PSBoundParameters.ContainsKey('ValuesFile')) {
    try {
        $json = [IO.File]::ReadAllText((Get-Item -LiteralPath $ValuesFile).FullName)
        $values = ConvertFrom-Json -InputObject $json -ErrorAction Stop
    } catch { throw 'Cannot read the UTF-8 JSON values file.' }
    if ($json.TrimStart() -notmatch '^\{' -or $values -isnot [pscustomobject]) {
        throw 'Expected one JSON object of build parameters.'
    }
    $keys = @($values.PSObject.Properties | ForEach-Object { $_.Name })
    foreach ($key in $keys) {
        $field = @($info.params | Where-Object { $_.key -ceq $key })
        if ($field.Count -ne 1 -or $field[0].hidden -or $field[0].readonly) {
            throw 'Unknown, hidden or read-only build parameter. Review the current job form.'
        }
    }
}
if (-not $ConfirmBuild) {
    [pscustomobject]@{
        Job = $JobPath
        DryRun = $true
        Executable = $info.executable
        Disabled = $info.disabled
        ParameterCount = @($info.params).Count
        ShortcutCount = @($info.shortcuts).Count
        ProvidedKeys = $keys
    }
    return
}
if ($keys.Count -eq 0) { throw 'An explicit nonempty values file is required to submit a build.' }
. (Join-Path $PSScriptRoot 'alfred-authorization.ps1')
$authorization = Get-AlfredAuthorization
$request = @{
    Uri = "https://api.jn.bytedance.net/alfred$path/execute"
    Method = 'Post'
    Headers = @{ Authorization = "Basic $authorization" }
    ContentType = 'application/json; charset=utf-8'
    Body = [Text.Encoding]::UTF8.GetBytes(($values | ConvertTo-Json -Depth 50 -Compress))
    MaximumRedirection = 0
    TimeoutSec = 60
    UseBasicParsing = $true
}
try {
    $result = Invoke-RestMethod @request
} catch {
    throw 'Alfred submission could not be verified. Check queue and records before retrying.'
}
if ([string]$result.errorCode -cne '0' -or $null -eq $result.payload) {
    throw 'Alfred did not confirm submission. Check permissions and queue before retrying.'
}
$queue = $result.payload.queueId
if ($null -eq $queue -and [string]$result.payload -match '^\d+$') { $queue = $result.payload }
if ([string]$queue -notmatch '^\d+$') { $queue = $null }
[pscustomobject]@{ Job=$JobPath; DryRun=$false; QueueId=$queue; CheckRecords=$true }
