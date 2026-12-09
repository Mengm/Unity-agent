"""One explicitly selected, read-only T3 investigation. Never drain the queue."""
import argparse
import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path

from adapter import brief, transaction
from orca_sim import COORD, LocalCLI, Mailbox, close_terminal, log
from preview import preview, readonly_call
from receipts import reconcile


def verify(box, tag, prompt, chat):
    return reconcile(box, tag, prompt, chat, dedicated=True)


def prepare_runs(db, owner):
    binding = db.execute("SELECT channel FROM binding").fetchone()
    if not binding or binding[0] != f"jnpm-dry-run:5029:{owner}":
        raise ValueError("wrong JNPM account or database")
    db.execute("""CREATE TABLE IF NOT EXISTS single_runs(
        key TEXT PRIMARY KEY REFERENCES jobs(key), handle TEXT UNIQUE NOT NULL,
        title TEXT NOT NULL, incarnation TEXT NOT NULL, prompt TEXT NOT NULL,
        proof TEXT, closed INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS batches(
        first_key TEXT PRIMARY KEY REFERENCES jobs(key), manifest TEXT NOT NULL,
        finished INTEGER NOT NULL DEFAULT 0)""")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_batch ON batches(finished) WHERE finished=0")


def claim(path, owner, key, call, *, batch=None):
    # Only the creator of this durable claim can issue a handoff. A restart must
    # locate it by original key, even if the send response was lost.
    with transaction(path) as db:
        prepare_runs(db, owner)
        job = db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()
        if not job:
            raise ValueError("unknown task key")
        saved = db.execute("SELECT * FROM single_runs WHERE key=?", (key,)).fetchone()
        if saved:
            return dict(saved), dict(job), False
        active = db.execute("SELECT * FROM batches WHERE finished=0").fetchone()
        if (active["first_key"] if active else None) != batch:
            raise ValueError("batch owns the queue or has already stopped")
        if active:
            keys = json.loads(active["manifest"])
            for previous in keys[:keys.index(key)]:
                if not db.execute("""SELECT 1 FROM jobs JOIN single_runs USING(key)
                        WHERE key=? AND state='done' AND proof IS NOT NULL AND closed=1""",
                        (previous,)).fetchone():
                    raise ValueError("previous final receipt not settled")
        head = db.execute("""SELECT key FROM jobs WHERE state NOT IN ('done','withdrawn')
            ORDER BY state='pending',priority,id LIMIT 1""").fetchone()
        if not head or head[0] != key or job["state"] != "pending" or not job["current"]:
            raise ValueError("selected item is no longer the pending head; no substitution")
        title = "Adapter-One-" + key[:12]
        term = call("terminal", "create", "--worktree", "path:" + str(Path.home()),
                    "--title", title)["terminal"]
        prompt = brief(key, job["issue"], owner)
        db.execute("INSERT INTO single_runs(key,handle,title,incarnation,prompt) VALUES(?,?,?,?,?)",
                   (key, term["handle"], title, term["incarnationId"], prompt))
        db.execute("UPDATE jobs SET state='dispatching' WHERE key=?", (key,))
        saved = db.execute("SELECT * FROM single_runs WHERE key=?", (key,)).fetchone()
        return dict(saved), dict(job), True


def execute(path, owner, key, call, timeout, *, batch=None):
    session, job, create = claim(path, owner, key, call, batch=batch)
    tag = f"JNPM-{job['issue']}-{key}"
    box = Mailbox(call, session["handle"])
    if create:
        log("handoff", tag=tag)
        call("orchestration", "send", "--from", box.sender, "--to", "bot:" + COORD,
             "--type", "handoff", "--chat", "new", "--subject", tag, "--body", session["prompt"])
    deadline = time.monotonic() + timeout
    chat = job["chat"]
    proof = json.loads(session["proof"]) if session["proof"] else None
    phases = ("dispatching", "unknown", "running", "reviewing", "reporting", "done")
    while not proof:
        state, chat, proof = verify(box, tag, session["prompt"], chat)
        with transaction(path) as db:
            live = db.execute("SELECT state,chat FROM jobs WHERE key=?", (key,)).fetchone()
            if live["chat"] and chat and live["chat"] != chat:
                raise ValueError("conflicting chat")
            if live["state"] == "done":
                proof = json.loads(db.execute("SELECT proof FROM single_runs WHERE key=?", (key,)).fetchone()[0])
                chat = live["chat"]
            elif phases.index(state) > phases.index(live["state"]):
                db.execute("UPDATE jobs SET state=?,chat=? WHERE key=?", (state, chat, key))
                if proof:
                    db.execute("UPDATE single_runs SET proof=? WHERE key=?", (json.dumps(proof), key))
                log("transition", issue=job["issue"], state=state, chat=chat)
        if proof:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("resume with the same key; no additional handoff")
        if box.wait(min(20, remaining)):
            time.sleep(4)
    with transaction(path) as db:
        saved = db.execute("SELECT * FROM single_runs WHERE key=?", (key,)).fetchone()
        if not saved["closed"]:
            close_terminal(call, saved)
            db.execute("UPDATE single_runs SET closed=1 WHERE key=?", (key,))
    return dict(result="verified", issue=job["issue"], key=key, chat=chat, **proof)


def main():
    parser = argparse.ArgumentParser(description="只读调查队首指定的唯一任务，完成后停止")
    parser.add_argument("--key", required=True, help="dry-run --summary 返回的队首任务键")
    parser.add_argument("--orca", default="orca")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if not re.fullmatch("[a-f0-9]{32}", args.key) or args.timeout <= 0:
        parser.error("expected original task key and positive timeout")
    summary = preview(readonly_call, Path.home() / "orca" / "jnpm-adapter", summary=True)
    path = Path(summary["database"])
    with transaction(path) as db:
        owner = db.execute("SELECT owner FROM scan").fetchone()[0]
    result = execute(path, owner, args.key, LocalCLI(args.orca), args.timeout)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, sqlite3.Error, ValueError,
            RuntimeError, KeyError, TypeError) as exc:
        raise SystemExit(f"Single investigation stopped: {exc}") from exc
