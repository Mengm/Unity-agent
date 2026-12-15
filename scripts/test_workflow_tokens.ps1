# Offline contract tests. Network calls and launches are intercepted in this process.
$ErrorActionPreference = 'Stop'
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('adp fixture ' + [guid]::NewGuid())
$root = Join-Path $fixture 'skills'
$pc = Join-Path $root 'download-run-pc-zip/scripts/download_extract_run_pc_zip.ps1'
$apk = Join-Path $root 'download-install-apk/scripts/download_adp_apk.ps1'
$alfred = Join-Path $root 'alfred-issue-analysis/scripts/alfred-get.ps1'
$oldEnv = @{}
foreach ($name in 'USERPROFILE','ADP_TOKEN','ADP_CREDENTIAL_FILE','ALFRED_USERNAME','ALFRED_TOKEN','ALFRED_CREDENTIAL_FILE') {
    $oldEnv[$name] = [Environment]::GetEnvironmentVariable($name)
}
function Assert-True($ok, $label) { if (-not $ok) { throw "Failed: $label" } }
function Expect-Failure([scriptblock]$Action, $pattern) {
    try { & $Action | Out-Null } catch {
        if ($_.Exception.Message -notmatch $pattern) { throw }
        return
    }
    throw "Expected failure: $pattern"
}
function Start-Process { throw 'Unexpected process launch' }
function Invoke-RestMethod {
    param($Uri,$Method,$Headers,$MaximumRedirection,$TimeoutSec,[switch]$UseBasicParsing,$Body,$ContentType)
    if ($Method -eq 'Post') {
        $counter.Posts++
        $basic = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('fixture:mock-alfred'))
        Assert-True ($Uri -ceq 'https://api.jn.bytedance.net/alfred/v1/jobs/%2Fteam%2Fjob/execute' -and
            $MaximumRedirection -eq 0 -and $Headers.Authorization -ceq "Basic $basic") 'Alfred POST auth'
        Assert-True (([Text.Encoding]::UTF8.GetString($Body) | ConvertFrom-Json).branch -ceq 'fixture') 'form values'
        if ($counter.Posts -gt 1) { throw 'timeout' }
        return @{errorCode=0;payload=@{queueId=345}}
    }
    Assert-True ($Method -eq 'Get' -and $MaximumRedirection -eq 0 -and $Headers['PRIVATE-TOKEN'] -ceq 'mock-adp') 'ADP auth'
    $endpoint = 'https://api.jn.bytedance.net/adp/v1/open-api/projects/apps/123'
    if ($Uri -eq $endpoint) {
        return @{errorCode=0;payload=@{id=123;files=$rows}}
    }
    Assert-True ($Uri -in @("$endpoint/file-objects/2/url","$endpoint/file-objects/3/url")) 'file ID or origin'
    return @{errorCode=0;payload=@{url=$signed}}
}
function Invoke-WebRequest {
    param($Uri,$Method,$Headers,$MaximumRedirection,$TimeoutSec,[switch]$UseBasicParsing,$OutFile)
    Assert-True ($MaximumRedirection -eq 0) 'redirect'
    if ($Uri.Host -eq 'api.jn.bytedance.net') {
        $basic = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('fixture:mock-alfred'))
        Assert-True ($Uri.AbsolutePath.StartsWith('/alfred/v1/jobs/') -and $Method -eq 'Get' -and
            $Headers.Authorization -ceq "Basic $basic" -and $Headers.Count -eq 1) 'Alfred auth'
        return @{Content=$responseJson}
    }
    Assert-True (-not $Headers -and $Uri.Host -eq 'objects.example.invalid') 'signed request was not isolated'
    $counter.Downloads++
    [IO.File]::Copy($archivePath,$OutFile,$true)
}
try {
    $null = New-Item -ItemType Directory -Path $fixture
    # Use only scripts, never the checkout's real bundle or local key.
    foreach ($skill in 'jnpm-cli','download-run-pc-zip','download-install-apk','alfred-issue-analysis') {
        $target = New-Item -ItemType Directory -Path (Join-Path $root "$skill/scripts") -Force
        Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot "../.agents/skills/$skill/scripts") -File -Filter '*.ps1' |
            Copy-Item -Destination $target.FullName
    }
    $data = New-Item -ItemType Directory -Path (Join-Path $fixture 'source')
    [IO.File]::WriteAllText((Join-Path $data.FullName 'AndroidManifest.xml'),'fixture')
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archivePath = Join-Path $fixture 'fixture.zip'
    [IO.Compression.ZipFile]::CreateFromDirectory($data.FullName,$archivePath)
    $counter = @{Downloads=0;Posts=0}
    $rows = @(
        [pscustomobject]@{id=1;fullName='package.zip';isDeleted=$true},
        [pscustomobject]@{id=2;fullName='package.zip';size=(Get-Item $archivePath).Length},
        [pscustomobject]@{id=3;fullName='app.apk'},
        [pscustomobject]@{id=4;fullName='package.zip'}
    )
    $env:USERPROFILE = $fixture
    $env:ADP_TOKEN='ignored'
    $env:ALFRED_TOKEN='ignored'
    $env:ALFRED_USERNAME='ignored'
    Add-Type -AssemblyName System.Security
    function Protect-Fixture([string]$s) {
        [Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Protect(
            [Text.Encoding]::UTF8.GetBytes($s), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser))
    }
    $folder = New-Item -ItemType Directory -Path (Join-Path $fixture '.agents/credentials') -Force
    $store = Join-Path $folder.FullName 'unity-workflow.json'
    Expect-Failure { & $apk -AppId 123 } 'credentials set adp'
    $basic = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('fixture:mock-alfred'))
    $config = @{version=1;protected=@{adp=(Protect-Fixture 'mock-adp');alfred=(Protect-Fixture $basic)}}
    [IO.File]::WriteAllText($store, ($config | ConvertTo-Json))
    $signed='https://objects.example.invalid/download?sig=fixture'
    $page='https://workflow.jn.bytedance.net/adp/projects/t3/apps/123'
    $list = @(& $pc -PageUrl $page -List)
    Assert-True ($list.Count -eq 2 -and $list[0].id -eq 2 -and $counter.Downloads -eq 0) 'ZIP listing'
    Expect-Failure { & $pc -AppId 123 -FileName 'package.zip' -NoRun } 'Multiple files'
    Expect-Failure { & $pc -PageUrl $page -AppId 124 -List } 'do not match'
    Expect-Failure { & $pc -PageUrl 'https://objects.example.invalid/adp/projects/t3/apps/123' -List } 'app page'
    Expect-Failure { & $pc -AppId 123 -FileName '../package.zip' -NoRun } 'exact ZIP'
    $argsZip = @{AppId=123;FileName='package.zip';FileId=2;DownloadDirs=@($fixture);NoRun=$true}
    $signed='http://objects.example.invalid/download'
    Expect-Failure { & $pc @argsZip } 'HTTPS download'
    $signed='https://objects.example.invalid/download?sig=fixture'
    $lines = @(& $pc @argsZip)
    Assert-True ($counter.Downloads -eq 1 -and ($lines -join '') -notmatch 'sig=|mock-adp') 'one isolated download'
    Assert-True (Test-Path -LiteralPath (Join-Path $fixture 'ExtractedPcPackages/package/AndroidManifest.xml')) 'extraction'
    Expect-Failure { & $pc @argsZip } 'already exists'
    Assert-True ($counter.Downloads -eq 1) 'no duplicate transfer'
    $list = @(& $apk -AppId 123)
    Assert-True ($list.Count -eq 1 -and $list[0].id -eq 3) 'APK listing'
    $line = & $apk -AppId 123 -FileName 'app.apk' -DownloadDir $fixture
    Assert-True ($line -like 'APK_PATH=*' -and $counter.Downloads -eq 2) 'legacy APK entry'
    $buildTool = Join-Path $root 'alfred-issue-analysis/scripts/alfred-build.ps1'
    $responseJson='{"errorCode":0,"payload":{"name":"/team/job","executable":true,"disabled":false,"params":[{"key":"branch"},{"key":"private","hidden":true},{"key":"fixed","readonly":true}],"shortcuts":[]}}'
    $valuesFile=Join-Path $fixture 'params.json'
    $form=@{JobPath='/team/job';ValuesFile=$valuesFile}
    Expect-Failure { & $buildTool -JobPath '/team/job' -ConfirmBuild } 'explicit nonempty'
    Expect-Failure { & $buildTool -JobPath '/team/../job' } 'decoded full'
    Expect-Failure { & $buildTool -JobPath '/team/other' } 'different job'
    foreach ($key in 'private','fixed','unknown') {
        [IO.File]::WriteAllText($valuesFile,('{"'+$key+'":"fixture"}'))
        Expect-Failure { & $buildTool @form -ConfirmBuild } 'Unknown, hidden'
    }
    [IO.File]::WriteAllText($valuesFile,'{"branch":"fixture"}')
    $preview=& $buildTool @form
    Assert-True ($preview.DryRun -and $preview.ParameterCount -eq 3 -and $counter.Posts -eq 0) 'dry run'
    $sent=& $buildTool @form -ConfirmBuild
    Assert-True ($sent.QueueId -eq 345 -and $counter.Posts -eq 1) 'single confirmed submission'
    Expect-Failure { & $buildTool @form -ConfirmBuild } 'Check queue'
    $responseJson=$responseJson.Replace('"disabled":false','"disabled":true')
    Expect-Failure { & $buildTool @form -ConfirmBuild } 'disabled'
    Assert-True ($counter.Posts -eq 2) 'no retry or disabled submission'
    $responseJson='{"errorCode":0,"payload":{"list":[]}}'
    $path='/v1/jobs/%2Fteam%2Fjob/records?pageNum=1&pageSize=10'
    $null = & $alfred -Path $path
    Expect-Failure { & $alfred -Path ($path + '&extra=1') } 'documented'
    Expect-Failure { & $alfred -Path '/v1/jobs/%2Ftest/builds/5/stop' } 'documented'
    $responseJson='{"errorCode":403,"payload":{}}'
    Expect-Failure { & $alfred -Path $path } 'rejected'
    'ADP ZIP, APK compatibility and Alfred preflight and mock submission checks passed.'
} finally {
    foreach ($name in $oldEnv.Keys) { [Environment]::SetEnvironmentVariable($name,$oldEnv[$name]) }
    $parent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\','/')
    if ((Test-Path -LiteralPath $fixture) -and
        (Split-Path -Parent (Resolve-Path -LiteralPath $fixture).Path) -eq $parent -and
        (Split-Path -Leaf $fixture) -match '^adp fixture [0-9a-f-]{36}$') {
        Remove-Item -LiteralPath $fixture -Recurse -Force
    }
}
