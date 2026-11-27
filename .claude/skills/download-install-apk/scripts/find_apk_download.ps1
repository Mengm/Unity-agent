param(
    [Parameter(Mandatory=$true)][string]$FileName,
    [string[]]$DownloadDirs,
    [ValidateRange(1,86400)][int]$TimeoutSeconds = 900,
    [datetime]$StartedAfterUtc = [datetime]::MinValue
)
$ErrorActionPreference = 'Stop'
if ([IO.Path]::GetFileName($FileName) -ne $FileName -or [IO.Path]::GetExtension($FileName) -ine '.apk') {
    throw 'FileName must be a single .apk filename, not a path.'
}
if (-not $DownloadDirs) {
    $DownloadDirs = @(
        (Join-Path $env:USERPROFILE 'Downloads')
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Container }
}
if (-not $DownloadDirs) { throw 'Pass -DownloadDirs for the actual browser download destination.' }
$deadline = [datetime]::UtcNow.AddSeconds($TimeoutSeconds)
$previous = @{}
while ([datetime]::UtcNow -lt $deadline) {
    foreach ($dir in $DownloadDirs) {
        $path = Join-Path $dir $FileName
        if (Test-Path -LiteralPath "$path.crdownload") {
            $previous.Remove($path)
            Write-Host "Partial download: $path.crdownload"
            continue
        }
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { $previous.Remove($path); continue }
        $item = Get-Item -LiteralPath $path
        if ($item.Length -le 0 -or $item.LastWriteTimeUtc -lt $StartedAfterUtc.ToUniversalTime()) { continue }
        $signature = "$($item.Length):$($item.LastWriteTimeUtc.Ticks)"
        if ($previous[$path] -eq $signature) {
            $stream = $null
            try {
                $stream = [IO.File]::Open($item.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::None)
                Write-Output "APK_PATH=$($item.FullName)"
                return
            } catch [IO.IOException] {
                # A downloader or another writer still owns the file.
            } finally {
                if ($stream) { $stream.Dispose() }
            }
        }
        $previous[$path] = $signature
    }
    Start-Sleep -Milliseconds 500
}
throw "Timed out waiting for a completed APK: $FileName"
