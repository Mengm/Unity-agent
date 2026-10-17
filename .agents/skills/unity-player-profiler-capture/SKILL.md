---
name: unity-player-profiler-capture
description: Capture and save Unity Profiler .data from a running Windows development Player using a separate headless Editor receiver. Use for 包体 Profiler 采集, fixed-frame runtime captures, or before/after capture requests. Validated with Unity 2022.3; Android device capture and analysis of existing data are separate workflows.
---

# Unity Player Profiler Capture

Save native Unity Profiler `.data` from the user's running Windows Player without opening its game project. This skill bundles the receiver and launcher; it does not depend on a past session's research directory.

## Prepare

1. Resolve the intended executable, current PID, current Player log, compatible Editor executable, and scene/camera. For repository work, resolve project configuration using the applicable AGENTS.md. Put captures under its configured external artifact root. For standalone package work, use a user-selected output directory outside the package and skill directories.
2. Use the currently running development Player. Launching/restarting the Player or changing its rendering switches requires authorization already present in the request or session. The capture script starts only its own receiver.
3. Read the latest `[Guid]` from the target's current Player log; use that unsigned value, not `EditorId` or the boot.config GUID. Record the actual executable and log paths rather than assuming Game.exe or T3. The launcher checks the log GUID and process module path, and the receiver accepts only that GUID.
4. Confirm the target workload is ready. If login/scene entry needs the user, arm the receiver and wait for their readiness; capture startup/loading frames only when that is the requested workload.

## Capture

Use absolute paths and a fresh output directory. Resolve `<skill>` to this skill's directory.

```powershell
& '<skill>/scripts/start-profiler-capture.ps1' `
  -EditorPath '<compatible Unity.exe>' `
  -PlayerExecutablePath '<package executable.exe>' `
  -PlayerLogPath '<current Player.log>' `
  -ExpectedGuid <unsigned Guid from current log> `
  -OutputDirectory '<external output root>/<unique run name>' `
  -SceneAndCamera '<scene, camera and steady workload>' `
  -Frames 120 -CaptureNow -Wait
```

Run a waiting command through an asynchronous shell session so commentary remains possible. `-Wait` reports the receiver exit code and performs result verification. To prepare before scene entry, omit `-CaptureNow` and `-Wait`: wait for `capture-result.json` state `armed`, then write `start.signal` into that run's directory once the workload is ready. Monitor the result and receiver PID, then run the verifier when the receiver has exited.

Defaults capture CPU and Rendering, discard 2 initial frames, keep 120 measured frames, and disable Deep Profiling, GPU profiling and memory allocation recording. Preserve Player settings during recording. Additional engine diagnostic switches belong to the caller's workload, not this skill. For performance comparisons, disable custom timing counters and match content, camera, binary/configuration, switches and graphics threading mode.

## Complete

```powershell
& '<skill>/scripts/verify-capture.ps1' -Directory '<run directory>'
```

Successful capture requires `state=complete`, a nonempty `.data` whose SHA256 matches the result, a full requested measured frame window, the expected GUID, and an exited receiver. A timeout, disconnect, unavailable API, ambiguous/missing target or evicted/missing frames is a failed capture; report its error and use a fresh directory after fixing the cause.

`SaveProfile` preserves discarded and in-flight tail frames. Analyze only the inclusive `firstMeasuredFrame..lastMeasuredFrame` recorded in `capture-result.json`, not every saved frame. Acquisition success alone does not prove scene coverage or matched A/B conditions.

Report clickable absolute links to `capture.data`, `capture-result.json` and `provenance.json`, the measured range/count, settings, target PID/GUID and any workload validation gap. The manifest records binary hashes, arguments, boot config, scene/camera and receiver identity. `runtime-verification.json` records the loaded UnityPlayer module path and responsiveness at capture start; its hash is of the backing file, not mapped process memory.

For handshake failures, headless validation, delayed-start monitoring, and API/version details, read [references/receiver.md](references/receiver.md). Use `unity-runtime-profiler` for subsequent marker/thread analysis when available.
