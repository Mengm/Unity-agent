# Current session as coordinator

Use this mode for a user-authorized sequence of separate ticket chats, including taking over a previous coordinator. The current session dispatches one worker at a time through app thread tools. It owns scheduler state and verifies results; workers own implementation, validation, and local commits.

## Recover before dispatch

1. Resolve the project and external artifact roots using the shared preflight. Read the feature specification, numbered issues, existing state, and the latest completed ticket's result/handoff.
2. For a takeover, read the named previous chat to recover the user's scope and overrides. Treat generated prompts and summaries as context; verify authorization against actual user messages. Record the previous and new coordinator IDs.
3. Check the recorded worker with `wait_threads` using `timeoutMs: 0`. Inspect prior coordinator activity and any CLI scheduler process. Dispatch only when one coordinator owns the queue and no other ticket worker is active. A heartbeat of the same coordinator must also re-read state before acting.
4. Verify the shared checkout's remote, branch and HEAD against the saved integration head. Preserve unrelated changes and completed evidence. Apply the tracker protocol's workspace baseline rules.
5. Compute the frontier from issue dependencies. Continue an unfinished current ticket before choosing the lowest-numbered ready ticket. A worker's completion claim still needs the completion gate; an issue's status alone does not prove completion.

Use `read_thread` for missing instructions or detailed failure evidence, not routine progress polling. Reuse a recorded worker after interruption; slow output is not evidence that a replacement is needed.

## Shared workspace and model selection

Call `list_projects` and select the project whose directory matches the verified shared checkout. Create each worker with `target.type = project` and `environment.type = local`. This uses the current checkout and branch. Establish the feature's task branch according to project instructions before the first implementation, then continue that branch across tickets. Create a worktree only when the user requests one, and reuse the same feature worktree across all tickets.

When the user requests the same model as the coordinator, resolve the coordinator's actual model and reasoning effort before creating a worker. Prefer available session metadata; if necessary, read only the latest `turn_context` fields from the exact local rollout identified by the coordinator thread ID. Do not infer the model from the application default, an unrelated environment variable, or a model's self-description.

Persist the matching policy and observed model/effort in state. Pass them explicitly as `model` and `thinking` to `create_thread`; omission uses the application's configured default, which may differ. Recheck before subsequent creations if the coordinator settings change. If the model cannot be resolved or is unavailable, report that specific missing setting instead of silently substituting one. Without a user model preference, leave these overrides unset.

For an existing worker, preserve user-adjusted settings. A preference for future sessions does not require interrupting an active worker. On a needed resume, apply the user's current model policy explicitly if a change is required; record the observed settings separately from requested ones.

## State ownership

Session mode uses `orchestrator-state.json` with `version: 3` and `driver: "codex-session"`. The existing CLI uses its own versioned format; inspect `STATE_VERSION` in the script when needed. An unsupported version is a driver mismatch, not a corrupt queue to reset. Session mode reads its state directly and does not invoke CLI `status`, `retry`, or `run` against it.

Persist these fields, preserving any existing evidence and extension fields:

| Scope | Required information |
|---|---|
| Identity | `version`, `driver`, `feature`, `repoRoot`, `ticketsDir`, `projectId`, `coordinatorThreadId`, prior coordinator on takeover |
| Integration | `baseRef`, immutable `baseCommit`, `integrationHead`, `workspaceMode`, `workDirectory`, `branch` |
| Policy | Authorized queue extent/stop point, model policy, any explicitly permitted unrelated workspace baseline, heartbeat ID when used |
| Current run | `currentTicket`; per-ticket `attempts`, `status`, `startCommit`, worker `threadId`/`hostId`, timestamps, requested/observed model settings |
| Recovery and evidence | `waitCursor`, last meaningful progress, `resultFile`, `resultCommit`, validation/handoff paths, `lastError`, `lastFailureKind` |

The coordinator is the only writer of this state. Workers may write their issue's acceptance evidence and result files, but must leave final scheduler advancement to the coordinator. Write state atomically via a sibling temporary file and replacement; immediately before writing, re-read ownership and revision/timestamp, and abort on an unexpected change. Follow the external-artifact Markdown write guard.

When switching from CLI at the user's request, first verify the old scheduler and worker are stopped or that the same worker can be safely adopted. Preserve the old state as a separate external snapshot, recording its path and driver in the new state. Retain ticket IDs, commits, evidence, and any unfinished worker ID. Do not switch drivers merely to evade an execution failure. Reversing to CLI requires an explicit compatible migration, not changing the version number.

