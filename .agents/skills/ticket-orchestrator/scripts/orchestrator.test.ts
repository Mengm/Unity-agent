import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { promises as fs } from "node:fs";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import test from "node:test";
import type { ThreadEvent } from "@openai/codex-sdk";

import {
  classifyWorkerException,
  consumeWorkerEvents,
  ensureFeatureWorktree,
  inspectWorkDirectory,
  loadTickets,
  reconcileCompletedWorkerBranch,
  runnableTickets,
  updateTicketStatus,
} from "./orchestrator.js";

const execFileAsync = promisify(execFile);

test("accepts a terminal result without waiting for CLI EOF and closes the stream", async () => {
  let closed = false;
  async function* events(): AsyncGenerator<ThreadEvent> {
    try {
      yield { type: "item.completed", item: { id: "result", type: "agent_message", text: JSON.stringify({ status: "completed", summary: "done", tests: [], blocker: null }) } };
      yield { type: "turn.completed", usage: { input_tokens: 1, cached_input_tokens: 0, cache_write_input_tokens: 0, output_tokens: 1, reasoning_output_tokens: 0 } };
      throw new Error("CLI EOF must not be awaited after completion");
    } finally {
      closed = true;
    }
  }
  assert.equal((await consumeWorkerEvents(events())).status, "completed");
  assert.equal(closed, true);
});

test("rejects a result without terminal completion and propagates turn failures", async () => {
  async function* incomplete(): AsyncGenerator<ThreadEvent> {
    yield { type: "item.completed", item: { id: "result", type: "agent_message", text: JSON.stringify({ status: "completed", summary: "done", tests: [], blocker: null }) } };
  }
  await assert.rejects(consumeWorkerEvents(incomplete()), /without turn.completed/);
  async function* failed(): AsyncGenerator<ThreadEvent> {
    yield { type: "turn.failed", error: { message: "transport failed" } };
    throw new Error("must stop on terminal failure");
  }
  await assert.rejects(consumeWorkerEvents(failed()), /transport failed/);
});

test("unlocks a blocked edge after its blocker completes", async () => {
  const fixture = await fs.mkdtemp(path.join(os.tmpdir(), "ticket-orchestrator-tracker-"));
  try {
    await fs.writeFile(
      path.join(fixture, "01-first.md"),
      ticket("01", "First", "None — can start immediately", "ready-for-agent"),
    );
    await fs.writeFile(
      path.join(fixture, "02-second.md"),
      ticket("02", "Second", "01 — First", "ready-for-agent"),
    );

    let tickets = await loadTickets(fixture);
    assert.deepEqual(runnableTickets(tickets).map((item) => item.id), ["01"]);

    await updateTicketStatus(tickets[0], "completed");
    tickets = await loadTickets(fixture);
    assert.deepEqual(runnableTickets(tickets).map((item) => item.id), ["02"]);
  } finally {
    await fs.rm(fixture, { recursive: true, force: true });
  }
});

test("treats resolved tickets as blocker-satisfying input", async () => {
  const fixture = await fs.mkdtemp(path.join(os.tmpdir(), "ticket-orchestrator-resolved-"));
  try {
    await fs.writeFile(
      path.join(fixture, "01-first.md"),
      ticket("01", "First", "None — can start immediately", "resolved"),
    );
    await fs.writeFile(
      path.join(fixture, "02-second.md"),
      ticket("02", "Second", "01 — First", "ready-for-agent"),
    );

    const tickets = await loadTickets(fixture);
    assert.deepEqual(runnableTickets(tickets).map((item) => item.id), ["02"]);
  } finally {
    await fs.rm(fixture, { recursive: true, force: true });
  }
});

