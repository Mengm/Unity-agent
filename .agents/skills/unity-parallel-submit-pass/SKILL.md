---
name: unity-parallel-submit-pass
description: 检查 Unity 渲染管线 C# Pass 的并行提交资格和阻塞点。Scan Unity render-pipeline C# Passes for operations that prevent parallel submit, especially CommandBuffer.SetBufferData, and refactor safe candidates across Passes while preserving GPU order and buffer lifetimes. Use Profiler captures when available to prioritize and verify changes.
---

# Unity Parallel Submit Pass

Use this workflow to **inspect and improve pipeline C# code** so eligible Passes can submit in parallel. For inspection alone, report candidates without editing. Change only the requested Passes when implementation is authorized. A source scan identifies candidates; it does not by itself prove that a Pass currently runs on the render thread or will move to a job.

## 1. Scan the pipeline source

Locate the repository that owns the render pipeline; do not assume the current working directory is that repository. Follow its project instructions. Search the requested Passes and their active helper/callback paths for `CommandBuffer.SetBufferData`, `SetComputeBufferData`, readbacks, and other operations excluded by the current engine's parallel-submit eligibility check. Inspect conditional branches and call sites so inactive debug code is recorded separately. Include calls crossing package boundaries, such as GPU-driven culling invoked by a shadow Pass.

For each active site, trace `Pass Execute → helper/callback → buffer write → GPU reader`. Record the buffer's allocation point, reuse scope, number of writes per Pass, and whether its value depends on preceding GPU work. Produce a candidate inventory covering every Pass in the requested scope, including sites that must stay command ordered.

## 2. Choose the change from data dependencies

| Existing operation | Safe direction to investigate |
| --- | --- |
| CPU data written once before its first GPU consumer | Direct `GraphicsBuffer.SetData` or `ComputeBuffer.SetData`, after allocation and before recording/dispatching the consumer. |
| GPU-visible clear or reset that must occur between dispatches | Record a bounded GPU clear kernel or equivalent GPU command at the same point in the command stream. |
| Several CPU uploads to one buffer for successive dispatches | Upload immutable packed data once and pass per-dispatch offsets, record per-dispatch shader parameters, or use separate buffer versions. |
| Buffer reused by phases, cameras, batches, or frames while earlier GPU work may still read it | Allocate separate live versions or establish synchronization; prove the previous consumer has finished before overwriting. |

For RDG transient resources, inspect resource creation timing: if allocation happens immediately before `Execute`, upload there, not in `Setup` or `PreExecute`. Check buffer capacity, element stride, zero-element cases, shader indices, and indirect-argument layout. Keep C# bindings and HLSL declarations in sync. `SetData` is not a drop-in replacement when the old command's position supplied GPU ordering. Leave a site unchanged when its ordering or lifetime cannot be preserved safely, and explain the reason.

## 3. Modify one dependency chain at a time

Implement the safe candidates across the requested Passes, including any active helper/callback that still records the same blocking operation. After each Pass, check that earlier GPU readers retain their data and later dispatches see the intended version. Search that complete active path again before marking it addressed. Keep scope on pipeline C# and the shader or helper edits needed by those changes; engine changes require a separate user request.

## 4. Verify and report

Inspect the diff, run permitted C# syntax or managed checks, validate changed compute-kernel declarations and shader bindings, and rescan the active paths. Respect the user's limits on compiling or launching. If a matching Unity Profiler `.data` capture and runnable build are available, use them to prioritize Passes and compare thread placement after the edit; record the exact binary, content, switches, graphics threading mode, and frame window. A small child job does not prove the enclosing Pass moved. Use render output inspection or a GPU capture to check visual correctness when runtime testing is permitted.

Report `Pass | candidate operation | change or reason retained | static verification | runtime observation`. Separate measured results from predicted improvements. If asked about command-line or `boot.config` switches, trace parsing and later `Graphics.SetParallelSubmitPass(...)` overrides as a related diagnostic; this is not a prerequisite for source-only optimization.
