#!/usr/bin/env node

import { spawn } from "node:child_process";
import { promises as fs } from "node:fs";
import path from "node:path";
import process from "node:process";
import { pathToFileURL } from "node:url";

import {
  Codex,
  type ModelReasoningEffort,
  type Thread,
  type ThreadEvent,
} from "@openai/codex-sdk";

const COMPLETE_STATUSES = new Set(["completed", "resolved", "done", "closed"]);
const RUNNABLE_STATUS = "ready-for-agent";
const STATE_VERSION = 2;

type Command = "status" | "run" | "retry";
type TicketStatus =
  | "ready-for-agent"
  | "in-progress"
  | "completed"
  | "interrupted"
  | "blocked"
  | "failed"
  | string;

type WorkspaceMode = "existing-directory" | "feature-worktree";

type Ticket = {
  id: string;
  title: string;
  slug: string;
  filePath: string;
  body: string;
  blockers: string[];
  status: TicketStatus;
};

type TicketRun = {
  attempts: number;
  startCommit: string;
  threadId?: string;
  headCommit?: string;
  lastError?: string;
  lastFailureKind?: "ticket" | "execution" | "completion-gate";
  updatedAt: string;
};

type OrchestratorState = {
  version: number;
  feature: string;
  repoRoot: string;
  ticketsDir: string;
  baseRef: string;
  baseCommit: string;
  integrationHead: string;
  workspaceMode: WorkspaceMode;
  workDirectory: string;
  branch: string;
  currentTicket?: string;
  runs: Record<string, TicketRun>;
  updatedAt: string;
};

type WorkerOutcome = {
  status: "completed" | "blocked" | "failed";
  summary: string;
  tests: string[];
  blocker?: string;
};

type WorkerExceptionClassification = {
  status: "interrupted";
  failureKind: "execution";
  message: string;
};

class WorkerTimeoutError extends Error {}

type Options = {
  command: Command;
  repoRoot: string;
  ticketsDir: string;
  statePath: string;
  workspaceMode: WorkspaceMode;
  workDirectory: string;
  feature: string;
  baseRef: string;
  model?: string;
  reasoning?: ModelReasoningEffort;
  timeoutMinutes: number;
  maxTickets: number;
  dryRun: boolean;
  retryTicket?: string;
};

const workerOutputSchema = {
  type: "object",
  properties: {
    status: { type: "string", enum: ["completed", "blocked", "failed"] },
    summary: { type: "string" },
    tests: { type: "array", items: { type: "string" } },
    blocker: { type: ["string", "null"] },
  },
  required: ["status", "summary", "tests", "blocker"],
  additionalProperties: false,
};

async function main(): Promise<void> {
  const options = await parseOptions(process.argv.slice(2));
  const tickets = await loadTickets(options.ticketsDir);

  if (options.command === "status") {
    const state = await readState(options.statePath);
    printStatus(tickets, state);
    return;
  }

  if (options.command === "retry") {
    await retryTicket(options, tickets);
    return;
  }

  await runTickets(options, tickets);
}

async function parseOptions(args: string[]): Promise<Options> {
  const command = (args[0] ?? "status") as Command;
  if (!new Set<Command>(["status", "run", "retry"]).has(command)) {
    usage(`Unknown command: ${command}`);
  }

  const flags = parseFlags(args.slice(1));
  const repoRoot = await resolveRepoRoot(flags.get("repo") ?? process.cwd());
  const requestedTicketsDir = flags.get("tickets");
  if (!requestedTicketsDir) {
    usage("--tickets is required; resolve it from the project's external tracker configuration");
  }
  const ticketsDir = path.resolve(repoRoot, requestedTicketsDir);
  assertOutsideRepo(repoRoot, ticketsDir, "Tickets directory");
  const feature = flags.get("feature") ?? path.basename(path.dirname(ticketsDir));
  const statePath = path.resolve(
    repoRoot,
    flags.get("state") ?? path.join(path.dirname(ticketsDir), "orchestrator-state.json"),
  );
  assertOutsideRepo(repoRoot, statePath, "Scheduler state");
  const requestedWorkDir = flags.get("work-dir");
  const requestedWorktreeDir = flags.get("worktree-dir") ?? flags.get("worktree-root");
  if (requestedWorkDir && requestedWorktreeDir) {
    usage("Choose --work-dir or --worktree-dir, not both");
  }
  if (requestedWorkDir && flags.has("base")) {
    usage("--base applies only when the scheduler creates a feature worktree");
  }
  const workspaceMode: WorkspaceMode = requestedWorkDir
    ? "existing-directory"
    : "feature-worktree";
  const workDirectory = requestedWorkDir
    ? path.resolve(repoRoot, requestedWorkDir)
    : path.resolve(
        requestedWorktreeDir ??
          path.join(path.dirname(repoRoot), `${path.basename(repoRoot)}-ticket-worktrees`, feature),
      );
  if (workspaceMode === "feature-worktree") assertOutsideRepo(repoRoot, workDirectory);

  const reasoning = flags.get("reasoning") as ModelReasoningEffort | undefined;
  if (
    reasoning &&
    !new Set(["minimal", "low", "medium", "high", "xhigh"]).has(reasoning)
  ) {
    usage(`Invalid --reasoning value: ${reasoning}`);
  }

  return {
    command,
    repoRoot,
    ticketsDir,
    statePath,
    workspaceMode,
    workDirectory,
    feature: slugify(feature),
    baseRef: workspaceMode === "existing-directory" ? "HEAD" : (flags.get("base") ?? "mainline"),
    model: flags.get("model"),
    reasoning,
    timeoutMinutes: parsePositiveNumber(flags.get("timeout-minutes") ?? "120"),
    maxTickets: parsePositiveInteger(flags.get("max-tickets") ?? "2147483647"),
    dryRun: flags.has("dry-run"),
    retryTicket: flags.get("ticket"),
  };
}

