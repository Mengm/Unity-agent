param(
    [Parameter(Mandatory=$true)][string]$EditorPath,
    [Parameter(Mandatory=$true)][string]$PlayerExecutablePath,
    [Parameter(Mandatory=$true)][string]$PlayerLogPath,
    [Parameter(Mandatory=$true)][UInt32]$ExpectedGuid,
    [Parameter(Mandatory=$true)][string]$OutputDirectory,
    [Parameter(Mandatory=$true)][string]$SceneAndCamera,
    [string]$Target = '',
    [ValidateRange(1,1000)][int]$Frames = 120,
    [ValidateRange(0,60)][int]$DiscardFrames = 2,
    [switch]$CaptureNow,
    [switch]$Wait
)
$ErrorActionPreference = 'Stop'
$editor = (Resolve-Path -LiteralPath $EditorPath).Path
$playerExe = (Resolve-Path -LiteralPath $PlayerExecutablePath).Path
$playerLog = (Resolve-Path -LiteralPath $PlayerLogPath).Path
if ([IO.Path]::GetExtension($playerExe) -ne '.exe') { throw 'PlayerExecutablePath must name a Windows executable.' }
if (![IO.Path]::IsPathRooted($OutputDirectory)) { throw 'OutputDirectory must be absolute.' }
$run = [IO.Path]::GetFullPath($OutputDirectory)
$package = Split-Path -Parent $playerExe
$skillDir = Split-Path -Parent $PSScriptRoot
foreach ($protectedRoot in @($skillDir, $package)) {
    $rootPath = [IO.Path]::GetFullPath($protectedRoot).TrimEnd([char[]]'\/')
    if ($run -eq $rootPath -or $run.StartsWith($rootPath + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose an output directory outside the skill and package directories.'
    }
}
if (Test-Path -LiteralPath $run) { throw 'OutputDirectory already exists; use a fresh run directory.' }
$players = @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and [string]::Equals($_.ExecutablePath, $playerExe, [StringComparison]::OrdinalIgnoreCase) })
if ($players.Count -ne 1) { throw 'Exactly one instance of the specified Player must already be running.' }
$guidMatches = [regex]::Matches((Get-Content -LiteralPath $playerLog -Raw), '\[Guid\]\s+(\d+)')
if ($guidMatches.Count -eq 0 -or [UInt32]$guidMatches[$guidMatches.Count - 1].Groups[1].Value -ne $ExpectedGuid) {
    throw 'ExpectedGuid must match the latest [Guid] in the current Player log. Use neither EditorId nor boot.config GUID.'
}
$playerProcess = Get-Process -Id $players[0].ProcessId -ErrorAction Stop
if (!$playerProcess.Responding) { throw 'The target Player is not responding before capture.' }
$loadedPlayerModule = @($playerProcess.Modules | Where-Object { $_.ModuleName -eq 'UnityPlayer.dll' })
$expectedModule = Join-Path $package 'UnityPlayer.dll'
if ($loadedPlayerModule.Count -ne 1 -or ![string]::Equals($loadedPlayerModule[0].FileName, $expectedModule, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'The process must expose the expected package UnityPlayer.dll. This launcher supports Windows standalone packages.'
}
# Each run owns a minimal project; Unity never modifies the bundled template.
$template = Join-Path $skillDir 'assets/receiver-project'
New-Item -ItemType Directory -Path $run | Out-Null
$harness = Join-Path $run 'receiver-project'
Copy-Item -LiteralPath $template -Destination $harness -Recurse
$sourceFiles = @($editor, $playerExe, $expectedModule, (Join-Path $harness 'Assets/Editor/CapturePlayerProfile.cs'))
$gameAssembly = Join-Path $package 'GameAssembly.dll'
if (Test-Path -LiteralPath $gameAssembly) { $sourceFiles += $gameAssembly }
$bootConfigPath = Join-Path $package (([IO.Path]::GetFileNameWithoutExtension($playerExe)) + '_Data/boot.config')
if (Test-Path -LiteralPath $bootConfigPath) { $sourceFiles += $bootConfigPath }
$hashes = @(foreach ($file in $sourceFiles) {
    $item = Get-Item -LiteralPath $file
    [ordered]@{ path=$item.FullName; bytes=$item.Length; sha256=(Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() }
})
[ordered]@{
    observedUtc=[DateTime]::UtcNow.ToString('o'); pid=$players[0].ProcessId;
    responding=$playerProcess.Responding; loadedModulePath=$loadedPlayerModule[0].FileName;
    loadedModuleSha256=($hashes | Where-Object { $_.path -eq $expectedModule }).sha256;
    verification='OS module path verified; SHA256 describes the backing file, not mapped process memory.'
} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $run 'runtime-verification.json') -Encoding utf8
$signal = Join-Path $run 'start.signal'
$result = Join-Path $run 'capture-result.json'
$profile = Join-Path $run 'capture.data'
$log = Join-Path $run 'Editor-capture.log'
$argsList = @('-batchmode', '-nographics', '-noUpm', '-projectPath', $harness,
    '-executeMethod', 'CapturePlayerProfile.Run',
    '-playerCaptureDestination', $profile, '-playerCaptureSignal', $signal,
    '-playerCaptureResult', $result, '-playerCaptureExpectedGuid', [string]$ExpectedGuid,
    '-playerCaptureFrames', [string]$Frames, '-playerCaptureDiscard', [string]$DiscardFrames,
    '-logFile', $log)
if ($Target) { $argsList += @('-playerCaptureTarget', $Target) }
$bootConfig = if (Test-Path -LiteralPath $bootConfigPath) { @(Get-Content -LiteralPath $bootConfigPath) } else { $null }
$manifest = [ordered]@{
    createdUtc=[DateTime]::UtcNow.ToString('o'); package=$package; playerExecutable=$playerExe;
    playerPid=$players[0].ProcessId; playerArguments=$players[0].CommandLine;
    playerLog=$playerLog; expectedPlayerGuid=$ExpectedGuid;
    editor=$editor; editorArguments=$argsList; hashes=$hashes;
    bootConfigPath=$bootConfigPath; bootConfig=$bootConfig; sceneAndCamera=$SceneAndCamera;
    requestedFrames=$Frames; discardInitialFrames=$DiscardFrames;
    profilerSettings=[ordered]@{ enabledAreas=@('CPU','Rendering'); profileEditor=$false; deepProfiling=$false; profileGPU=$false; memoryRecordMode='None'; historyFrames=4096 };
    captureWindow='Result gives exact inclusive frame_index bounds; .data may include discarded and in-flight tail frames.';
    harnessPid=$null; receiverExitCode=$null
}
$manifestPath = Join-Path $run 'provenance.json'
$manifest | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $manifestPath -Encoding utf8
if ($CaptureNow) { [IO.File]::WriteAllText($signal, [DateTime]::UtcNow.ToString('o')) }
# Start-Process joins the argument array: quote each complete argument.
$quotedArgs = foreach ($arg in $argsList) {
    if ($arg.Contains('"')) { throw 'Arguments cannot contain a double quote.' }
    '"' + $arg + '"'
}
$process = Start-Process -FilePath $editor -ArgumentList $quotedArgs -WorkingDirectory $harness -WindowStyle Hidden -PassThru
$manifest['harnessPid'] = $process.Id
$manifest | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $manifestPath -Encoding utf8
[pscustomobject]@{ HarnessPid=$process.Id; RunDirectory=$run; Result=$result; StartSignal=$signal; Profile=$profile; Log=$log }
if ($Wait) {
    $process.WaitForExit()
    $process.Refresh()
    $manifest['receiverExitCode'] = $process.ExitCode
    $manifest | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $manifestPath -Encoding utf8
    if ($process.ExitCode -ne 0) { throw "Profiler receiver failed with exit code $($process.ExitCode). Read $result and $log." }
    & (Join-Path $PSScriptRoot 'verify-capture.ps1') -Directory $run
}
