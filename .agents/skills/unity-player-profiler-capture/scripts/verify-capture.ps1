param([Parameter(Mandatory=$true)][string]$Directory)
$ErrorActionPreference = 'Stop'
$run = (Resolve-Path -LiteralPath $Directory).Path
$result = Get-Content -LiteralPath (Join-Path $run 'capture-result.json') -Raw | ConvertFrom-Json
$manifest = Get-Content -LiteralPath (Join-Path $run 'provenance.json') -Raw | ConvertFrom-Json
if ($result.state -ne 'complete') { throw "Capture is not complete: $($result.state). $($result.error)" }
$expectedProfile = [IO.Path]::GetFullPath((Join-Path $run 'capture.data'))
if (![string]::Equals([IO.Path]::GetFullPath($result.destination), $expectedProfile, [StringComparison]::OrdinalIgnoreCase)) { throw 'Result destination does not match this run.' }
$profile = Get-Item -LiteralPath $expectedProfile
if ($profile.Length -le 0) { throw 'Profiler data is empty.' }
$sha = (Get-FileHash -LiteralPath $profile.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
if ($sha -ne $result.profileSha256) { throw 'Profiler data SHA256 mismatch.' }
$count = $result.lastMeasuredFrame - $result.firstMeasuredFrame + 1
if ($result.requestedFrames -le 0 -or $count -ne $result.requestedFrames -or $count -ne $manifest.requestedFrames) { throw 'Measured window does not contain the requested number of frames.' }
if ($result.firstCapturedFrame -lt 0 -or $result.firstMeasuredFrame -ne ($result.firstCapturedFrame + $result.discardInitialFrames) -or $result.lastMeasuredFrame -gt $result.lastCapturedFrame -or $result.discardInitialFrames -ne $manifest.discardInitialFrames) { throw 'Measured window lies outside the saved range or discard settings differ.' }
$unsignedGuid = ([int64]$result.targetGuid) -band 4294967295L
if ($null -eq $manifest.expectedPlayerGuid) { throw 'Provenance lacks expectedPlayerGuid; intended target identity cannot be verified.' }
if ($unsignedGuid -ne [int64]$manifest.expectedPlayerGuid) { throw 'Captured GUID does not match the intended Player.' }
$receiver = Get-CimInstance Win32_Process -Filter "ProcessId=$($manifest.harnessPid)" -ErrorAction Stop
if ($receiver -and $receiver.CommandLine -and $receiver.CommandLine.Contains($run)) { throw 'Receiver is still running; wait for it to exit.' }
if ($null -ne $manifest.receiverExitCode -and $manifest.receiverExitCode -ne 0) { throw 'Receiver exited unsuccessfully.' }
$player = Get-Process -Id $manifest.playerPid -ErrorAction SilentlyContinue
if ($player -and $manifest.playerExecutable -and ![string]::Equals($player.Path, $manifest.playerExecutable, [StringComparison]::OrdinalIgnoreCase)) { $player = $null }
[pscustomobject]@{
    State='verified'; Profile=$profile.FullName; Bytes=$profile.Length; SHA256=$sha;
    FirstMeasuredFrame=$result.firstMeasuredFrame; LastMeasuredFrame=$result.lastMeasuredFrame;
    MeasuredFrames=$count; PlayerGuid=$unsignedGuid; PlayerPid=$manifest.playerPid;
    PlayerRespondingNow=if ($player) { $player.Responding } else { $null };
    ReceiverExitCode=$manifest.receiverExitCode;
    ReceiverExitCodeRecorded=($null -ne $manifest.receiverExitCode)
}