function parseFlags(args: string[]): Map<string, string> {
  const result = new Map<string, string>();
  for (let index = 0; index < args.length; index += 1) {
    const token = args[index];
    if (!token.startsWith("--")) usage(`Unexpected argument: ${token}`);
    const key = token.slice(2);
    if (key === "dry-run") {
      result.set(key, "true");
      continue;
    }
    const value = args[index + 1];
    if (!value || value.startsWith("--")) usage(`Missing value for --${key}`);
    result.set(key, value);
    index += 1;
  }
  return result;
}

function usage(error?: string): never {
  if (error) console.error(`Error: ${error}\n`);
  console.error(`Usage:
  orchestrator.ts status [options]
  orchestrator.ts run [options] [--dry-run]
  orchestrator.ts retry --ticket <NN> [options]

Options:
  --repo <path>            Git repository (default: cwd)
  --tickets <path>         External Matt issues directory (required)
  --base <ref>             Base for an auto-created worktree (default: mainline)
  --work-dir <path>        Reuse this existing Git working directory
  --worktree-dir <path>    Auto-created feature worktree path outside the repository
  --state <path>           State JSON path
  --feature <slug>         Branch namespace
  --model <model>          Codex model override
  --reasoning <level>      minimal|low|medium|high|xhigh
  --timeout-minutes <n>    Abort one worker after n minutes (default: 120)
  --max-tickets <n>        Stop after n completed tickets
  --dry-run                Print the runnable frontier without mutation
`);
  process.exit(2);
}

async function resolveRepoRoot(candidate: string): Promise<string> {
  const resolved = path.resolve(candidate);
  const result = await git(resolved, ["rev-parse", "--show-toplevel"]);
  return path.resolve(result.stdout.trim());
}

export async function loadTickets(ticketsDir: string): Promise<Ticket[]> {
  const entries = await fs.readdir(ticketsDir, { withFileTypes: true });
  const tickets: Ticket[] = [];
  for (const entry of entries) {
    const match = /^(\d+)-(.+)\.md$/i.exec(entry.name);
    if (!entry.isFile() || !match) continue;
    const filePath = path.join(ticketsDir, entry.name);
    const body = await fs.readFile(filePath, "utf8");
    const heading = /^#\s+\d+\s+[—-]\s+(.+)$/m.exec(body);
    const status = /^\*\*Status:\*\*\s*(.+)$/im.exec(body)?.[1]?.trim();
    const blockersLine = /^\*\*Blocked by:\*\*\s*(.+)$/im.exec(body)?.[1]?.trim() ?? "";
    if (!status) throw new Error(`Ticket has no **Status:** line: ${filePath}`);
    const blockers = /\bnone\b/i.test(blockersLine)
      ? []
      : blockersLine
          .split(/[;,]/)
          .map((segment) => /^\s*(\d+)\b/.exec(segment)?.[1])
          .filter((id): id is string => Boolean(id))
          .map(normalizeId);
    tickets.push({
      id: normalizeId(match[1]),
      title: heading?.[1]?.trim() ?? match[2].replaceAll("-", " "),
      slug: slugify(match[2]),
      filePath,
      body,
      blockers: [...new Set(blockers)],
      status: status.toLowerCase(),
    });
  }
  tickets.sort((left, right) => Number(left.id) - Number(right.id));
  if (tickets.length === 0) throw new Error(`No NN-*.md tickets found in ${ticketsDir}`);
  validateBlockers(tickets);
  return tickets;
}

function validateBlockers(tickets: Ticket[]): void {
  const ids = new Set(tickets.map((ticket) => ticket.id));
  for (const ticket of tickets) {
    for (const blocker of ticket.blockers) {
      if (!ids.has(blocker)) {
        throw new Error(`Ticket ${ticket.id} references missing blocker ${blocker}`);
      }
      if (blocker === ticket.id) throw new Error(`Ticket ${ticket.id} blocks itself`);
    }
  }
}

