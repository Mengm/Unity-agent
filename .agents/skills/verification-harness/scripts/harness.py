"""Standalone verification sessions. All paths in the spec are relative to the workspace."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from evaluator import evaluate, inspect_task
from runner import execute, register, select
from selector import load, require


def parse():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="override session storage")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("plan", "start", "harness", "run", "show", "audit", "verify", "review", "fail", "pivot"):
        p = commands.add_parser(name)
        if name not in ("plan", "start"):
            p.add_argument("id")
        if name in ("plan", "start", "harness"):
            p.add_argument("spec", type=Path)
        if name == "run":
            p.add_argument("--only", action="append")
        if name in ("verify", "review", "fail", "pivot"):
            p.add_argument("key")
            p.add_argument("note")
        if name in ("verify", "review"):
            p.add_argument("--file", action="append", required=name == "verify", default=[])
        if name == "review":
            p.add_argument("--reviewer", required=True)
            p.add_argument("--reject", action="store_true")
        if name == "verify":
            p.add_argument("--author", required=True)
        if name == "fail":
            p.add_argument("--symptom", required=True)
    for name in ("prepare-packages","restore-packages"):
        p=commands.add_parser(name)
        p.add_argument("spec",type=Path)
        p.add_argument("backup",type=Path)
    p=commands.add_parser("nunit-control")
    p.add_argument("spec",type=Path)
    p.add_argument("platform",choices=["editmode","playmode"])
    p.add_argument("output",type=Path)
    args = parser.parse_args()
    for key, value in vars(args).items():
        if isinstance(value, str):
            require(value.strip(), "empty " + key)
    return args


def write_state(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main():
    args = parse()
    cmd = args.action
    if cmd=="nunit-control":
        from adapters.p0 import batch
        cfg=load(args.spec)
        n=cfg["nunit"][args.platform]
        require(cfg["mode"]=="verify" and cfg["candidate"] and cfg["environment"] and n["run"] is True
                and n["expected"] and n["red"]["failures"],"explicit red control required")
        out=args.output.resolve()
        out.mkdir(parents=True)
        batch(cfg,args.platform,out,control=True)
        emit(load(out/"receipt.json"))
        return 0
    if cmd in ("prepare-packages","restore-packages"):
        from adapters.p0 import manifest
        emit(manifest(load(args.spec),args.backup.resolve(),cmd=="restore-packages"))
        return 0
    if cmd == "plan":
        spec = load(args.spec)
        spec.setdefault("mode", "verify")
        emit(select(spec)[1])
        return 0
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
    root = (args.root or home / "verification-harness" / "runs").resolve()
    ident = uuid4().hex[:12] if cmd == "start" else args.id
    require(re.fullmatch("[0-9a-f]{12}", ident), "invalid session ID")
    folder = root / ident
    if cmd == "start":
        folder.mkdir(parents=True)
    require(folder.resolve(strict=True).parent == root, "invalid session path")
    state = folder / "verification.json"
    with (folder / ".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if cmd == "start":
            task = dict(id=ident, workspace=str(Path.cwd().resolve()), checks={}, events=[])
        else:
            task = load(state)
            require(task["id"] == ident and Path(task["workspace"]) == Path.cwd().resolve(),
                    "session ID or workspace mismatch")
        if cmd in ("start", "harness"):
            detail = register(task, args.spec, folder)
        elif cmd == "run":
            detail = execute(task, folder, args.only)
        elif cmd in ("verify", "review", "fail", "pivot"):
            detail = args.key + " " + evaluate(task, args)
        if cmd not in ("show", "audit"):
            task["events"].append(dict(time=datetime.now(timezone.utc).isoformat(),
                                       kind=cmd, thread=os.getenv("CODEX_THREAD_ID", ""), detail=detail))
            write_state(state, task)
        audit = inspect_task(task)
        result = dict(id=ident, folder=str(folder), audit=audit)
        if cmd == "show":
            result["task"] = task
        elif cmd != "audit":
            result["harness"] = task["harness"]
        emit(result)
        if cmd == "audit":
            return int(not audit["ready"])
        if cmd == "run":
            return int(not task["harness"]["last"]["ok"])
        return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, subprocess.SubprocessError) as exc:
        print(f"verification-harness: {exc}", file=sys.stderr)
        sys.exit(2)