## Dispatch one ticket

1. Persist a per-ticket `dispatching` reservation with `startCommit`, attempt number, coordinator and evidence path before calling `create_thread`. This is a session-run state; the issue remains ready until dispatch is confirmed.
2. Build the worker prompt from the current ticket, specification and preceding handoff. Include exact workspace/branch/start commit, acceptance criteria, validation requirements, authorized user overrides, evidence paths and model policy. Specify that the worker completes only this ticket, commits only task files, writes a structured result, and does not dispatch another ticket or overwrite coordinator state.
3. Call `create_thread` once. Save its worker `threadId` and `hostId` immediately, then set the run and issue to `in-progress`. If the tool returns only a pending `clientThreadId`, persist it as pending creation and resolve it through app status/listing before using tools that require a real thread ID. Emit the required created-thread directive in the coordinator response.
4. If creation has an uncertain outcome, inspect recent chats and saved IDs to recover the original worker. Keep the reservation unresolved while identity is uncertain; never retry creation blindly.
5. Observe with `wait_threads`. Store the returned cursor and use it as `afterCursor` on the next check. Prefer a compact immediate snapshot on a scheduled wakeup and bounded waits during an active coordinator turn.

Worker result files should contain ticket ID, `completed`/`blocked`/`failed`, summary, start/result commit, validation commands/results, acceptance mapping, known failures/limits, and blocker if any. Evidence belongs below the resolved external handoff/tracker root. A final chat message may point to that result, but does not replace the gate.

## Complete or recover

On worker completion, inspect the result and every acceptance criterion, then apply the shared completion gate. Check that the reported result commit equals the actual checkout HEAD and descends from `startCommit`; examine the task diff and residual workspace changes. Preserve historical test failures and explicit user waivers with their actual scope. A not-run reason alone does not waive mandatory validation.

After the gate passes, atomically record the completed run and advance `integrationHead`, then reconcile the issue status. If interrupted between these writes, repair the issue from the verified commit/result; do not reimplement the completed ticket. Recompute dependencies and dispatch the next ticket only within the user's authorized queue extent. A worker prompt saying "stop after this ticket" limits that worker, not an independently authorized whole-queue coordinator.

If the worker is active, keep waiting without sending duplicate continuation messages. If interrupted, preserve its files and commits, record `lastFailureKind: execution`, and resume the same chat once the cause is resolved and user authorization covers continuation. Use `send_message_to_thread` only under that authorization. Confirmed transient recovery may be retried; a repeated unchanged failure requires a concrete new recovery action or a paused queue, not an endless resume loop.

For a session retry, persist the recovery reason and increment the attempt count before resuming; preserve the original `startCommit` and worker ID. Reconcile run/issue status to `in-progress` after dispatch. If a completed result already exists, run the gate first instead of sending another implementation request.

Structured implementation/acceptance blockers use `ticket`; invalid completion evidence, unrelated edits or no descendant commit use `completion-gate`. Keep later tickets undispatched until the current ticket is resolved. Surface missing authority or product decisions with the specific missing input; retain honest blockers rather than checking off unmet criteria.

## Optional heartbeat continuation

When the user requests ongoing monitoring, check-back or continued background scheduling, use the app's `automation_update` heartbeat attached to the coordinator chat. Inspect existing automation files first and update a matching heartbeat instead of duplicating it. Preserve unrelated fields and notification settings through the tool; do not hand-edit automation configuration.

The saved prompt should name the external state path, coordinator identity, authorized queue extent, single-worker rule, completion gate and model policy. It must recover the current worker from state, rather than treating a historical worker ID as permanent. Each wakeup reads fresh state and takes at most the next valid scheduling action. Stay quiet when nothing meaningful changes; report completion, dispatch, failure or required user action.

Persist the heartbeat ID in scheduler state. On coordinator takeover, retarget an existing heartbeat only when the user's takeover authorization covers it; ensure the old coordinator cannot keep dispatching. Stop the heartbeat when the authorized queue finishes, the user stops it, or a genuine blocker leaves no autonomous action. A failed heartbeat setup does not stop an already active worker; report that future automatic scheduling is unconfirmed and leave an exact recovery point.

Before ending a coordinator turn with unfinished work, identify the active worker and whether a heartbeat was actually saved. Never imply that an ended turn will continue monitoring without a confirmed continuation mechanism.