export function runnableTickets(tickets: Ticket[]): Ticket[] {
  const byId = new Map(tickets.map((ticket) => [ticket.id, ticket]));
  return tickets.filter(
    (ticket) =>
      ticket.status === RUNNABLE_STATUS &&
      ticket.blockers.every((id) => COMPLETE_STATUSES.has(byId.get(id)?.status ?? "")),
  );
}

async function runTickets(initialOptions: Options, initialTickets: Ticket[]): Promise<void> {
  let tickets = initialTickets;
  const ready = runnableTickets(tickets);
  if (initialOptions.dryRun) {
    printFrontier(ready);
    return;
  }

  let state = await loadOrCreateState(initialOptions);
  let completedCount = 0;

  while (completedCount < initialOptions.maxTickets) {
    tickets = await loadTickets(initialOptions.ticketsDir);
    const next = runnableTickets(tickets)[0];
    if (!next) {
      console.log("No runnable tickets remain.");
      printStatus(tickets, state);
      return;
    }

    const completed = await runOne(initialOptions, next, state);
    state = (await readState(initialOptions.statePath)) ?? state;
    if (!completed) {
      console.error(`Paused after ticket ${next.id}; inspect status and retry explicitly.`);
      process.exitCode = 1;
      return;
    }
    completedCount += 1;
  }
  console.log(`Stopped after ${completedCount} completed ticket(s) due to --max-tickets.`);
}

async function loadOrCreateState(options: Options): Promise<OrchestratorState> {
  const existing = await readState(options.statePath);
  if (existing) {
    assertStateMatches(existing, options);
    await ensureConfiguredWorkspace(existing);
    return existing;
  }

  const prepared =
    options.workspaceMode === "existing-directory"
      ? await inspectWorkDirectory(
          options.repoRoot,
          options.workDirectory,
          true,
          [path.dirname(options.ticketsDir)],
        )
      : await createFeatureWorktree(options);
  const baseCommit = prepared.headCommit;
  const state: OrchestratorState = {
    version: STATE_VERSION,
    feature: options.feature,
    repoRoot: options.repoRoot,
    ticketsDir: options.ticketsDir,
    baseRef: options.baseRef,
    baseCommit,
    integrationHead: baseCommit,
    workspaceMode: options.workspaceMode,
    workDirectory: options.workDirectory,
    branch: prepared.branch,
    runs: {},
    updatedAt: now(),
  };
  await writeState(options.statePath, state);
  return state;
}

function assertStateMatches(state: OrchestratorState, options: Options): void {
  const expected: Array<[string, string, string]> = [
    ["repoRoot", state.repoRoot, options.repoRoot],
    ["ticketsDir", state.ticketsDir, options.ticketsDir],
    ["workDirectory", state.workDirectory, options.workDirectory],
    ["workspaceMode", state.workspaceMode, options.workspaceMode],
    ["feature", state.feature, options.feature],
  ];
  for (const [name, actual, value] of expected) {
    if (pathLike(name) ? !samePath(actual, value) : actual !== value) {
      throw new Error(`State ${name} is ${actual}, but this run requested ${value}`);
    }
  }
}

function pathLike(name: string): boolean {
  return name.endsWith("Root") || name.endsWith("Dir") || name.endsWith("Directory");
}

async function createFeatureWorktree(
  options: Options,
): Promise<{ branch: string; headCommit: string }> {
  const requestedBase = (
    await git(options.repoRoot, ["rev-parse", `${options.baseRef}^{commit}`])
  ).stdout.trim();
  const branch = `codex/${options.feature}`;
  await ensureFeatureWorktree(options.repoRoot, options.workDirectory, branch, requestedBase);
  const prepared = await inspectWorkDirectory(options.repoRoot, options.workDirectory, true);
  if (prepared.headCommit !== requestedBase) {
    throw new Error(
      `Existing feature worktree is at ${prepared.headCommit}, expected ${requestedBase}. ` +
        `Pass --work-dir ${options.workDirectory} to adopt it explicitly or restore its state file.`,
    );
  }
  return prepared;
}

async function ensureConfiguredWorkspace(state: OrchestratorState): Promise<void> {
  if (!(await pathExists(state.workDirectory))) {
    if (state.workspaceMode === "existing-directory") {
      throw new Error(`Configured working directory no longer exists: ${state.workDirectory}`);
    }
    await ensureFeatureWorktree(
      state.repoRoot,
      state.workDirectory,
      state.branch,
      state.integrationHead,
    );
  }
  const prepared = await inspectWorkDirectory(state.repoRoot, state.workDirectory, false);
  if (prepared.branch !== state.branch) {
    const recoverable = Object.entries(state.runs).find(
      ([, run]) =>
        !run.headCommit &&
        Boolean(run.threadId) &&
        run.startCommit === state.integrationHead,
    );
    if (
      recoverable &&
      (await isAncestor(state.workDirectory, recoverable[1].startCommit, prepared.headCommit))
    ) {
      console.warn(
        `Recovering ticket ${recoverable[0]} on worker branch ${prepared.branch}; ` +
          `the scheduler will reconcile it to ${state.branch} after a clean completed result.`,
      );
      return;
    }
    throw new Error(
      `Working directory is on ${prepared.branch}, expected scheduler branch ${state.branch}`,
    );
  }
}