test("creates and reuses one feature-level Git worktree", async () => {
  const fixture = await fs.mkdtemp(path.join(os.tmpdir(), "ticket-orchestrator-git-"));
  const repo = path.join(fixture, "repo");
  const worktree = path.join(fixture, "worktrees", "feature");
  try {
    await fs.mkdir(repo);
    await git(repo, "init");
    await git(repo, "config", "user.email", "ticket-orchestrator@example.invalid");
    await git(repo, "config", "user.name", "Ticket Orchestrator Test");
    await fs.writeFile(path.join(repo, "seed.txt"), "seed\n");
    await git(repo, "add", "seed.txt");
    await git(repo, "commit", "-m", "seed");
    const startCommit = (await git(repo, "rev-parse", "HEAD")).stdout.trim();

    await ensureFeatureWorktree(repo, worktree, "codex/test-feature", startCommit);
    await ensureFeatureWorktree(repo, worktree, "codex/test-feature", startCommit);

    assert.equal((await git(worktree, "branch", "--show-current")).stdout.trim(), "codex/test-feature");
    assert.equal((await git(worktree, "rev-parse", "HEAD")).stdout.trim(), startCommit);
  } finally {
    const resolved = path.resolve(fixture);
    assert.ok(resolved.startsWith(path.resolve(os.tmpdir())));
    await fs.rm(resolved, { recursive: true, force: true });
  }
});

test("accepts an existing working directory without creating a worktree", async () => {
  const fixture = await fs.mkdtemp(path.join(os.tmpdir(), "ticket-orchestrator-existing-"));
  const repo = path.join(fixture, "repo");
  try {
    await fs.mkdir(repo);
    await git(repo, "init");
    await git(repo, "config", "user.email", "ticket-orchestrator@example.invalid");
    await git(repo, "config", "user.name", "Ticket Orchestrator Test");
    await fs.writeFile(path.join(repo, "seed.txt"), "seed\n");
    await git(repo, "add", "seed.txt");
    await git(repo, "commit", "-m", "seed");
    const trackerRoot = path.join(fixture, "external-tracker", "feature");
    await fs.mkdir(path.join(trackerRoot, "issues"), { recursive: true });
    await fs.writeFile(path.join(trackerRoot, "issues", "01-first.md"), "local tracker\n");
    const before = (await git(repo, "worktree", "list", "--porcelain")).stdout;

    const inspected = await inspectWorkDirectory(repo, repo, true, [trackerRoot]);
    const after = (await git(repo, "worktree", "list", "--porcelain")).stdout;

    assert.ok(inspected.branch.length > 0);
    assert.equal(inspected.headCommit, (await git(repo, "rev-parse", "HEAD")).stdout.trim());
    assert.equal(after, before);
  } finally {
    const resolved = path.resolve(fixture);
    assert.ok(resolved.startsWith(path.resolve(os.tmpdir())));
    await fs.rm(resolved, { recursive: true, force: true });
  }
});

test("reconciles a clean worker branch whose HEAD descends from the ticket start", async () => {
  const fixture = await fs.mkdtemp(path.join(os.tmpdir(), "ticket-orchestrator-branch-"));
  const repo = path.join(fixture, "repo");
  try {
    await fs.mkdir(repo);
    await git(repo, "init", "-b", "codex/integration");
    await git(repo, "config", "user.email", "ticket-orchestrator@example.invalid");
    await git(repo, "config", "user.name", "Ticket Orchestrator Test");
    await fs.writeFile(path.join(repo, "seed.txt"), "seed\n");
    await git(repo, "add", "seed.txt");
    await git(repo, "commit", "-m", "seed");
    const startCommit = (await git(repo, "rev-parse", "HEAD")).stdout.trim();

    await git(repo, "switch", "-c", "codex/ticket-01");
    await fs.writeFile(path.join(repo, "result.txt"), "result\n");
    await git(repo, "add", "result.txt");
    await git(repo, "commit", "-m", "ticket result");
    const resultCommit = (await git(repo, "rev-parse", "HEAD")).stdout.trim();

    const reconciled = await reconcileCompletedWorkerBranch(
      repo,
      repo,
      "codex/integration",
      startCommit,
    );

    assert.equal(reconciled.reconciled, true);
    assert.equal(reconciled.branch, "codex/integration");
    assert.equal(reconciled.headCommit, resultCommit);
    assert.equal((await git(repo, "branch", "--show-current")).stdout.trim(), "codex/integration");
    assert.equal((await git(repo, "rev-parse", "codex/integration")).stdout.trim(), resultCommit);
  } finally {
    const resolved = path.resolve(fixture);
    assert.ok(resolved.startsWith(path.resolve(os.tmpdir())));
    await fs.rm(resolved, { recursive: true, force: true });
  }
});

