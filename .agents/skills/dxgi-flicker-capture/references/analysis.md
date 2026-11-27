# Analysis and evidence

## Scans

`scan-flicker.py VIDEO --out DIRECTORY` decodes at 640×360, ranks frame differences and three-frame residuals, and writes a five-second overview, metrics.json, top.json and comparison sheets. Its broad ranking also catches motion and app switches.

`scan-distinct-frames.py VIDEO --out DIRECTORY [--end SECONDS]` skips near-identical images (scene luminance MAE below 0.5), then compares neighboring retained frames. ranked.json and sheets retain original decoded indices/times. This helps when one anomalous game image spans multiple capture frames. It does not reconstruct game frame IDs; subtle changes may be skipped.

Both scans use a central scene ROI, so local/HUD/corner anomalies may need separate visual inspection. Thresholds are heuristic, not universal flicker detectors.

## Review

1. Inspect the overview to locate actual gameplay. Alt-tab and menus create large differences.
2. Inspect before/candidate/after and several later frames. For a single-frame pulse, look for discontinuity followed by return or a recovery sequence. HUD stability is useful context.
3. During movement, compare scene motion and occlusion over multiple frames. Persistent local noise, disocclusion and a whole-scene transform are different observations.
4. If reference footage exists, run the same analysis to verify it can detect the intended symptom. Do not transfer a threshold without inspecting imagery.
5. “Not confirmed in this recording” does not imply “no engine defect.” Report material gaps and visible-game coverage.

## Extract

`extract-evidence.py VIDEO --start 30.9 --end 32.0 --slowdown 4 --out DIRECTORY` writes source-resolution PNGs, a labeled contact sheet, a silent CPU-H.264 review clip with slowed source intervals, and source-time metadata. Keep intervals short. Original video/sidecars remain authoritative.

QPC/UTC can align with engine logs approximately; they do not identify a render pass or prove sampler causality. Heap creation messages, tail-slot warnings and actual bad GPU sample results are different evidence.

## Source experience

The original report showed a short 3D-view jump with stable HUD and noisy recovery. Later recordings contained stable footage and movement-related candidates. This motivates visual confirmation and repeated-frame handling; it does not establish the cause of a future symptom.

Scripts originate from the October 2026 DXGI recorder and November 2026 flicker investigation. The skill depends on no old chat artifact directory and contains no videos, desktop screenshots or engine logs.
