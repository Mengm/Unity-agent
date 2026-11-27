[CmdletBinding(DefaultParameterSetName = 'List')]
param(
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
     [IO.Path]::GetExtension($FileName) -ine '.apk')) {
    throw 'FileName must be a single .apk filename.'
}

$credentialPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'adp.credential.json'
try {
    $credential = Get-Content -LiteralPath $credentialPath -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop
} catch {
    throw 'Set the token in the skill directory''s adp.credential.json.'
}
if ($credential.token -isnot [string] -or [string]::IsNullOrWhiteSpace($credential.token) -or
    $credential.token -match '[\r\n]') {
    throw 'adp.credential.json must contain a nonempty, single-line token.'
}

$headers = @{ 'PRIVATE-TOKEN' = $credential.token }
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
    if ($null -eq $response.errorCode -or $response.errorCode -ne 0) {
        throw 'ADP OpenAPI rejected the request. Check the app or file ID and token access.'
    }
    $response.payload
}

$app = Invoke-AdpGet -Uri $appUrl
if ($app.id -ne $AppId) { throw 'ADP OpenAPI returned an unexpected app ID.' }
$apkFiles = @($app.files | Where-Object { -not $_.isDeleted -and $_.fullName -like '*.apk' })
if ($PSCmdlet.ParameterSetName -eq 'List') {
    $apkFiles | Select-Object id, fullName, size
    return
}

$matchingFiles = @($apkFiles | Where-Object { $_.fullName -ceq $FileName -and (-not $FileId -or $_.id -eq $FileId) })
if ($matchingFiles.Count -eq 0) { throw 'The app has no active APK matching the exact filename and file ID.' }
if ($matchingFiles.Count -gt 1) { throw 'Multiple files share this filename. List the APKs and pass the exact -FileId.' }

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
            if ($null -eq $archive.GetEntry('AndroidManifest.xml')) {
                throw 'Missing Android manifest.'
            }
        } finally {
            $archive.Dispose()
        }
    } catch {
        throw 'The downloaded response is not a complete APK archive with an Android manifest.'
    }
    [IO.File]::Move($partialPath, $destination)
} finally {
    [IO.File]::Delete($partialPath)
}

Write-Output "APK_PATH=$destination"