test("refuses to reconcile when the scheduler branch moved independently", async () => {
  const fixture = await fs.mkdtemp(path.join(os.tmpdir(), "ticket-orchestrator-diverged-"));
  const repo = path.join(fixture, "repo");
  try {
    await fs.mkdir(repo);
    await git(repo, "init", "-b", "codex/integration");
    await git(repo, "config", "user.email", "ticket-orchestrator@example.invalid");
    await git(repo, "config", "user.name", "Ticket Orchestrator Test");
    await fs.writeFile(path.join(repo, "seed.txt"), "seed\n");
    await git(repo, "add", "seed.txt");
    await git(repo, "commit", "-m", "seed");
    const startCommit = (await git(repo, "rev-parse", "HEAD")).stdout.trim();

    await git(repo, "switch", "-c", "codex/ticket-01");
    await fs.writeFile(path.join(repo, "result.txt"), "result\n");
    await git(repo, "add", "result.txt");
    await git(repo, "commit", "-m", "ticket result");
    await git(repo, "branch", "independent", startCommit);
    await git(repo, "switch", "independent");
    await fs.writeFile(path.join(repo, "independent.txt"), "independent\n");
    await git(repo, "add", "independent.txt");
    await git(repo, "commit", "-m", "independent update");
    const independentCommit = (await git(repo, "rev-parse", "HEAD")).stdout.trim();
    await git(repo, "switch", "codex/ticket-01");
    await git(repo, "branch", "-f", "codex/integration", independentCommit);

    await assert.rejects(
      reconcileCompletedWorkerBranch(repo, repo, "codex/integration", startCommit),
      /Scheduler branch codex\/integration moved/,
    );
    assert.equal((await git(repo, "branch", "--show-current")).stdout.trim(), "codex/ticket-01");
    assert.equal((await git(repo, "rev-parse", "codex/integration")).stdout.trim(), independentCommit);
  } finally {
    const resolved = path.resolve(fixture);
    assert.ok(resolved.startsWith(path.resolve(os.tmpdir())));
    await fs.rm(resolved, { recursive: true, force: true });
  }
});

test("classifies worker timeouts and transport failures as recoverable interruptions", () => {
  const timeout = classifyWorkerException(new Error("The operation was aborted"), 120, true);
  assert.equal(timeout.status, "interrupted");
  assert.equal(timeout.failureKind, "execution");
  assert.match(timeout.message, /--timeout-minutes 240/);

  const transport = classifyWorkerException(
    new Error("Codex Exec exited with code 1: stream disconnected"),
    120,
    false,
  );
  assert.equal(transport.status, "interrupted");
  assert.equal(transport.failureKind, "execution");
  assert.match(transport.message, /Codex Exec exited with code 1/);
});

function ticket(id: string, title: string, blockedBy: string, status: string): string {
  return `# ${id} — ${title}\n\n**What to build:** Test behavior.\n\n**Blocked by:** ${blockedBy}\n\n**Status:** ${status}\n\n- [ ] Works\n`;
}

async function git(cwd: string, ...args: string[]): Promise<{ stdout: string; stderr: string }> {
  return await execFileAsync("git", args, { cwd, encoding: "utf8" });
}
