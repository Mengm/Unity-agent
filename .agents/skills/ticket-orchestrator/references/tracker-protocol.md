# Tracker and scheduler protocol

## Ticket input

Read one file per ticket from the configured external `<tracker-root>/<feature>/issues/`:

```markdown
# 01 — Ticket title

**What to build:** End-to-end behavior.

**Blocked by:** None — can start immediately

**Status:** ready-for-agent

- [ ] Acceptance criterion
```

Derive the ticket ID from the `NN-*.md` filename. Parse numeric IDs from `Blocked by`; treat a line containing `None` as no blockers.

## Status lifecycle

```text
ready-for-agent → in-progress → completed
                          ↘ blocked
                          ↘ failed
                          ↘ interrupted

blocked/failed/interrupted/in-progress → retry → ready-for-agent
```

Treat `completed`, `resolved`, `done`, and `closed` as blocker-satisfying input statuses. Write `completed` for successful runs. Use `blocked` when implementation or validation cannot honestly satisfy the acceptance contract. Use `failed` for a structured Ticket failure or completion-gate violation. Use `interrupted` when the worker execution channel ends before a structured result, including timeout, SDK, transport, MCP, or Codex process failures.

## Frontier

A ticket is runnable when:

1. its status is `ready-for-agent`; and
2. every ID in `Blocked by` has a blocker-satisfying status.

Choose the lowest numeric runnable ticket. Execute only one worker at a time.

Start no later Ticket until the current Ticket passes the completion gate. Delayed output is not evidence that a worker disappeared: reuse the persisted thread ID for recovery instead of starting a duplicate.

## Persistent state

Store `orchestrator-state.json` beside the `issues` directory. Persist:

- repository, tracker, feature, base ref, workspace mode, working directory, and branch identity;
- immutable base commit and current integration head;
- attempts, thread ID, start commit, result commit, last error, and failure kind per ticket.

Write state atomically. Persist a new thread ID immediately after `thread.started`, before waiting for the turn to complete.

## Shared workspace

Use one working directory for the entire Feature:

- `--work-dir`: adopt the specified clean Git working-tree root and its current branch. Create no worktree and perform no checkout.
- automatic mode: create or recover one Feature-level worktree on `codex/<feature>`, based on `--base`.

Run every Ticket in that directory. Give each Ticket a separate Codex thread and require one or more commits that advance the integration head:

```text
base commit
  └─ ticket 01 commit
       └─ ticket 02 commit
            └─ ... integration head on one branch
```

For a new Ticket, require the directory to be clean and at the recorded integration head. For a retry, preserve partial edits and commits so the recorded thread can continue.

If an interrupted worker is on another branch whose HEAD still descends from its recorded start commit, resume that same thread in place. Do not reconcile the branch until the worker returns a valid completed result and the working directory is clean.

## Completion gate

Accept a worker's `completed` result only when:

- the structured worker result is valid;
- the worker reviewed every acceptance criterion and reported validation commands/results or an explicit not-run reason;
- the shared working directory has no tracked or untracked changes; and
- `HEAD` differs from and descends from the ticket's start commit.

When a completed worker changed branches, fast-forward the configured scheduler branch to the worker HEAD and switch back only when the scheduler branch is still at the Ticket start (or already at the worker HEAD). Refuse reconciliation if the scheduler branch moved independently.

When the tracker is inside the selected working directory, ignore its scheduler-owned untracked files for cleanliness but reject any worker commit that includes them.

Otherwise mark the ticket failed and pause the queue.

## Safety boundary

The scheduler may create state files, update ticket statuses, create one Feature branch/worktree in automatic mode, and perform the guarded clean-descendant reconciliation described above. With `--work-dir`, treat the user's explicit directory choice as authorization for workers to commit there. Leave network access disabled by default and do not fetch, merge, rebase, cherry-pick, push, delete worktrees, or perform any other branch switch/reset.
