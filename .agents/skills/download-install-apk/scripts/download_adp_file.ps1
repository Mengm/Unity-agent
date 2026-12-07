[CmdletBinding(DefaultParameterSetName = 'List')]
param(
    [Parameter(Mandatory)]
    [ValidateSet('apk','zip')]
    [string]$FileType,

    [Parameter(Mandatory)]
    [ValidateRange(1, [int]::MaxValue)]
    [int]$AppId,

    [Parameter(Mandatory, ParameterSetName = 'Download')]
    [ValidateNotNullOrEmpty()]
    [string]$FileName,

    [Parameter(ParameterSetName = 'Download')]
    [ValidateRange(1, [int]::MaxValue)]
    [int]$FileId,

    [Parameter(ParameterSetName = 'Download')]
    [string]$DownloadDir,

    [ValidateRange(1, 86400)]
    [int]$TimeoutSeconds = 900
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

if ($PSCmdlet.ParameterSetName -eq 'Download' -and
    ($FileName.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or
     [IO.Path]::GetExtension($FileName) -ine ".$FileType")) {
    throw "FileName must be a single .$FileType filename."
}

try {
    Add-Type -AssemblyName System.Security
    $store = Join-Path $env:USERPROFILE '.agents/credentials/unity-workflow.json'
    $config = [IO.File]::ReadAllText($store) | ConvertFrom-Json -ErrorAction Stop
    if ($config.version -ne 1) { throw 'Unknown credential format' }
    $blob = [Convert]::FromBase64String($config.protected.adp)
    $token = [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect(
        $blob, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser))
} catch {
    throw 'Run jnpm credentials set adp or import the encrypted workflow bundle.'
}
if ($token -isnot [string] -or [string]::IsNullOrWhiteSpace($token) -or $token -match '[\r\n]') {
    throw 'The ADP token must be a nonempty, single-line value.'
}
$headers = @{ 'PRIVATE-TOKEN' = $token }
$appUrl = "https://api.jn.bytedance.net/adp/v1/open-api/projects/apps/$AppId"

function Invoke-AdpGet {
    param([string]$Uri)

    try {
        $response = Invoke-RestMethod -Uri $Uri -Method Get -Headers $headers -MaximumRedirection 0 -TimeoutSec $TimeoutSeconds -UseBasicParsing
    } catch {
        if ($_.Exception.Response) {
            throw "ADP OpenAPI request failed with HTTP $([int]$_.Exception.Response.StatusCode)."
        }
        throw 'ADP OpenAPI request failed. Check network access.'
    }
    if ([string]$response.errorCode -cne '0' -or $null -eq $response.payload) {
        throw 'ADP OpenAPI rejected the request. Check the app or file ID and token access.'
    }
    $response.payload
}

$app = Invoke-AdpGet -Uri $appUrl
if ($app.id -ne $AppId) { throw 'ADP OpenAPI returned an unexpected app ID.' }
$activeFiles = @($app.files | Where-Object { -not $_.isDeleted -and $_.fullName -like "*.$FileType" })
if ($PSCmdlet.ParameterSetName -eq 'List') {
    $activeFiles | Select-Object id, fullName, size
    return
}

$matchingFiles = @($activeFiles | Where-Object { $_.fullName -ceq $FileName -and (-not $FileId -or $_.id -eq $FileId) })
if ($matchingFiles.Count -eq 0) { throw 'No active file matches the exact filename and file ID.' }
if ($matchingFiles.Count -gt 1) { throw 'Multiple files share this filename. List the files and pass the exact -FileId.' }

$selectedFileId = [int]$matchingFiles[0].id
if ($selectedFileId -le 0) { throw 'ADP OpenAPI returned an invalid file ID.' }
if (-not $DownloadDir) { $DownloadDir = Join-Path $env:USERPROFILE 'Downloads' }
$directory = Get-Item -LiteralPath $DownloadDir
if ($directory -isnot [IO.DirectoryInfo]) { throw 'DownloadDir must be an existing filesystem directory.' }

$destination = Join-Path $directory.FullName $FileName
$partialPath = "$destination.adp-download"
foreach ($occupiedPath in @($destination, "$destination.crdownload", $partialPath)) {
    if (Test-Path -LiteralPath $occupiedPath) {
        throw "A file or download already exists at $occupiedPath."
    }
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.File]::Open($partialPath, [IO.FileMode]::CreateNew).Dispose()
try {
    $download = Invoke-AdpGet -Uri "$appUrl/file-objects/$selectedFileId/url"
    $downloadUri = $null
    if (-not [Uri]::TryCreate([string]$download.url, [UriKind]::Absolute, [ref]$downloadUri) -or
        $downloadUri.Scheme -cne 'https' -or $downloadUri.UserInfo) {
        throw 'ADP OpenAPI did not return an HTTPS download URL.'
    }
    try {
        Invoke-WebRequest -Uri $downloadUri -OutFile $partialPath -MaximumRedirection 0 -TimeoutSec $TimeoutSeconds -UseBasicParsing | Out-Null
    } catch {
        if ($_.Exception.Response) {
            throw "ADP file download failed with HTTP $([int]$_.Exception.Response.StatusCode)."
        }
        throw 'ADP file download failed. Check the network and destination directory.'
    }

    try {
        $archive = [IO.Compression.ZipFile]::OpenRead($partialPath)
        try {
            if (-not $archive.Entries.Count) { throw 'Empty archive.' }
            if ($FileType -eq 'apk' -and $null -eq $archive.GetEntry('AndroidManifest.xml')) {
                throw 'Missing Android manifest.'
            }
        } finally {
            $archive.Dispose()
        }
    } catch {
        throw "Invalid or incomplete $FileType archive."
    }
    $expectedSize = [string]$matchingFiles[0].size
    if ($FileType -eq 'zip' -and $expectedSize -match '^[1-9][0-9]*$' -and
        (Get-Item -LiteralPath $partialPath).Length -ne [long]$expectedSize) {
        throw 'ZIP size differs from ADP metadata.'
    }
    [IO.File]::Move($partialPath, $destination)
} finally {
    [IO.File]::Delete($partialPath)
}

Write-Output "$($FileType.ToUpperInvariant())_PATH=$destination"