async function runOne(
  options: Options,
  ticket: Ticket,
  state: OrchestratorState,
): Promise<boolean> {
  const prior = state.runs[ticket.id];
  const startCommit = prior?.startCommit ?? state.integrationHead;
  if (!prior) {
    const prepared = await inspectWorkDirectory(
      options.repoRoot,
      state.workDirectory,
      true,
      [path.dirname(options.ticketsDir)],
    );
    if (prepared.branch !== state.branch) {
      throw new Error(`Working directory is on ${prepared.branch}, expected ${state.branch}`);
    }
    if (prepared.headCommit !== state.integrationHead) {
      throw new Error(
        `Working directory HEAD is ${prepared.headCommit}, expected integration head ${state.integrationHead}`,
      );
    }
  }

  const run: TicketRun = {
    attempts: (prior?.attempts ?? 0) + 1,
    startCommit,
    threadId: prior?.threadId,
    headCommit: prior?.headCommit,
    updatedAt: now(),
  };
  state.currentTicket = ticket.id;
  state.runs[ticket.id] = run;
  state.updatedAt = now();
  await updateTicketStatus(ticket, "in-progress");
  await writeState(options.statePath, state);

  console.log(`\n[${ticket.id}] ${ticket.title}`);
  console.log(`work-dir: ${state.workDirectory}`);
  console.log(`branch:   ${state.branch}`);

  let outcome: WorkerOutcome;
  try {
    outcome = await runWorker(options, ticket, run, state);
  } catch (error) {
    const interruption = classifyWorkerException(
      error,
      options.timeoutMinutes,
      error instanceof WorkerTimeoutError,
    );
    run.lastError = interruption.message;
    run.lastFailureKind = interruption.failureKind;
    run.updatedAt = now();
    state.currentTicket = undefined;
    state.updatedAt = now();
    await updateTicketStatus(ticket, interruption.status);
    await writeState(options.statePath, state);
    console.error(`${interruption.status}: ${interruption.message}`);
    return false;
  }

  try {
    if (outcome.status !== "completed") {
      const status = outcome.status === "blocked" ? "blocked" : "failed";
      run.lastError = outcome.blocker ?? outcome.summary;
      run.lastFailureKind = "ticket";
      run.updatedAt = now();
      state.currentTicket = undefined;
      state.updatedAt = now();
      await updateTicketStatus(ticket, status);
      await writeState(options.statePath, state);
      console.error(`${status}: ${run.lastError}`);
      return false;
    }

    const dirty = await workspaceChanges(
      state.workDirectory,
      [path.dirname(options.ticketsDir)],
    );
    if (dirty) throw new Error(`Worker returned completed with an unclean working directory:\n${dirty}`);
    const completedWorkspace = await reconcileCompletedWorkerBranch(
      options.repoRoot,
      state.workDirectory,
      state.branch,
      startCommit,
    );
    const headCommit = completedWorkspace.headCommit;
    if (completedWorkspace.reconciled) {
      console.log(`branch:   reconciled ${completedWorkspace.workerBranch} -> ${state.branch}`);
    }
    if (headCommit === startCommit) {
      throw new Error("Worker returned completed but did not create a commit");
    }
    await assertSchedulerFilesNotCommitted(
      state.workDirectory,
      path.dirname(options.ticketsDir),
      startCommit,
      headCommit,
    );

    run.headCommit = headCommit;
    run.lastError = undefined;
    run.lastFailureKind = undefined;
    run.updatedAt = now();
    state.integrationHead = headCommit;
    state.currentTicket = undefined;
    state.updatedAt = now();
    await updateTicketStatus(ticket, "completed");
    await writeState(options.statePath, state);
    console.log(`completed: ${outcome.summary}`);
    console.log(`commit:    ${headCommit}`);
    if (outcome.tests.length > 0) console.log(`tests:     ${outcome.tests.join("; ")}`);
    return true;
  } catch (error) {
    const message = errorMessage(error);
    run.lastError = message;
    run.lastFailureKind = "completion-gate";
    run.updatedAt = now();
    state.currentTicket = undefined;
    state.updatedAt = now();
    await updateTicketStatus(ticket, "failed");
    await writeState(options.statePath, state);
    console.error(`failed: ${message}`);
    return false;
  }
}

