# Windows PowerShell 5.1. Defaults to preview; never overwrites an existing installation.
[CmdletBinding(DefaultParameterSetName='Preview')]
param(
    [Parameter(Mandatory,ParameterSetName='Install')][switch]$Apply,
    [Parameter(Mandatory,ParameterSetName='Check')][switch]$Check,
    [string]$InstallDir = "$env:LOCALAPPDATA\SplitFlow",
    [string]$Package,
    [switch]$NoShortcuts,
    [Parameter(ParameterSetName='Install')][Security.SecureString]$PairingKey
)
$ErrorActionPreference = 'Stop'
$InstallDir = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
$sg = Join-Path $env:LOCALAPPDATA 'SGDevBox'
$profileName = 'SGDevBox-Desktop'
$profile = Get-ItemProperty -LiteralPath "HKCU:\Software\SimonTatham\PuTTY\Sessions\$profileName"
$plink = Join-Path $sg 'plink.exe'
$binHash = '3B05BED4DCBFCAF2CEA3DE786486D8BCC0354582B104A31DB67C3A7C27FF9B2C'
$zipHash = '51FE912F6B357ACA1863A747E9E521603C922FDC1557EECBEF5F1271186C76F1'
function Assert-Hash($File,$Expected) {
    if ((Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ne $Expected) { throw "SHA256 mismatch: $File" }
}
if (![Environment]::Is64BitOperatingSystem -or $profile.Protocol -ne 'ssh' -or $profile.PortNumber -ne 22 -or
    !$profile.HostName -or $profile.PortForwardings -or $profile.RemoteCommand -or $profile.LocalPortAcceptAll -or !$profile.AuthGSSAPI) {
    throw 'Expected x64 Windows and a dedicated Kerberos SSH profile without forwarding or remote commands.'
}
foreach ($name in 'krb5.ini','Kfw\Kerberos\bin\kinit.exe','Kfw\Kerberos\bin\klist.exe','Connect-SG.ps1') {
    if (!(Test-Path -LiteralPath (Join-Path $sg $name) -PathType Leaf)) { throw "Missing existing Devbox component: $name" }
}
if ((Get-AuthenticodeSignature -LiteralPath $plink).Status -ne 'Valid') { throw 'Invalid Plink signature.' }
$source = [IO.File]::ReadAllText((Join-Path $sg 'Connect-SG.ps1'))
$pins = @([regex]::Matches($source,'SHA256:[a-zA-Z0-9+/]{43}') | ForEach-Object Value | Sort-Object -Unique)
$login = [regex]::Match($source,'(?im)kinit\.exe.\s+-F\s+-l\s+1h\s+([a-z0-9._-]+)@([a-z0-9.-]+)\s*$')
if (!$pins.Count -or !$login.Success -or $profile.UserName -ne $login.Groups[1].Value) { throw 'Verify your SGDevBox key pins and account before pairing.' }
if (!((dotnet --list-runtimes) -match '^Microsoft.WindowsDesktop.App 8\.')) { throw '.NET 8 Desktop Runtime is required.' }
$cfg = [ordered]@{Profile=$profileName;Host=$profile.HostName;Realm=$login.Groups[2].Value;Pins=$pins;PlinkHash=(Get-FileHash $plink).Hash;SingBoxHash=$binHash}
$links = @()
if (!$NoShortcuts) {
    $shell = New-Object -ComObject WScript.Shell
    $links = @('DesktopDirectory','Programs') | ForEach-Object { Join-Path ([Environment]::GetFolderPath($_)) 'SplitFlow.lnk' }
}
function Check-Installation {
    foreach ($name in 'settings.json','client.dpapi','SplitFlow.exe','SplitFlow.dll','SplitFlow.runtimeconfig.json','SplitFlow.deps.json','Login.ps1','agy.cmd','sing-box.exe') {
        $file = Get-Item -LiteralPath (Join-Path $InstallDir $name)
        if (!$file.Length -or $file.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) { throw "Unexpected file: $name" }
    }
    $installed = Get-Content -LiteralPath "$InstallDir\settings.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($name in 'Profile','Host','Realm','PlinkHash','SingBoxHash') {
        if ($installed.$name -ne $cfg[$name]) { throw "Profile mismatch: $name" }
    }
    if (Compare-Object $pins $installed.Pins -CaseSensitive) { throw 'SSH host keys changed.' }
    Assert-Hash "$InstallDir\sing-box.exe" $binHash
    foreach ($name in 'Login.ps1','agy.cmd') { Assert-Hash "$InstallDir\$name" (Get-FileHash -LiteralPath "$PSScriptRoot\$name").Hash }
    foreach ($path in $links) {
        if (!(Test-Path -LiteralPath $path)) { throw "Missing shortcut: $path" }
        $link = $shell.CreateShortcut($path)
        if ($link.TargetPath -ne "$InstallDir\SplitFlow.exe" -or $link.Arguments -ne '--connect') { throw 'Unexpected shortcut target.' }
    }
    Write-Host 'PASS: installation layout, SSH profile, package hash, launch scripts and requested shortcuts. No live credentials read.'
}
if (Test-Path -LiteralPath $InstallDir) {
    Check-Installation
    Write-Host 'Already installed. Nothing overwritten; no re-pair or restart.'
    return
}
if ($Check) { throw 'No installation at the selected destination.' }
foreach ($link in $links) { if (Test-Path -LiteralPath $link) { throw "Shortcut conflict: $link" } }
if (!((dotnet --list-sdks) -match '^(8|9|[1-9][0-9])\.')) { throw 'Build requires .NET SDK 8+ with net8.0 Windows targeting and apphost packs.' }
if ($Package) { $Package = (Resolve-Path -LiteralPath $Package).Path; Assert-Hash $Package $zipHash }
else { Get-Command winget.exe -ErrorAction Stop | Out-Null }
Write-Host "Plan: build client, verify sing-box 1.14.9, pair for this Windows user and install in $InstallDir. Shortcuts: $($links.Count)"
if (!$Apply) { return }
Add-Type -AssemblyName System.IO.Compression.FileSystem
Add-Type -AssemblyName System.Security
$stage = Join-Path (Split-Path -Parent $InstallDir) ('SplitFlow-stage-' + [guid]::NewGuid().ToString('N'))
$dest = Join-Path $stage 'client'
$created = @()
$moved = $false
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    if (!$Package) {
        $download = New-Item -ItemType Directory -Path "$stage\download"
        & winget.exe download --id SagerNet.sing-box -e --version 1.14.9 --architecture x64 --source winget --disable-interactivity --download-directory $download.FullName --skip-license
        if ($LASTEXITCODE) { throw 'WinGet download failed' }
        $zips = @(Get-ChildItem -LiteralPath $download.FullName -File -Filter '*.zip')
        if ($zips.Count -ne 1) { throw 'Expected a single WinGet ZIP.' }
        $Package = $zips[0].FullName
    }
    Assert-Hash $Package $zipHash
    $unpack = New-Item -ItemType Directory -Path "$stage\unpack"
    $zip = [IO.Compression.ZipFile]::OpenRead($Package)
    try {
        $entry = $zip.GetEntry('sing-box-1.14.9-windows-amd64/sing-box.exe')
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, "$unpack\sing-box.exe")
    } finally { $zip.Dispose() }
    Assert-Hash "$unpack\sing-box.exe" $binHash
    & dotnet publish "$PSScriptRoot\SplitFlow.csproj" -c Release --artifacts-path "$stage\build" -o $dest --nologo
    if ($LASTEXITCODE) { throw 'Client build failed.' }
    Copy-Item -LiteralPath "$unpack\sing-box.exe","$PSScriptRoot\Login.ps1","$PSScriptRoot\agy.cmd" -Destination $dest
    [IO.File]::WriteAllText("$dest\settings.json", ($cfg | ConvertTo-Json))
    if (!$PairingKey) { $PairingKey = Read-Host 'SplitFlow pairing key from the NEW Devbox setup (not your password)' -AsSecureString }
    if ($PairingKey.Length -lt 43 -or $PairingKey.Length -gt 86) { throw 'Invalid pairing key length.' }
    $bytes = New-Object byte[] $PairingKey.Length
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($PairingKey)
    try {
        for ($i=0; $i -lt $bytes.Length; $i++) {
            $ch = [Runtime.InteropServices.Marshal]::ReadInt16($ptr,2*$i)
            if ($ch -lt 0 -or $ch -gt 127 -or [char]$ch -cnotmatch '^[A-Za-z0-9_-]$') { throw 'Invalid pairing key character.' }
            $bytes[$i] = $ch
        }
        $sealed = [Security.Cryptography.ProtectedData]::Protect($bytes,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser)
        [IO.File]::WriteAllBytes("$dest\client.dpapi",$sealed)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($ptr)
        [Array]::Clear($bytes,0,$bytes.Length)
    }
    [IO.Directory]::Move($dest,$InstallDir)
    $moved = $true
    foreach ($path in $links) {
        $tmpLink = Join-Path $stage 'SplitFlow.lnk'
        $item = $shell.CreateShortcut($tmpLink)
        $item.TargetPath = "$InstallDir\SplitFlow.exe"
        $item.Arguments = '--connect'
        $item.WorkingDirectory = $InstallDir
        $item.Description = 'SplitFlow - Google AI'
        $item.IconLocation = "$env:WINDIR\System32\shell32.dll,13"
        $item.Save()
        [IO.File]::Copy($tmpLink,$path,$false)
        $created += $path
    }
    Check-Installation
} catch {
    foreach ($path in $created) { if ($shell.CreateShortcut($path).TargetPath -eq "$InstallDir\SplitFlow.exe") { [IO.File]::Delete($path) } }
    if ($moved) { [IO.Directory]::Move($InstallDir,$dest) }
    throw
} finally {
    # The workspace is unique to this invocation, never an existing installation.
    if ((Test-Path -LiteralPath $stage) -and !((Get-Item -LiteralPath $stage).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint))) {
        Remove-Item -LiteralPath $stage -Recurse -Force
    }
}
