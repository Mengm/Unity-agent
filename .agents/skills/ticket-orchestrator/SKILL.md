---
name: ticket-orchestrator
description: Run dependency-ordered Matt-style external Markdown tickets as a recoverable, strictly serial Codex workflow in one shared working directory. Use when a configured project has numbered ticket files below its external tracker root and the user asks to execute, resume, retry, or inspect the queue.
---

# Ticket Orchestrator

Run the deterministic scheduler in `scripts/orchestrator.ts`. Let the script own queue state, shared-workspace selection, Codex thread recovery, and ticket status transitions; let each Codex worker own one ticket implementation and commit.

## Invariants

- Keep exactly one Ticket worker active. Start the next Ticket only after the current completion gate passes.
- Persist the worker thread ID as soon as it starts. Resume that thread after interruption; never create a replacement merely because output is delayed.
- Advance one shared integration head. Require each completed Ticket to leave a clean working directory and at least one new commit.
- Keep the scheduler branch authoritative. If a worker changes branches, accept it only through the scheduler's clean-descendant reconciliation gate.
- Treat acceptance review and validation evidence as part of implementation. Record commands and results, or an explicit reason a validation could not run.
- Preserve honest blockers. Leave unchecked external or runtime acceptance criteria blocked and record the missing prerequisite instead of marking the Ticket complete.

## Preflight

1. Follow [External Project Artifacts](../PROJECT-ARTIFACTS.md), resolve the repository and external `tracker` root, and select the exact `<tracker-root>/<feature>/issues` directory.
2. Read repository instructions plus the external issue-tracker, triage-label, and domain configuration returned by the project config.
3. Install the pinned dependencies from this skill directory when `node_modules` is absent:

   ```text
   pnpm install --dir <skill-dir>
   ```

4. Run the read-only status command and report the runnable frontier:

   ```text
   pnpm --dir <skill-dir> orchestrate status --repo <repo> --tickets <issues-dir>
   ```

Use `run --dry-run` when the user asks what would execute without starting workers.

Always pass the resolved absolute `--tickets` path. The scheduler rejects missing or repository-contained tracker paths.

## Execute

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

## Resume and retry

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
- failure kind (`ticket`, `execution`, or `completion-gate`) and recovery command when stopped.

The scheduler creates no additional worktree when `--work-dir` is supplied. In automatic mode it creates one Feature worktree, not one per Ticket. It does not fetch, merge, rebase, cherry-pick, push, or delete worktrees. Its only branch mutation after setup is the guarded clean-descendant reconciliation back to the configured scheduler branch. Leave other integration and cleanup to an explicit follow-up request.

Read [references/tracker-protocol.md](references/tracker-protocol.md) when changing the ticket format, lifecycle, state recovery, or branch model.