async function runWorker(
  options: Options,
  ticket: Ticket,
  run: TicketRun,
  state: OrchestratorState,
): Promise<WorkerOutcome> {
  const codex = new Codex({
    codexPathOverride: process.env.TICKET_ORCHESTRATOR_CODEX_PATH,
  });
  const gitCommonDirectory = (
    await git(state.workDirectory, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
  ).stdout.trim();
  const threadOptions = {
    workingDirectory: state.workDirectory,
    // Windows workspace-write denies linked-worktree Git metadata and Bee named pipes even when
    // the common directory is explicitly added. Both automatic worktrees and user-supplied linked
    // worktrees need full access to satisfy the commit and validation gates.
    sandboxMode:
      process.platform === "win32"
        ? ("danger-full-access" as const)
        : ("workspace-write" as const),
    approvalPolicy: "never" as const,
    networkAccessEnabled: false,
    additionalDirectories: [gitCommonDirectory],
    model: options.model,
    modelReasoningEffort: options.reasoning,
  };
  const thread = run.threadId
    ? codex.resumeThread(run.threadId, threadOptions)
    : codex.startThread(threadOptions);
  const controller = new AbortController();
  let timedOut = false;
  const timeout = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, options.timeoutMinutes * 60_000);

  try {
    const recovery = run.threadId
      ? `\nRecovery: resume this same ticket from start commit ${run.startCommit}. Inspect existing task commits and the prior result first. If implementation and validation are already complete, verify the clean descendant commit and return its existing result; do not replay migration or create a redundant commit.\n`
      : "";
    const streamed = await thread.runStreamed(workerPrompt(ticket) + recovery, {
      outputSchema: workerOutputSchema,
      signal: controller.signal,
    });
    return await consumeWorkerEvents(streamed.events, async (event) => {
      await captureThreadId(thread, event, run, state, options.statePath);
      if (event.type === "item.completed" && event.item.type === "command_execution") {
        console.log(`  command ${event.item.status}: ${shorten(event.item.command, 100)}`);
      }
    });
  } catch (error) {
    if (timedOut) throw new WorkerTimeoutError(errorMessage(error));
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

export async function consumeWorkerEvents(
  events: AsyncIterable<ThreadEvent>,
  onEvent: (event: ThreadEvent) => Promise<void> = async () => {},
): Promise<WorkerOutcome> {
  let finalResponse = "";
  let failure: string | undefined;
  let completed = false;
  for await (const event of events) {
    await onEvent(event);
    if (event.type === "item.completed" && event.item.type === "agent_message") {
      finalResponse = event.item.text;
    } else if (event.type === "turn.failed") {
      throw new Error(event.error.message);
    } else if (event.type === "error") {
      failure = event.message;
    } else if (event.type === "turn.completed") {
      // The SDK closes its generator and child process on return. Waiting for EOF
      // can hang on CLI shutdown after the authoritative terminal event.
      completed = true;
      break;
    }
  }
  if (failure) throw new Error(failure);
  if (!completed) throw new Error("Worker stream ended without turn.completed");
  return parseOutcome(finalResponse);
}

async function captureThreadId(
  thread: Thread,
  event: ThreadEvent,
  run: TicketRun,
  state: OrchestratorState,
  statePath: string,
): Promise<void> {
  if (event.type !== "thread.started" || !thread.id || run.threadId === thread.id) return;
  run.threadId = thread.id;
  run.updatedAt = now();
  state.updatedAt = now();
  await writeState(statePath, state);
  console.log(`thread:   ${thread.id}`);
}

function workerPrompt(ticket: Ticket): string {
  return `Implement exactly one ticket in the current Git working directory.

Execution contract:
- Treat the ticket below as the complete scope and acceptance contract.
- Use the installed $implement skill when available; follow repository AGENTS.md instructions.
- The current branch is the scheduler-owned shared integration branch and already satisfies any repository requirement to work on a task branch.
- Stay on the current branch. Do not invoke a start-task workflow, create or switch branches, or create a worktree.
- Before implementation, read the ticket file and its sibling feature spec.md completely for cross-ticket design decisions and external validation context.
- Use the current ticket and feature spec as the authority for project paths, runtime scenarios, launcher permissions, and validation scope. Read applicable project instructions and skills before operating there; do not import assumptions or authorizations from an unrelated historical workflow.
- Inspect the repository, implement the ticket, and review the diff against repository standards and every acceptance criterion before committing.
- Report every validation command and result. If validation cannot run, report the concrete reason in the tests field.
- Work only on this Ticket; do not begin or modify a later Ticket.
- Keep the working directory clean after the commit.
- Do not edit, stage, or commit the local tracker or orchestrator state; the scheduler owns those files.
- Stop and report blocked when required authority, unavailable credentials, or a product decision is missing.
- Return only the requested structured result.

Ticket file: ${ticket.filePath}

${ticket.body}`;
}

function parseOutcome(value: string): WorkerOutcome {
  if (!value.trim()) throw new Error("Worker returned no final response");
  let parsed: unknown;
  try {
    parsed = JSON.parse(value);
  } catch (error) {
    throw new Error(`Worker returned invalid JSON: ${shorten(value, 300)}`, { cause: error });
  }
  if (!isRecord(parsed)) throw new Error("Worker outcome is not an object");
  if (!new Set(["completed", "blocked", "failed"]).has(String(parsed.status))) {
    throw new Error(`Invalid worker status: ${String(parsed.status)}`);
  }
  if (typeof parsed.summary !== "string" || !Array.isArray(parsed.tests)) {
    throw new Error("Worker outcome is missing summary or tests");
  }
  return {
    status: parsed.status as WorkerOutcome["status"],
    summary: parsed.summary,
    tests: parsed.tests.map(String),
    blocker: typeof parsed.blocker === "string" ? parsed.blocker : undefined,
  };
}

export function classifyWorkerException(
  error: unknown,
  timeoutMinutes: number,
  timedOut: boolean,
): WorkerExceptionClassification {
  if (timedOut) {
    const suggestedTimeout = Math.max(timeoutMinutes * 2, timeoutMinutes + 30);
    return {
      status: "interrupted",
      failureKind: "execution",
      message:
        `Worker exceeded ${timeoutMinutes} minutes. Its thread and working directory were preserved. ` +
        `Retry the same ticket with --timeout-minutes ${suggestedTimeout}.`,
    };
  }
  return {
    status: "interrupted",
    failureKind: "execution",
    message: `Worker execution was interrupted before a structured result: ${errorMessage(error)}`,
  };
}

async function retryTicket(options: Options, tickets: Ticket[]): Promise<void> {
  if (!options.retryTicket) usage("retry requires --ticket <NN>");
  const id = normalizeId(options.retryTicket);
  const ticket = tickets.find((candidate) => candidate.id === id);
  if (!ticket) throw new Error(`Ticket ${id} does not exist`);
  if (!new Set(["failed", "blocked", "interrupted", "in-progress"]).has(ticket.status)) {
    throw new Error(
      `Ticket ${id} has status ${ticket.status}; only failed/blocked/interrupted/in-progress can retry`,
    );
  }
  await updateTicketStatus(ticket, RUNNABLE_STATUS);
  const state = await readState(options.statePath);
  if (state?.runs[id]) {
    state.runs[id].lastError = undefined;
    state.runs[id].lastFailureKind = undefined;
    state.runs[id].updatedAt = now();
    state.currentTicket = undefined;
    state.updatedAt = now();
    await writeState(options.statePath, state);
  }
  console.log(`Ticket ${id} is ready-for-agent; its existing thread and working directory will be resumed.`);
}

export async function ensureFeatureWorktree(
  repoRoot: string,
  worktree: string,
  branch: string,
  startCommit: string,
): Promise<void> {
  if (await pathExists(worktree)) {
    const actualRoot = (await git(worktree, ["rev-parse", "--show-toplevel"])).stdout.trim();
    if (!samePath(actualRoot, worktree)) {
      throw new Error(`Refusing to use unexpected directory as worktree: ${worktree}`);
    }
    const actualBranch = (await git(worktree, ["branch", "--show-current"])).stdout.trim();
    if (actualBranch !== branch) {
      throw new Error(`Worktree ${worktree} is on ${actualBranch}, expected ${branch}`);
    }
    return;
  }

  await fs.mkdir(path.dirname(worktree), { recursive: true });
  const branchExists = (
    await git(repoRoot, ["show-ref", "--verify", "--quiet", `refs/heads/${branch}`], [0, 1])
  ).code === 0;
  if (branchExists) {
    await git(repoRoot, ["worktree", "add", worktree, branch]);
  } else {
    await git(repoRoot, ["worktree", "add", "-b", branch, worktree, startCommit]);
  }
}

export async function inspectWorkDirectory(
  repoRoot: string,
  workDirectory: string,
  requireClean: boolean,
  ignoredUntrackedRoots: string[] = [],
): Promise<{ branch: string; headCommit: string }> {
  if (!(await isDirectory(workDirectory))) {
    throw new Error(`Working directory does not exist: ${workDirectory}`);
  }
  const actualRoot = (
    await git(workDirectory, ["rev-parse", "--show-toplevel"])
  ).stdout.trim();
  if (!samePath(actualRoot, workDirectory)) {
    throw new Error(`Pass the Git working-tree root, not a subdirectory: ${workDirectory}`);
  }
  const expectedCommon = await commonGitDirectory(repoRoot);
  const actualCommon = await commonGitDirectory(workDirectory);
  if (!samePath(expectedCommon, actualCommon)) {
    throw new Error(`${workDirectory} is not a worktree of ${repoRoot}`);
  }
  const branch = (await git(workDirectory, ["branch", "--show-current"])).stdout.trim();
  if (!branch) throw new Error(`Working directory is on a detached HEAD: ${workDirectory}`);
  if (requireClean) {
    const dirty = await workspaceChanges(workDirectory, ignoredUntrackedRoots);
    if (dirty) throw new Error(`Working directory must be clean before the next ticket:\n${dirty}`);
  }
  const headCommit = (await git(workDirectory, ["rev-parse", "HEAD"])).stdout.trim();
  return { branch, headCommit };
}

export async function reconcileCompletedWorkerBranch(
  repoRoot: string,
  workDirectory: string,
  expectedBranch: string,
  startCommit: string,
): Promise<{
  branch: string;
  headCommit: string;
  reconciled: boolean;
  workerBranch?: string;
}> {
  const prepared = await inspectWorkDirectory(repoRoot, workDirectory, true);
  if (!(await isAncestor(workDirectory, startCommit, prepared.headCommit))) {
    throw new Error(
      `Worker HEAD ${prepared.headCommit} does not descend from ticket start ${startCommit}`,
    );
  }
  if (prepared.branch === expectedBranch) {
    return { ...prepared, reconciled: false };
  }

  const expectedHead = (
    await git(workDirectory, ["rev-parse", `refs/heads/${expectedBranch}^{commit}`])
  ).stdout.trim();
  if (expectedHead !== startCommit && expectedHead !== prepared.headCommit) {
    throw new Error(
      `Scheduler branch ${expectedBranch} moved to ${expectedHead}; ` +
        `refusing to replace it with worker HEAD ${prepared.headCommit}`,
    );
  }
  if (expectedHead !== prepared.headCommit) {
    await git(workDirectory, ["branch", "-f", expectedBranch, prepared.headCommit]);
  }
  await git(workDirectory, ["switch", expectedBranch]);
  const reconciled = await inspectWorkDirectory(repoRoot, workDirectory, true);
  if (reconciled.headCommit !== prepared.headCommit) {
    throw new Error(
      `Scheduler branch ${expectedBranch} resolved to ${reconciled.headCommit}, ` +
        `expected worker HEAD ${prepared.headCommit}`,
    );
  }
  return {
    ...reconciled,
    reconciled: true,
    workerBranch: prepared.branch,
  };
}

async function workspaceChanges(
  workDirectory: string,
  ignoredUntrackedRoots: string[],
): Promise<string> {
  const tracked = (
    await git(workDirectory, ["status", "--porcelain", "--untracked-files=no"])
  ).stdout.trim();
  const untracked = (
    await git(workDirectory, ["ls-files", "--others", "--exclude-standard"])
  ).stdout
    .split(/\r?\n/)
    .map((entry) => entry.trim())
    .filter(Boolean)
    .filter((entry) => {
      const absolute = path.resolve(workDirectory, entry);
      return !ignoredUntrackedRoots.some((root) => isWithin(root, absolute));
    });
  return [tracked, ...untracked.map((entry) => `?? ${entry}`)].filter(Boolean).join("\n");
}

async function assertSchedulerFilesNotCommitted(
  workDirectory: string,
  trackerRoot: string,
  startCommit: string,
  headCommit: string,
): Promise<void> {
  if (!isWithin(workDirectory, trackerRoot)) return;
  const relativeTracker = path.relative(workDirectory, trackerRoot).replaceAll("\\", "/");
  const committed = (
    await git(workDirectory, [
      "diff",
      "--name-only",
      `${startCommit}..${headCommit}`,
      "--",
      relativeTracker,
    ])
  ).stdout.trim();
  if (committed) {
    throw new Error(`Worker committed scheduler-owned tracker files:\n${committed}`);
  }
}

async function commonGitDirectory(workDirectory: string): Promise<string> {
  const raw = (await git(workDirectory, ["rev-parse", "--git-common-dir"])).stdout.trim();
  return path.resolve(workDirectory, raw);
}

async function isAncestor(
  workDirectory: string,
  ancestor: string,
  descendant: string,
): Promise<boolean> {
  return (
    await git(
      workDirectory,
      ["merge-base", "--is-ancestor", ancestor, descendant],
      [0, 1],
    )
  ).code === 0;
}

export async function updateTicketStatus(ticket: Ticket, status: string): Promise<void> {
  const current = await fs.readFile(ticket.filePath, "utf8");
  const updated = current.replace(
    /^\*\*Status:\*\*\s*.+$/im,
    `**Status:** ${status}`,
  );
  if (updated === current) throw new Error(`Could not update status in ${ticket.filePath}`);
  await atomicWrite(ticket.filePath, updated);
}

async function readState(statePath: string): Promise<OrchestratorState | undefined> {
  try {
    const parsed = JSON.parse(await fs.readFile(statePath, "utf8")) as OrchestratorState;
    if (parsed.version !== STATE_VERSION) {
      throw new Error(`Unsupported state version ${parsed.version}`);
    }
    return parsed;
  } catch (error) {
    if (isNodeError(error) && error.code === "ENOENT") return undefined;
    throw error;
  }
}

async function writeState(statePath: string, state: OrchestratorState): Promise<void> {
  await atomicWrite(statePath, `${JSON.stringify(state, null, 2)}\n`);
}

async function atomicWrite(filePath: string, contents: string): Promise<void> {
  await fs.mkdir(path.dirname(filePath), { recursive: true });
  const temporary = `${filePath}.tmp-${process.pid}`;
  await fs.writeFile(temporary, contents, "utf8");
  await fs.rename(temporary, filePath);
}

function printStatus(tickets: Ticket[], state?: OrchestratorState): void {
  for (const ticket of tickets) {
    const blockers = ticket.blockers.length > 0 ? ticket.blockers.join(",") : "-";
    const run = state?.runs[ticket.id];
    const runDetails = [
      run?.threadId ? `thread ${run.threadId}` : undefined,
      run?.lastFailureKind ? `kind ${run.lastFailureKind}` : undefined,
    ].filter(Boolean);
    console.log(
      `${ticket.id}  ${ticket.status.padEnd(16)} blockers=${blockers.padEnd(8)} ${ticket.title}` +
        (runDetails.length > 0 ? ` [${runDetails.join(", ")}]` : ""),
    );
  }
  printFrontier(runnableTickets(tickets));
  if (state) {
    console.log(`work directory:   ${state.workDirectory} (${state.workspaceMode})`);
    console.log(`branch:           ${state.branch}`);
    console.log(`integration head: ${state.integrationHead}`);
  }
}

function printFrontier(tickets: Ticket[]): void {
  console.log(
    tickets.length > 0
      ? `runnable frontier: ${tickets.map((ticket) => ticket.id).join(", ")}`
      : "runnable frontier: empty",
  );
}

type GitResult = { code: number; stdout: string; stderr: string };

async function git(cwd: string, args: string[], allowedCodes = [0]): Promise<GitResult> {
  return await runProcess("git", args, cwd, allowedCodes);
}

async function runProcess(
  command: string,
  args: string[],
  cwd: string,
  allowedCodes: number[],
): Promise<GitResult> {
  return await new Promise((resolve, reject) => {
    const child = spawn(command, args, { cwd, shell: false, windowsHide: true });
    let stdout = "";
    let stderr = "";
    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");
    child.stdout.on("data", (chunk: string) => (stdout += chunk));
    child.stderr.on("data", (chunk: string) => (stderr += chunk));
    child.once("error", reject);
    child.once("close", (code) => {
      const actualCode = code ?? 1;
      if (!allowedCodes.includes(actualCode)) {
        reject(new Error(`${command} ${args.join(" ")} failed (${actualCode}): ${stderr.trim()}`));
      } else {
        resolve({ code: actualCode, stdout, stderr });
      }
    });
  });
}

function assertOutsideRepo(repoRoot: string, target: string, label = "Worktree root"): void {
  const relative = path.relative(repoRoot, target);
  if (relative === "" || (!relative.startsWith("..") && !path.isAbsolute(relative))) {
    throw new Error(`${label} must be outside the repository: ${target}`);
  }
}

function isWithin(root: string, candidate: string): boolean {
  const relative = path.relative(path.resolve(root), path.resolve(candidate));
  return relative === "" || (!relative.startsWith("..") && !path.isAbsolute(relative));
}

function normalizeId(value: string): string {
  return value.padStart(2, "0");
}

function slugify(value: string): string {
  const slug = value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return slug || "ticket";
}

function parsePositiveInteger(value: string): number {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed <= 0) usage(`Expected a positive integer, got ${value}`);
  return parsed;
}

function parsePositiveNumber(value: string): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) usage(`Expected a positive number, got ${value}`);
  return parsed;
}

function now(): string {
  return new Date().toISOString();
}

function samePath(left: string, right: string): boolean {
  return path.resolve(left).toLowerCase() === path.resolve(right).toLowerCase();
}

function shorten(value: string, limit: number): string {
  const flat = value.replace(/\s+/g, " ").trim();
  return flat.length <= limit ? flat : `${flat.slice(0, limit - 1)}…`;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNodeError(error: unknown): error is NodeJS.ErrnoException {
  return error instanceof Error && "code" in error;
}

async function pathExists(candidate: string): Promise<boolean> {
  try {
    await fs.access(candidate);
    return true;
  } catch {
    return false;
  }
}

async function isDirectory(candidate: string): Promise<boolean> {
  try {
    return (await fs.stat(candidate)).isDirectory();
  } catch {
    return false;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch((error) => {
    console.error(errorMessage(error));
    process.exitCode = 1;
  });
}
