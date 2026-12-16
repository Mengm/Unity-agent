"""Finite Claude Code batches. No model calls, background workers or remote writes."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
import uuid

from adapter import number, transaction, workspace_root
from investigation import decide, result, validate
from preview import JNPM_CLI, preview, readonly_call
from reports import export


def uid():
    return uuid.uuid4().hex


def workspace():
    override = os.environ.get("JNPM_LOOP_WORKSPACE")
    root = Path(override) if override else workspace_root()
    if not root.is_absolute():
        raise ValueError("JNPM_LOOP_WORKSPACE must be absolute")
    root = root.resolve(strict=True)
    if not (root / "Project-T3").is_dir():
        raise ValueError("missing Project-T3 workspace")
    for required in (root / "AGENTS.md", JNPM_CLI):
        if not required.is_file():
            raise ValueError(f"missing workspace entry: {required}")
    return root


class Loop:
    def __init__(self, directory, root, call):
        # Match preview's canonical database path even for Windows short names.
        self.directory = Path(directory).resolve()
        self.root = root
        self.project = (root / "Project-T3").resolve(strict=True)
        self.call = call
        self.owner = number(call(["call", "getCurrentUser"])["data"]["id"])
        self.path = self.directory / f"jnpm-5029-{self.owner}.sqlite"

    def scan(self):
        snapshot = preview(self.call, self.directory, summary=True)
        if Path(snapshot["database"]) != self.path:
            raise ValueError("JNPM account changed")
        return snapshot

    def start(self, limit=None, issue=None, retry=False, *, session=None):
        if session and limit != 1:
            raise ValueError("an external worker owns exactly one issue")
        if limit is not None:
            number(limit)
        snapshot = self.scan()
        with transaction(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS loop_batches(
                batch TEXT PRIMARY KEY, workspace TEXT NOT NULL, project TEXT NOT NULL,
                finished INTEGER NOT NULL DEFAULT 0)""")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS loop_active ON loop_batches(finished) WHERE finished=0")
            db.execute("""CREATE TABLE IF NOT EXISTS investigations(
                batch TEXT REFERENCES loop_batches(batch), key TEXT PRIMARY KEY REFERENCES jobs(key),
                position INTEGER NOT NULL, started REAL, turn TEXT UNIQUE, action TEXT,
                history TEXT NOT NULL DEFAULT '[]', UNIQUE(batch,position))""")
            if db.execute("SELECT 1 FROM jobs WHERE state IN ('dispatching','running','unknown','reviewing','reporting')").fetchone():
                raise ValueError("unfinished task; check status and resume")
            if db.execute("SELECT 1 FROM loop_batches WHERE finished=0").fetchone():
                raise ValueError("unfinished batch; check status and resume")
            if db.execute("SELECT revision FROM scan").fetchone()[0] != snapshot["revision"]:
                raise ValueError("scan changed; retry selection")
            if retry:
                old = db.execute("SELECT * FROM jobs WHERE issue=? AND current=1 AND state='done'",
                                 (number(issue),)).fetchone()
                if not old:
                    raise ValueError("retry requires a completed, still assigned issue")
                db.execute("UPDATE jobs SET current=0 WHERE key=?", (old["key"],))
                db.execute("""INSERT INTO jobs(issue,reverts,generation,priority,key,state)
                    VALUES(?,?,?,?,?,'pending')""", (issue, old["reverts"], old["generation"] + 1,
                                                   old["priority"], uid()))
            jobs = db.execute("""SELECT key,issue FROM jobs WHERE current=1 AND state='pending' AND chat IS NULL
                    AND (? IS NULL OR issue=?) ORDER BY priority,id LIMIT ?""",
                              (issue, issue, limit or -1)).fetchall()
            if not jobs:
                if issue is not None:
                    raise ValueError("issue is not pending; no substitution")
                return {"action": "empty"}
            batch = uid()
            db.execute("INSERT INTO loop_batches VALUES(?,?,?,0)", (batch, str(self.root), str(self.project)))
            db.executemany("INSERT INTO investigations(batch,key,position) VALUES(?,?,?)",
                           [(batch, job["key"], i) for i, job in enumerate(jobs)])
            if session:
                # Persist the identity before spawning. A lost response must not trigger another launch.
                key, turn = jobs[0]["key"], uid()
                db.execute("UPDATE jobs SET state='dispatching',chat=? WHERE key=?", (session, key))
                db.execute("UPDATE investigations SET started=?,turn=?,action='investigate' WHERE key=?",
                           (time.time(), turn, key))
                return self._instruction(self._items(db, batch)[0], turn, "investigate", [])
            return dict(action="next", batch=batch, issues=[j["issue"] for j in jobs])

    def _batch(self, db, batch=None):
        row = db.execute("""SELECT * FROM loop_batches WHERE ? IS NULL OR batch=?
                            ORDER BY rowid DESC LIMIT 1""", (batch, batch)).fetchone()
        if not row:
            raise ValueError("no matching batch for current account")
        if Path(row["workspace"]) != self.root or Path(row["project"]) != self.project:
            raise ValueError("workspace changed; restore original workspace")
        return row

    @staticmethod
    def _items(db, batch):
        rows = db.execute("""SELECT i.*,j.issue,j.generation,j.reverts,j.state,j.current,j.report,j.chat AS session
            FROM investigations i JOIN jobs j USING(key) WHERE batch=? ORDER BY position""",
                          (batch,)).fetchall()
        # Preserve archived V1 reports in databases with previously migrated investigations.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='squad_imports'").fetchone():
            saved = dict(db.execute('SELECT task,report FROM squad_imports WHERE batch=?', (batch,)))
            return [dict(r, report=saved[r['key']], state='done') if r['key'] in saved else r for r in rows]
        return rows

    def status(self, batch=None, *, write=False):
        if not self.path.exists():
            return {"action": "empty"}
        with transaction(self.path) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='loop_batches'").fetchone():
                return {"action": "empty"}
            row = self._batch(db, batch)
            items = self._items(db, row["batch"])
            summary = dict(batch=row["batch"], finished=bool(row["finished"]),
                           items=[dict(issue=j["issue"], state=j["state"], generation=j["generation"],
                                       session=j["session"], step=j["action"],
                                       events=len(json.loads(j["history"]))) for j in items])
            if write:
                summary["directory"] = str(export(self.directory, summary, items))
            return summary

    def _instruction(self, job, turn, action, events):
        directory = self.directory / "investigations" / job["batch"] / job["key"]
        directory.mkdir(parents=True, exist_ok=True)
        return dict(batch=job["batch"], key=job["key"], issue=job["issue"], generation=job["generation"],
                    revertTimes=job["reverts"], owner=self.owner, workspace=str(self.root),
                    turn=turn, action=action, history=events, input=str(directory / f"input-{turn}.json"))

    def advance(self, batch, *, resume=False, stopped=None):
        self.scan()
        # Regenerate any reports lost after a committed record and before disk export.
        self.status(batch, write=True)
        with transaction(self.path) as db:
            row = self._batch(db, batch)
            if row["finished"]:
                return dict(action="finished", batch=batch)
            for job in self._items(db, batch):
                if job["state"] in ("done", "withdrawn"):
                    continue
                events = json.loads(job["history"])
                if job["turn"]:
                    if not resume or stopped is None:
                        return dict(action="reconcile", batch=batch, issue=job["issue"],
                                    previous_turn=job["turn"], step=job["action"], events=len(events))
                    if job["session"]:
                        raise ValueError("external worker; use dispatcher with confirmed stopped session")
                    if stopped != job["turn"]:
                        raise ValueError("stale takeover; inspect current turn")
                    if not job["current"]:
                        db.execute("UPDATE jobs SET state='withdrawn' WHERE key=?", (job["key"],))
                        db.execute("UPDATE investigations SET turn=NULL,action=NULL WHERE key=?", (job["key"],))
                        return dict(action="next", batch=batch, withdrawn=job["issue"])
                elif stopped is not None:
                    raise ValueError("no matching active turn")
                turn = uid()
                action = job["action"] or "investigate"
                db.execute("UPDATE jobs SET state=? WHERE key=?",
                           ("reviewing" if action == "review" else "running", job["key"]))
                db.execute("""UPDATE investigations SET turn=?, action=?, started=coalesce(started,?)
                            WHERE key=?""", (turn, action, time.time(), job["key"]))
                return self._instruction(job, turn, action, events)
            db.execute("UPDATE loop_batches SET finished=1 WHERE batch=?", (batch,))
        self.status(batch, write=True)
        return dict(action="finished", batch=batch)

    def record(self, event):
        if not isinstance(event, dict):
            raise ValueError("expected JSON object")
        batch = event["batch"]
        with transaction(self.path) as db:
            self._batch(db, batch)
            job = next((j for j in self._items(db, batch) if j["turn"]), None)
            if job and job["state"] in ("dispatching", "unknown"):
                raise ValueError("external worker; reconcile before manual takeover")
            if not job or (event["turn"], event["key"], number(event["issue"])) != (
                    job["turn"], job["key"], job["issue"]):
                raise ValueError("stale or mismatched investigation")
            validate(event, job["action"])
            events = json.loads(job["history"]) + [event]
            action, reason = decide(events, time.time() - job["started"])
            turn = uid() if action != "done" and job["current"] else None
            db.execute("UPDATE investigations SET history=?,turn=?,action=? WHERE key=?",
                       (json.dumps(events, ensure_ascii=False), turn, action if turn else None, job["key"]))
            if turn:
                db.execute("UPDATE jobs SET state=? WHERE key=?",
                           ("reviewing" if action == "review" else "running", job["key"]))
                return self._instruction(job, turn, action, events)
            if job["current"]:
                report = result(events, reason)
                db.execute("UPDATE jobs SET state='done',report=? WHERE key=?",
                           (json.dumps(report, ensure_ascii=False), job["key"]))
            else:
                db.execute("UPDATE jobs SET state='withdrawn' WHERE key=?", (job["key"],))
        summary = self.status(batch, write=True)
        return dict(action="next", batch=batch, issue=job["issue"], directory=summary["directory"],
                    outcome=reason if job["current"] else "withdrawn")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Claude Code：本地串行调查 T3 Bug，不回写 JNPM")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("scan")
    commands.add_parser("start").add_argument("--limit", type=int)
    for cmd in ("issue", "retry"):
        commands.add_parser(cmd).add_argument("issue", type=int)
    commands.add_parser("record").add_argument("--file", type=Path, required=True)
    for cmd in ("next", "status", "report", "resume"):
        sub = commands.add_parser(cmd)
        sub.add_argument("--batch", required=cmd == "next")
        if cmd == "resume":
            sub.add_argument("--stopped", help="Only after verifying previous work has stopped")
    args = parser.parse_args(argv)
    root = workspace()
    loop = Loop(Path.home() / ".unity-agent/jnpm-loop", root,
                lambda argv: readonly_call(argv, workspace=root))
    cmd = args.command
    if cmd == "scan":
        return loop.scan()
    if cmd == "start":
        return loop.start(args.limit)
    if cmd in ("issue", "retry"):
        return loop.start(issue=number(args.issue), retry=cmd == "retry")
    if cmd in ("status", "report"):
        return loop.status(args.batch, write=cmd == "report")
    if cmd == "record":
        event = json.loads(args.file.read_text(encoding="utf-8-sig"))
        loop.scan()
        return loop.record(event)
    batch = args.batch or loop.status().get("batch")
    if not batch:
        return {"action": "empty"}
    return loop.advance(batch, resume=cmd == "resume", stopped=getattr(args, "stopped", None))


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, OverflowError,
            subprocess.SubprocessError) as exc:
        raise SystemExit(f"JNPM loop stopped: {exc}") from exc
