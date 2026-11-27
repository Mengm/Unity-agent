# Environment and output formats

Validated environment: Windows, Python 3.13, PyAV 19.0.1, NumPy 2.5.4, Pillow 12.3.0, NVIDIA RTX 4080 SUPER. These are observed working versions, not required pins. Interpreters differ per machine, so `scripts/resolve-python.ps1` selects one that imports `av`, `numpy` and `Pillow` instead of assuming a fixed path; `-Bootstrap` builds a private venv under `%LOCALAPPDATA%\dxgi-flicker-capture` when no installed interpreter qualifies.

The checker verifies imports and registration of `lavfi`, `ddagrab` and `h264_nvenc` without opening the desktop. Registration does not prove active-desktop or GPU-driver availability. Confirm those with an authorized real capture. Installing ffmpeg.exe does not change PyAV's bundled FFmpeg. Installing `av numpy Pillow` may not provide ddagrab on every platform/build; report missing capabilities instead of silently replacing the working environment.

Default pipeline: `ddagrab=output_idx=0:framerate=120:draw_mouse=0:dup_frames=0,hwdownload,format=bgra`. NVENC uses preset p1, tune ull, no B frames, constant QP 18 and YUV420P. Analysis and extraction do not require NVIDIA hardware.

120 Hz is the requested polling rate, not evidence of 120 game frames per second. Disabling FFmpeg-generated duplicates does not eliminate repeated game images from desktop updates. Capture stalls, scheduling and encoding can leave gaps; check metadata rather than assuming complete coverage.

## Files

Single capture: `scene.mp4`, `scene.first.jpg`, `scene.meta.json`, `scene.frames.jsonl`; create `scene.stop` to stop early.

Continuous: numbered `segment-00001.mp4` files and sidecars, `status.json`, `record.log`, `error.log`, and wrapper-owned `capture-instance.json`. Create `STOP` in this run directory to stop. Use a fresh directory; recordings are never automatically deleted.

- MP4 PTS preserves source timing; segment times restart at zero.
- JSONL: decoded index `i`, acquisition `utc_ns`, `qpc`, absolute source `source_us`, segment `relative_s`; continuous also has `global_i`. These are capture timestamps, not Unity frame IDs.
- Metadata: QPC frequency/anchor, first-frame wall time, actual duration, frame count, gap statistics. Continuous adds `previous_segment_gap_ms` and `complete`.
- Status: state, PID, current segment, counts, heartbeat and stop path. Compare heartbeat, file growth and process identity. A stale file is not proof of a running process.
- MP4 is finalized when a segment closes. Analyze completed segments, not the actively written file.

The wrapper never activates the game, changes settings, uploads media or stops based on a candidate score. It waits up to 30 seconds for graceful stop; a blocked desktop acquisition can delay observing the stop marker. Investigate a timeout before forceful intervention.

`--synthetic` on the Python recorders is an explicit offline validation mode: generated test pattern + CPU libx264, no screen capture. It is not a production DXGI verification.
