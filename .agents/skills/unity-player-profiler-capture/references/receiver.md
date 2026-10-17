# Receiver details and troubleshooting

## Compatibility and evidence

The receiver was originally used on the local Unity 2022.3.67 engine with a Windows development IL2CPP T3 package. Successful captures on 2026-10-13 and 2026-10-14 used an independent headless Editor, exact Player.log GUID, 120 measured frames, CPU + Rendering, and `ProfilerDriver.SaveProfile`. The reusable skill carries the receiver source and an empty-dependencies project template; it requires no files from those historical runs.

Use a compatible Unity 2022.3 Editor. The launcher accepts any Windows standalone package executable, with optional GameAssembly.dll provenance for IL2CPP. The binary/hash provenance describes actual files at capture start. Other Unity versions need API validation and an actual connection check before claiming compatibility. Android/iOS discovery and device forwarding are outside this launcher.

Skill packaging validation on 2026-10-14 compiled this bundled receiver with the local 2022.3.67f1 Editor and passed its API-only check (exit 0). The result verifier accepted three existing complete captures, including a GUID exceeding signed int range, and rejected corrupted hashes, wrong target identity, wrong frame count, partial results and failed receiver exit codes. No new live Player capture was performed during packaging. These checks validate compilation/artifact handling; fresh use still requires a successful target connection and workload check.

To validate compilation and required APIs without connecting to any Player, copy `assets/receiver-project` into an external validation directory and run:

```powershell
& '<Unity.exe>' -batchmode -nographics -noUpm `
  -projectPath '<validation project>' `
  -executeMethod CapturePlayerProfile.Validate -logFile '<validation.log>'
```

Wait for exit 0 and `PLAYER_CAPTURE_VALIDATION_OK`. This check does not prove remote connectivity or workload validity. Editor compilation/initialization failure details are in its log.

## Connection and signals

`ProfilerDriver.GetAvailableProfilers` discovers candidates. `connectedProfiler` selects the target; `enabled=true/false` sends capture control to that target. `SaveProfile` produces processed Unity `.data` directly. The receiver exits itself after saving and leaves the Player running.

The localhost discovery predicate also admitted LAN Players in the original environment; the exact unsigned GUID from the current local Player log is the identity check. Expected GUID is converted to signed int inside the Unity API and remains unsigned in provenance. The optional `-Target` adds a connection identifier/project-name filter, but never replaces the GUID.

For delayed start, watch `capture-result.json` until `armed`, then write `start.signal` only after the user's chosen workload is ready. Read these small result files with brief retries if a poll overlaps a write. The states are `discovering`, `armed`, `recording`, `draining`, `complete` or `failed`. Handshake may be in progress while the result still says `discovering`.

Default bounds are discovery 120 seconds, handshake 30 seconds, armed wait 1800 seconds, recording 120 seconds, and draining 15 seconds. After stopping, the receiver waits at least 2 seconds and until arrivals settle for 0.5 seconds, validates every measured frame, saves, hashes, and exits. Retry failures with a fresh output directory.

For a delayed run without launcher `-Wait`, the verifier checks saved artifacts and receiver absence; an OS exit code is not recorded. Report this distinction if relevant. Use `-Wait` via an asynchronous shell session when capturing a ready scene to retain the actual receiver exit code. Neither verifier nor launcher kills processes. A still-running receiver's PID and owned project path are in provenance; stop only that owned receiver if the capture must be cancelled.

## Known capture traps

- Use `-noUpm` for the minimal dependency-free receiver: UPM initialization failed in the original headless environment.
- This remote workflow does not need Player startup `-profiler-log-file` or `-profiler-capture-frame-count`. An existing startup frame limit may disable later remote recording; diagnose it before proposing an authorized restart.
- CPU alone omits some Rendering-category native submission markers. Enable both CPU and Rendering, as the receiver does by default.
- Saved history includes discarded initial frames and buffered tail frames. The result's measured inclusive bounds determine the intended interval.
- `state=complete` proves capture acquisition, not the intended gameplay, graphics threading mode, or matching camera. Confirm marker/workload coverage before a performance claim.
- A missing Player GUID, unavailable API, compile error, disconnect, history eviction, invalid measured frame or unsettled stream is a failure. Preserve the result/log and state the concrete cause.

## Source checkpoints

When using an engine checkout, the relevant APIs are in `Modules/ProfilerEditor/Public/ProfilerAPI.bindings.cs` (`enabled`, `connectedProfiler`, `GetAvailableProfilers`, `GetRawFrameDataView`, `SaveProfile` and internal history/local-host methods). Remote enable control is implemented in `Modules/ProfilerEditor/Public/EditorProfilerConnection.cpp`. Inspect these locally when diagnosing version differences; bundled receiver validation is a quick API compatibility check.
