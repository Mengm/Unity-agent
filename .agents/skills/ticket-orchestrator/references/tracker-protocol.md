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

Write state atomically. Persist a new thread ID immediately after CLI `thread.started` or app `create_thread` returns it, before waiting for the turn to complete. The active driver is the sole state writer. Session driver/version and takeover details are defined in [session-coordinator.md](session-coordinator.md); do not pass session state to the CLI.

## Shared workspace

Use one working directory for the entire Feature:

- CLI `--work-dir`: adopt the specified clean Git working-tree root and its current branch. Create no worktree and perform no checkout.
- CLI automatic mode: create or recover one Feature-level worktree on `codex/<feature>`, based on `--base`.
- Session mode: use the selected project's shared checkout; see [session-coordinator.md](session-coordinator.md) for setup and explicit worktree requests.

Run every Ticket in that directory. Give each Ticket a separate Codex thread and require one or more commits that advance the integration head:

```text
base commit
  └─ ticket 01 commit
       └─ ticket 02 commit
            └─ ... integration head on one branch
```

For a new Ticket, require the directory to be clean and at the recorded integration head. For a retry, preserve partial edits and commits so the recorded thread can continue.

Session mode may preserve an unrelated dirty baseline only when the user has authorized it. Record exact paths and their original status/content identity before dispatch, then verify they remain unchanged and outside each ticket commit. A broad directory exclusion is not proof that its contents stayed unchanged. New residue or changes to baseline files fail the completion gate. Existing legacy baselines should be inspected and made precise before the next dispatch. The CLI still requires a clean workspace; this session-mode exception does not change its implementation.

If an interrupted worker is on another branch whose HEAD still descends from its recorded start commit, resume that same thread in place. Do not reconcile the branch until the worker returns a valid completed result and the working directory is clean.

## Completion gate

Accept a worker's `completed` result only when:

- the structured worker result is valid;
- the worker reviewed every acceptance criterion and reported validation commands/results or an explicit not-run reason;
- the shared working directory has no tracked or untracked changes beyond an unchanged, explicitly authorized session-mode baseline; and
- `HEAD` differs from and descends from the ticket's start commit.

When a completed worker changed branches, fast-forward the configured scheduler branch to the worker HEAD and switch back only when the scheduler branch is still at the Ticket start (or already at the worker HEAD). Refuse reconciliation if the scheduler branch moved independently.

Keep tracker/state/evidence outside the repository according to the external artifact policy. A repository-contained tracker is a preflight failure, not a cleanliness exclusion.

Otherwise mark the ticket failed and pause the queue.

## Safety boundary

The scheduler may create state files, update ticket statuses, create one Feature branch/worktree in automatic mode, and perform the guarded clean-descendant reconciliation described above. With `--work-dir`, treat the user's explicit directory choice as authorization for workers to commit there. Leave network access disabled by default and do not fetch, merge, rebase, cherry-pick, push, delete worktrees, or perform any other branch switch/reset.
