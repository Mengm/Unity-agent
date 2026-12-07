---
name: dxgi-flicker-capture
description: Record Windows game flicker using DXGI Desktop Duplication, preserve QPC and source timestamps, and inspect frame sequences. Use for DXGI 录屏, recording game.exe for 60 seconds, continuous recording until told to stop, or checking captured videos for flicker. Does not replace RenderDoc captures or establish a rendering root cause by itself.
---

# DXGI flicker capture

Use the bundled scripts instead of looking in old chat artifact directories. They use PyAV/FFmpeg `ddagrab` and NVIDIA NVENC. This records a display, not a specific window or GPU commands.

## Prepare

- Resolve the interpreter instead of assuming one. `scripts/resolve-python.ps1` prints the first Python that imports `av`, `numpy` and `PIL`, searching `-Python`, `$env:DXGI_CAPTURE_PYTHON`, the skill's private venv, `VIRTUAL_ENV`/`CONDA_PREFIX`, `PATH`, the `py` launcher and standard install roots. `-Bootstrap` creates and fills a private venv under `%LOCALAPPDATA%` when no candidate qualifies.
- Run `scripts/check-environment.py` with that interpreter. It checks imports and FFmpeg capabilities without recording. See [environment and formats](references/environment-and-formats.md).
- Choose a fresh output directory outside source repositories and the skill folder. Check free disk space for extended recording.
- Inspect the first saved JPEG to confirm the intended game and monitor. Desktop capture includes apps covering the game. Use available computer-use tooling if foregrounding is needed and authorized. When the user controls the game, do not inject input or change settings.
- Record game PID, graphics API, AA/upscaler and relevant switches when known.

## Recording

Set `$SkillDir` to the directory of the loaded `SKILL.md`. Use the fallback search only if its location is unavailable.

```powershell
$skill = @(
    if ($SkillDir) { $SkillDir }
    (Join-Path $env:USERPROFILE '.agents\skills\dxgi-flicker-capture'),
    (Join-Path $PWD '.agents\skills\dxgi-flicker-capture'),
    (Join-Path $env:USERPROFILE '.codex\skills\dxgi-flicker-capture'),
    (Join-Path $PWD '.codex\skills\dxgi-flicker-capture')
) | Where-Object { Test-Path -LiteralPath (Join-Path $_ 'scripts/resolve-python.ps1') } | Select-Object -First 1
if (-not $skill) { throw 'Set SkillDir to the directory of the loaded SKILL.md' }

$py = & "$skill\scripts\resolve-python.ps1"   # add -Bootstrap on a machine without PyAV
& $py "$skill\scripts\check-environment.py"

# One 60-second recording:
$out = Join-Path $HOME 'dxgi-captures\run01\scene.mp4'
& $py "$skill\scripts\record-dxgi-qpc.py" --seconds 60 --output $out

# Continuous recording, until the user says stop (-Python is optional; resolved when omitted):
$live = Join-Path $HOME 'dxgi-captures\live01'
& "$skill\scripts\capture.ps1" -Action Start -OutDir $live
& "$skill\scripts\capture.ps1" -Action Status -OutDir $live
# Run Stop only when requested or the agreed recording condition has been met:
& "$skill\scripts\capture.ps1" -Action Stop -OutDir $live
```

- Continuous mode saves 60-second segments using one open DXGI input. The hidden background process survives the initiating shell. `-Seconds 60` limits total duration; omit it for user-controlled stopping. `-OutputIndex` selects a display (default 0). `-Python` overrides the resolved interpreter.
- Verify the heartbeat and increasing frame count. On a new setup, verify the first segment closes and the next starts. Do not claim recording succeeded merely because a process was launched.
- Do not stop continuous recording because a heuristic flags a candidate. Do not insert long analysis gaps between segments. Analyze completed segments if requested and practical, or defer heavy analysis until stopped.
- For “record until captured,” review candidates before declaring success. If reproduction is absent, report it and request missing reproduction conditions while preserving the requested recording mode.
- On “stop,” request graceful finalization immediately, then inspect status, errors, last-segment completion and process exit. Do not normally kill the recorder: unfinished MP4s can be lost. If graceful stopping times out, diagnose and report that state rather than claiming success.
- In a final reply about ongoing capture, state that it is still running and give the output path. Do not promise monitoring or notifications unless a monitoring mechanism is active.

## Analysis

Read [analysis and evidence](references/analysis.md) for interpretation and extraction.

```powershell
$video = Join-Path $live 'segment-00001.mp4'
& $py "$skill\scripts\scan-flicker.py" $video --out (Join-Path $live 'analysis-00001')
& $py "$skill\scripts\scan-distinct-frames.py" $video --out (Join-Path $live 'distinct-00001')
& $py "$skill\scripts\extract-evidence.py" $video --start 30.9 --end 32.0 --slowdown 4 --out (Join-Path $live 'event-31s')
```

Inspect candidate images and adjacent full-resolution frames. Separate confirmed flicker from camera movement, occlusion, desktop transitions, noisy temporal reconstruction and uncertain candidates. Report source file/time, capture limitations and evidence links. Video alone does not prove a sampler defect or cross-pass CommandBuffer state loss.
