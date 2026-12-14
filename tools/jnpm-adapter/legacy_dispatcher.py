"""JNPM dispatch entry point. The old investigation transport remains for V1 recovery."""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import uuid

from adapter import number, transaction
from claude import Loop, workspace
import claude_worker as worker
from investigation import result, SOFT_SECONDS
from preview import readonly_call


def settle(loop, job, session, events, reason, roles):
    with transaction(loop.path) as db:
        row = loop._batch(db, job["batch"])
        item, = loop._items(db, job["batch"])
        if (row["finished"] or item["key"] != job["key"] or item["turn"] != job["turn"] or
                item["session"] != session or item["state"] != "dispatching"):
            raise ValueError("worker no longer owns this task")
        if item["current"]:
            report = result(events, reason)
            report.update(session=session, specialists=roles)
            db.execute("UPDATE jobs SET state='done',report=? WHERE key=?",
                       (json.dumps(report, ensure_ascii=False), job["key"]))
        else:
            db.execute("UPDATE jobs SET state='withdrawn' WHERE key=?", (job["key"],))
        db.execute("UPDATE investigations SET turn=NULL,action=NULL,history=? WHERE key=?",
                   (json.dumps(events, ensure_ascii=False), job["key"]))
        db.execute("UPDATE loop_batches SET finished=1 WHERE batch=?", (job["batch"],))


def reclaim(loop, issue, stopped, session):
    """Operator-confirmed takeover. Fence the old turn; never select a different issue."""
    loop.scan()
    with transaction(loop.path) as db:
        batch = loop._batch(db)
        items = loop._items(db, batch["batch"])
        if batch["finished"] or len(items) != 1:
            raise ValueError("not an unfinished single-issue session")
        item = items[0]
        if (item["session"] != stopped or item["issue"] != number(issue) or
                item["state"] not in ("unknown", "dispatching") or item["history"] != "[]"):
            raise ValueError("cannot reclaim changed issue or stale session")
        if not item["current"]:
            db.execute("UPDATE jobs SET state='withdrawn' WHERE key=?", (item["key"],))
            db.execute("UPDATE investigations SET turn=NULL,action=NULL WHERE key=?", (item["key"],))
            db.execute("UPDATE loop_batches SET finished=1 WHERE batch=?", (item["batch"],))
            return dict(action="withdrawn", batch=item["batch"], issue=issue)
        db.execute("""CREATE TABLE IF NOT EXISTS stopped_sessions(
            session TEXT PRIMARY KEY, key TEXT REFERENCES jobs(key), replacement TEXT NOT NULL)""")
        db.execute("INSERT INTO stopped_sessions VALUES(?,?,?)", (stopped, item["key"], session))
        turn = uuid.uuid4().hex
        db.execute("UPDATE jobs SET state='dispatching',chat=? WHERE key=?", (session, item["key"]))
        db.execute("UPDATE investigations SET turn=?,started=unixepoch() WHERE key=?", (turn, item["key"]))
        return loop._instruction(item, turn, "investigate", [])


def once(loop, executable, *, issue=None, timeout=SOFT_SECONDS, stopped=None):
    session = str(uuid.uuid4())
    job = reclaim(loop, issue, stopped, session) if stopped else loop.start(1, issue=issue, session=session)
    if job["action"] in ("empty", "withdrawn"):
        return job
    try:
        details = worker.material(loop.root, job)
        receipt, roles = worker.run(executable, loop.root, job, session, details, timeout)
        events, reason = worker.check(job, receipt, roles)
        loop.scan()  # A withdrawal or new generation cannot inherit this result.
        settle(loop, job, session, events, reason, roles)
    except (Exception, KeyboardInterrupt) as exc:
        with transaction(loop.path) as db:
            db.execute("UPDATE jobs SET state='unknown' WHERE key=? AND chat=? AND state='dispatching'",
                       (job["key"], session))
        raise RuntimeError(f"#{job['issue']} session={session} batch={job['batch']}: {exc}; "
                           "reconcile before takeover, no automatic resend") from exc
    return loop.status(job["batch"], write=True)


def legacy_main():
    parser = argparse.ArgumentParser(description='V1 compatibility only')
    parser.add_argument("command", choices=["legacy-once", "legacy-fix"])
    parser.add_argument("--repo", choices=["jnunity", "jnunity-packages"], help="fix: clean Git checkout")
    parser.add_argument("--file", help="fix: single tracked source path relative to repository")
    parser.add_argument("--verify", type=Path, help="fix: trusted local Python regression driver (absolute path)")
    parser.add_argument("--approve", help="fix: operator approval of the exact reviewed proposal digest")
    parser.add_argument("--issue", type=int, help="only this pending issue, no substitution")
    parser.add_argument("--timeout", type=int, default=SOFT_SECONDS)
    parser.add_argument("--stopped-session", type=uuid.UUID, help="only after verifying the old process and agents stopped")
    args = parser.parse_args()
    args.command = args.command.removeprefix('legacy-')
    if args.command == "fix":
        if not all((args.issue, args.repo, args.file, args.verify)) or args.stopped_session:
            parser.error("fix requires --issue, --repo, --file and --verify, not --stopped-session")
    elif any(x is not None for x in (args.repo, args.file, args.verify, args.approve)):
        parser.error("repair options are invalid for read-only once")
    if args.stopped_session and not args.issue:
        parser.error("--stopped-session requires --issue")
    executable = shutil.which("claude")
    if not executable:
        parser.error("Claude Code CLI not installed")
    if not 0 < args.timeout <= SOFT_SECONDS:
        parser.error(f"timeout must be 1..{SOFT_SECONDS} seconds")
    root = workspace()
    loop = Loop(Path.home() / ".unity-agent/jnpm-loop", root,
                lambda argv: readonly_call(argv, workspace=root))
    if args.command == "fix":
        from repair import fix
        return fix(loop, executable, args.issue, args.repo, args.file, args.verify, args.approve, args.timeout)
    return once(loop, executable, issue=number(args.issue) if args.issue is not None else None,
                timeout=args.timeout, stopped=str(args.stopped_session) if args.stopped_session else None)
