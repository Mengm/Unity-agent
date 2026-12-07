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

& (Join-Path $PSScriptRoot 'download_adp_file.ps1') -FileType apk @PSBoundParameters
