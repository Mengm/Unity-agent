"""A finite real batch. The original ordered keys are also the resume token."""
import argparse
import json
import re
import sqlite3
import subprocess
from pathlib import Path

from adapter import transaction
from once import execute, prepare_runs
from orca_sim import LocalCLI, log
from preview import preview, readonly_call


def reserve(path, owner, keys):
    if (len(keys) < 2 or len(set(keys)) != len(keys)
            or not all(re.fullmatch("[a-f0-9]{32}", k) for k in keys)):
        raise ValueError("expected at least two distinct ordered task keys")
    with transaction(path) as db:
        prepare_runs(db, owner)
        saved = db.execute("SELECT manifest FROM batches WHERE first_key=?", (keys[0],)).fetchone()
        if saved:
            if json.loads(saved[0]) != keys:
                raise ValueError("changed batch manifest")
            return
        if (db.execute("SELECT 1 FROM batches WHERE finished=0").fetchone()
                or db.execute("SELECT 1 FROM single_runs WHERE closed=0").fetchone()
                or db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('pending','done','withdrawn')").fetchone()):
            raise ValueError("another investigation or batch is active")
        head = db.execute("""SELECT key FROM jobs WHERE current=1 AND state='pending'
            ORDER BY priority,id LIMIT ?""", (len(keys),)).fetchall()
        if [row[0] for row in head] != keys:
            raise ValueError("pending order changed; no substitution")
        db.execute("INSERT INTO batches(first_key,manifest) VALUES(?,?)", (keys[0], json.dumps(keys)))


def run(keys, call, timeout, refresh):
    keys = list(keys)
    path = Path(refresh()["database"])
    with transaction(path) as db:
        owner = db.execute("SELECT owner FROM scan").fetchone()[0]
    reserve(path, owner, keys)
    reports = []
    for key in keys:
        if reports and Path(refresh()["database"]) != path:
            raise ValueError("JNPM account changed")
        result = execute(path, owner, key, call, timeout, batch=keys[0])
        if result["result"] != "verified" or result["key"] != key:
            raise ValueError("unverified investigation")
        if reports and reports[-1]["messages"][-1]["sequence"] >= result["messages"][0]["sequence"]:
            raise ValueError("overlapping investigations")
        reports.append(result)
        log("verified", issue=result["issue"], final=result["messages"][-1]["id"])
    with transaction(path) as db:
        db.execute("UPDATE batches SET finished=1 WHERE first_key=?", (keys[0],))
    return dict(result="verified", batch=keys[0], investigations=reports)


def main():
    parser = argparse.ArgumentParser(description="串行执行指定的真实只读调查，清单用完即停止")
    parser.add_argument("--keys", nargs="+", required=True, help="按队首顺序列出所有已授权任务键，恢复时原样传入")
    parser.add_argument("--orca", default="orca")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("expected positive per-issue timeout")

    def refresh():
        return preview(readonly_call, Path.home() / "orca" / "jnpm-adapter", summary=True)

    result = run(args.keys, LocalCLI(args.orca), args.timeout, refresh)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, sqlite3.Error, ValueError,
            RuntimeError, KeyError, TypeError) as exc:
        raise SystemExit(f"Batch stopped: {exc}") from exc
