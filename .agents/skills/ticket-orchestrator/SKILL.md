---
name: ticket-orchestrator
description: Run dependency-ordered external Markdown tickets serially in one shared workspace, using the current session to coordinate per-ticket sessions or an optional CLI scheduler. Use to execute, resume, retry, inspect, or take over a configured ticket queue.
---

# Ticket Orchestrator

Use the current session as coordinator when the user requests per-ticket sessions, says "以本 session 为调度器", or asks to take over an existing session-driven queue. The coordinator owns queue state and completion gates; each worker session implements and commits exactly one ticket. The deterministic CLI scheduler in `scripts/orchestrator.ts` remains an optional execution mode.

## Choose the driver

- **Session coordinator:** Read [session-coordinator.md](references/session-coordinator.md) and the [tracker protocol](references/tracker-protocol.md). Use the app's thread tools to create, observe, and resume ticket sessions directly. No CLI process or SDK installation is needed.
- **CLI scheduler:** Use the CLI sections below when selected by the user or when continuing an existing CLI queue. For a new queue without a driver preference, prefer session coordination when the user authorized separate ticket chats and the app thread tools are available; otherwise use CLI mode.
- **Existing queue:** Inspect its state before choosing commands. Keep one driver and one state writer. A user-requested takeover preserves completed work, current worker identity, and integration history.

App chat creation requires the user's request for separate ticket sessions; a generic implementation request alone does not authorize creating sidebar chats. Status-only requests perform reads only.

## Invariants

- Keep exactly one Ticket worker active. Start the next Ticket only after the current completion gate passes.
- Persist the worker thread ID as soon as it starts. Resume that thread after interruption; never create a replacement merely because output is delayed.
- Advance one shared integration head. Require each completed Ticket to pass the workspace and commit checks in the tracker protocol.
- Keep the scheduler branch authoritative. If a worker changes branches, accept it only through the scheduler's clean-descendant reconciliation gate.
- Treat acceptance review and validation evidence as part of implementation. Record commands and results, or an explicit reason a validation could not run.
- Preserve honest blockers. Leave unchecked external or runtime acceptance criteria blocked and record the missing prerequisite instead of marking the Ticket complete.

## Preflight

1. Follow [External Project Artifacts](../PROJECT-ARTIFACTS.md), resolve the repository and external `tracker` root, and select the exact `<tracker-root>/<feature>/issues` directory.
2. Read repository instructions plus the external issue-tracker, triage-label, and domain configuration returned by the project config.
3. Inspect the saved driver/version, current worker, branch, integration head, and workspace changes. Report completed tickets and the lowest-numbered runnable frontier before dispatch. Session mode follows its reference from here; CLI mode continues below.

## CLI preflight (optional mode)

Install the pinned dependencies from this skill directory when `node_modules` is absent. After relocating the checkout, regenerate the local pnpm shims with `pnpm --dir <skill-dir> install --frozen-lockfile --force` if they still point to the old location.

   ```text
   pnpm install --dir <skill-dir>
   ```

Run the read-only status command and report the runnable frontier:

   ```text
   pnpm --dir <skill-dir> orchestrate status --repo <repo> --tickets <issues-dir>
   ```

Use `run --dry-run` when the user asks what would execute without starting workers.

Always pass the resolved absolute `--tickets` path. The scheduler rejects missing or repository-contained tracker paths.

## CLI execution

Choose one shared workspace for the whole Feature.

Reuse a directory explicitly supplied by the user without creating a worktree:

```text
pnpm --dir <skill-dir> orchestrate run \
  --repo <repo> \
  --tickets <issues-dir> \
  --work-dir <existing-git-directory>
```

Otherwise create one Feature-level `codex/<feature>` branch and worktree:

```text
pnpm --dir <skill-dir> orchestrate run \
  --repo <repo> \
  --tickets <issues-dir> \
  --base <base-ref>
```

Pass `--worktree-dir` to override the generated Feature worktree path. Pass `--max-tickets 1` for a supervised first run. Pass `--model`, `--reasoning`, or `--timeout-minutes` only when the user or environment requires an override.

The scheduler runs one ready ticket at a time in that shared directory. It assigns each Ticket a separate Codex thread and requires a separate clean commit. It pauses on a blocked worker, failed worker, uncommitted changes, or a worker that creates no commit. Report the ticket, working directory, thread ID, and recorded error when it stops.

Worker execution exceptions are recorded as `interrupted`, distinct from a structured Ticket `failed` result or a completion-gate failure. A clean completed worker branch is fast-forwarded back into the scheduler branch only when its HEAD descends from the Ticket start and the scheduler branch has not moved independently.

## CLI resume and retry

Inspect current state before recovery. Do not start a duplicate worker while the recorded thread may still be running. When the user has resolved the cause of a `failed`, `blocked`, `interrupted`, or abandoned `in-progress` ticket, reset it explicitly:

```text
pnpm --dir <skill-dir> orchestrate retry \
  --repo <repo> \
  --tickets <issues-dir> \
  --ticket <NN>
```

Then invoke `run` again with the same workspace option. The scheduler reuses the shared directory and resumes the recorded Codex thread.

For a timeout interruption, use the larger `--timeout-minutes` value printed by the scheduler on the retrying `run` command. Transport, SDK, or Codex execution-channel exceptions remain `interrupted`; do not describe them as implementation or acceptance failures.

## Handoff

On completion or pause, report:

- completed and remaining ticket IDs;
- runnable frontier;
- integration-head commit, branch, workspace mode, and working directory;
- driver, coordinator/worker thread IDs and model policy when using session mode;
- failure kind (`ticket`, `execution`, or `completion-gate`) and the appropriate recovery action when stopped.

In CLI mode, `--work-dir` creates no additional worktree; automatic mode creates one Feature worktree. Session mode uses the shared project checkout or an explicitly requested shared worktree. Neither mode implies authorization to fetch, merge, rebase, cherry-pick, push, or delete worktrees. After setup, branch reconciliation must pass the tracker protocol's clean-descendant gate. Leave other integration and cleanup to an explicit follow-up request.

Read [references/tracker-protocol.md](references/tracker-protocol.md) when changing the ticket format, lifecycle, state recovery, or branch model.
