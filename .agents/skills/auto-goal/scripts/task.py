"""Local handoff records for Auto Goal. No native Goal state is modified."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def fingerprint(path):
    require(path.is_file(), f"Not a file: {path}")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot(files):
    return {str(p): fingerprint(p) for p in (Path(f).absolute() for f in files)}


def changed(item):
    paths = []
    for file, digest in item.get("files", {}).items():
        try:
            if fingerprint(Path(file)) == digest:
                continue
        except (OSError, ValueError):
            pass
        paths.append(file)
    return paths


def inspect_task(task):
    if "harness" in task:
        from verification import inspect_task as inspect_verification
        return inspect_verification(task)
    results = {}
    for key, item in task["checks"].items():
        stale = changed(item)
        results[key] = {"state": "stale" if stale else item["state"], "changed": stale}
    pending = [key for key, item in results.items() if item["state"] != "passed"]
    return {"checks": results, "pending": pending, "blocks": task["blocks"],
            "open_assignments": task.get("assignments", {}),
            "wait_for": task.get("wait_for"), "harness": {},
            "ready": bool(results) and not pending and not task["blocks"] and not task.get("assignments")
                     and not task.get("wait_for")}


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def render(folder, task, audit):
    docs = {
        "goal": [task["objective"], f"工作区 {task['workspace']}", f"约束 {task['scope']}"],
        "progress": [f"初始线程 {task['thread']}", f"当前线程 {task.get('owner', task['thread'])}",
                     f"最近更新 {task['updated']}"] + [
                         f"- 待收回 {k} · {v}" for k, v in task.get("assignments", {}).items()],
        "decisions": [],
        "verification": [f"记录检查 {'通过' if audit['ready'] else '未通过'}"],
        "blockers": [f"- 未解除 {k} · {v}" for k, v in task["blocks"].items()]
    }
    if task.get("wait_for"):
        docs["blockers"].append(f"- 等待 {task['wait_for']} · {task.get('next','')}")
    if audit.get("harness"):
        docs["verification"].append(json.dumps(audit["harness"],ensure_ascii=False))
    for key, item in task["checks"].items():
        result = audit["checks"][key]
        docs["goal"].append(f"- {key} · {item['criterion']} · 独立复核 {item['independent']}")
        lines = [f"## {key} · {result['state']}", item["criterion"]]
        lines.extend(f"- 需重验 {f}" for f in result["changed"])
        lines.extend(f"- `{h}`  {p}" for p, h in item.get("files", {}).items())
        docs["verification"].append("\n".join(lines))
    for event in task["events"]:
        kind = event["kind"]
        section = {"decision": "decisions", "pivot": "decisions", "fail": "blockers",
                   "block": "blockers", "unblock": "blockers", "verify": "verification",
                   "review": "verification"}.get(kind, "progress")
        docs[section].append(f"- {event['time']} · {kind} · {event['detail']}")
    for name, lines in docs.items():
        atomic_write(folder / (name + ".md"), "\n\n".join([f"# {name} · {task['id']}"] + lines) + "\n")


def apply(task, a, folder):
    cmd = a.action
    checks = task["checks"]
    key = getattr(a, "key", "")
    detail = getattr(a, "note", "")
    thread = os.getenv("CODEX_THREAD_ID", "")
    owner = task.get("owner", task["thread"])
    tester = task.get("tester")
    delegated = tester and tester["thread"] == thread
    if delegated:
        require(tester["job"] in task["assignments"] and not task.get("wait_for"),
                "Testing assignment is inactive or paused")
        require(cmd == "run" or (cmd in ("verify", "review", "fail") and key in task["harness"]["ids"]),
                "Tester can only execute and record the assigned harness checks")
        if cmd == "verify":
            require(a.author == thread, "Use the actual tester ID as author")
        if cmd == "review":
            require(a.reviewer == thread, "Use the actual tester ID as reviewer")
    elif tester:
        require(cmd not in ("harness", "run") and not (
            cmd in ("verify", "review", "fail", "pivot") and key in task["harness"]["ids"]),
            "Collect the active test assignment before changing verification")
    if cmd == "takeover":
        require(thread and thread != owner, "Need a different thread to take over")
        require((owner or "unowned") == a.previous, "Previous owner changed. Inspect again")
        task["owner"] = thread
        detail = f"{owner} -> {thread} · {a.note}"
    elif owner != thread and not delegated:
        raise ValueError("Different owner. Check original thread and use takeover before modifying")
    elif cmd in ("harness","run"):
        from verification import execute, register
        if cmd=="harness":
            detail=register(task,a.spec,folder)
        else:
            detail=execute(task,folder,a.only)
    elif cmd == "progress":
        task["wait_for"] = None
        task["next"] = ""
    elif cmd == "wait":
        require(a.kind in ("human_test", "human_approve", "external"), "Unknown wait kind")
        task["wait_for"] = a.kind
        task["next"] = a.note
        detail = f"{a.kind} · {a.note}"
    elif cmd == "unwait":
        require(task.get("wait_for"), "Task is not waiting")
        task["wait_for"] = None
        task["next"] = a.note
    elif cmd == "assign":
        jobs = task.setdefault("assignments", {})
        require(key not in jobs, "Assignment already open")
        if a.tester:
            require(thread and a.tester.casefold() not in (thread.casefold(), "self"),
                    "Need a separate tester thread")
            require(not tester and not task.get("wait_for"), "Testing already assigned or paused")
            require(task.get("harness", {}).get("mode") == "verify", "Register a live plan first")
            from verification import status
            hold = status(task)["hold"]
            require(not hold, hold)
            task["tester"] = dict(job=key, thread=a.tester)
            # A cancelled assignment must never release an earlier pass as a fresh run.
            for gate in task["harness"]["ids"]:
                if checks[gate]["state"] in ("passed", "review"):
                    checks[gate]["state"] = "pending"
            detail = f"{a.tester} · {a.note}"
        jobs[key] = a.note
    elif cmd == "collect":
        require(key in task.get("assignments", {}), "Unknown assignment")
        if tester and tester["job"] == key:
            del task["tester"]
        del task["assignments"][key]
    elif cmd == "check":
        require(key not in checks, "Check already exists")
        checks[key] = {"criterion": a.note, "independent": a.independent, "state": "pending"}
    elif cmd == "block":
        require(key not in task["blocks"], "Block already recorded")
        task["blocks"][key] = a.note
    elif cmd == "unblock":
        require(key in task["blocks"], "Unknown block")
        del task["blocks"][key]
    elif cmd in ("verify", "review", "pivot", "fail") and checks.get(key, {}).get("vh"):
        from verification import evaluate
        detail = evaluate(task, a)
    elif cmd in ("verify", "review", "pivot", "fail"):
        require(key in checks, "Unknown check")
        item = checks[key]
        if cmd == "fail":
            require(item["state"] != "replan", "Record a pivot before retrying")
            repeat = item.get("symptom") == a.symptom
            item.update(state="replan" if repeat else "failed", symptom=a.symptom)
            item.pop("files", None)
            detail = f"{a.symptom} · {a.note} · {item['state']}"
        elif cmd == "pivot":
            require(item["state"] in ("replan", "failed"), "No failed attempt to reconsider")
            item["state"] = "pending"
        elif cmd == "verify":
            require(not item.get("automatic"), "Machine check requires task.py run, not manual verify")
            require(item["state"] != "replan", "Record a pivot before retrying")
            files = snapshot(a.file)
            item.update(state="review", files=files, author=a.author)
            detail = f"{a.author} · {a.note}"
        else:
            require(item["state"] == "review", "Verify before review")
            if not a.reject:
                require(not changed(item), "Evidence changed. Verify again")
                independent = a.reviewer.strip().casefold() not in ("self", item["author"].strip().casefold())
                require(independent or not item["independent"], "Independent reviewer required")
                extra = snapshot(a.file)
                for name, digest in extra.items():
                    require(item["files"].get(name, digest) == digest, "Evidence changed. Verify again")
                item["files"].update(extra)
                item["state"] = "passed"
                item.pop("symptom", None)
            else:
                item["state"] = "rejected"
            detail = f"{a.reviewer} · {item['state']} · {a.note}"
    task["updated"] = now()
    task["events"].append({"time": task["updated"], "kind": cmd,
                           "thread": os.getenv("CODEX_THREAD_ID", ""),
                           "detail": f"{key} {detail}".strip()})


def parse():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="override task storage for isolated trials")
    parser.add_argument("--brief", action="store_true", help="only status, check names and artifact location")
    sub = parser.add_subparsers(dest="action", required=True)
    new = sub.add_parser("new")
    new.add_argument("objective")
    new.add_argument("--scope", required=True)
    new.add_argument("--verification",type=Path,help="attach a T3 verification spec on creation")
    sub.add_parser("list").add_argument("query", nargs="?", default="")
    setup=sub.add_parser("harness",help="register a T3 verification plan")
    setup.add_argument("id")
    setup.add_argument("spec",type=Path)
    run=sub.add_parser("run",help="execute selected T3 adapters")
    run.add_argument("id")
    run.add_argument("--only",action="append",help="gate name without VH. (repeatable)")
    for action in ("show", "audit", "takeover", "assign", "collect", "progress", "decision", "block", "unblock",
                   "check", "fail", "pivot", "verify", "review", "wait", "unwait"):
        p = sub.add_parser(action)
        p.add_argument("id")
        if action in ("show", "audit"):
            continue
        if action == "wait":
            p.add_argument("kind", choices=("human_test", "human_approve", "external"))
        elif action not in ("takeover", "progress", "decision", "unwait"):
            p.add_argument("key")
        p.add_argument("note")
        if action == "takeover":
            p.add_argument("--previous", required=True)
        elif action == "assign":
            p.add_argument("--tester", help="delegate live Harness checks to this child thread until collect")
        elif action == "check":
            p.add_argument("--independent", action="store_true")
        elif action == "verify":
            p.add_argument("--author", required=True)
            p.add_argument("--file", action="append", required=True)
        elif action == "review":
            p.add_argument("--reviewer", required=True)
            p.add_argument("--reject", action="store_true")
            p.add_argument("--file", action="append", default=[])
        elif action == "fail":
            p.add_argument("--symptom", required=True)
    a = parser.parse_args()
    for key, value in vars(a).items():
        if isinstance(value, str) and key != "query":
            require(value.strip(), f"Empty {key}")
    return a


def main():
    a = parse()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    root = a.root or home / "auto-goal" / "tasks"
    workspace = Path.cwd().resolve()
    cmd = a.action
    if cmd == "list":
        matches = []
        for record in root.glob("*/state.json"):
            try:
                data = json.loads(record.read_text(encoding="utf-8"))
                if (workspace == Path(data["workspace"]) and
                        a.query.casefold() in (data["id"] + " " + data["objective"]).casefold()):
                    row = {k: data[k] for k in ("id", "objective", "updated", "thread")}
                    row["owner"] = data.get("owner", data["thread"])
                    matches.append(row)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"Cannot read {record}: {exc}", file=sys.stderr)
        emit(sorted(matches, key=lambda d: d["updated"], reverse=True))
        return 0
    task_id = uuid4().hex[:12] if cmd == "new" else a.id
    require(re.fullmatch("[0-9a-f]{12}", task_id), "Invalid task ID")
    folder = root / task_id
    if cmd == "new":
        folder.mkdir(parents=True)
    require(folder.resolve().parent == root.resolve(), "Unexpected task path")
    state = folder / "state.json"
    # A short OS lock is released even on abrupt process exit.
    with (folder / ".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if cmd == "new":
            task = dict(id=task_id, workspace=str(workspace), objective=a.objective,
                        scope=a.scope, thread=os.getenv("CODEX_THREAD_ID", ""),
                        owner=os.getenv("CODEX_THREAD_ID", ""), assignments={},
                        checks={}, events=[], blocks={}, wait_for=None, next="", updated=now())
            if a.verification:
                from verification import register
                detail=register(task,a.verification,folder)
                task["events"].append(dict(time=now(),kind="harness",thread=task["thread"],detail=detail))
        else:
            task = json.loads(state.read_text(encoding="utf-8"))
            require(task["id"] == task_id and Path(task["workspace"]) == workspace,
                    f"Task belongs to {task['workspace']}. Check the task ID and working directory")
            if cmd not in ("show", "audit"):
                apply(task, a, folder)
        if cmd not in ("show", "audit"):
            atomic_write(state, json.dumps(task, ensure_ascii=False, indent=2) + "\n")
        audit = inspect_task(task)
        render(folder, task, audit)
        out = {"id": task_id, "folder": str(folder), "audit": audit}
        if cmd in ("harness","run") or (cmd=="new" and a.verification):
            out["harness"]=task["harness"]
        if cmd == "show":
            out["task"] = task
        if a.brief:
            vh = task.get("harness", {})
            out = dict(id=task_id, folder=str(folder), ready=audit["ready"],
                       pending=audit["pending"], blocked=list(audit["blocks"]),
                       wait=audit["wait_for"], open=list(audit["open_assignments"]),
                       tester=task.get("tester"), hold=audit["harness"].get("hold"),
                       attempt=vh.get("last", {}).get("attempt"))
        emit(out)
        if cmd=="run" and not task["harness"]["last"]["ok"]:
            return 1
        return 1 if cmd == "audit" and not audit["ready"] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, subprocess.SubprocessError) as exc:
        print(f"auto-goal: {exc}", file=sys.stderr)
        sys.exit(2)
