"""Shared evidence review, drift detection and acceptance for harness checks."""
from pathlib import Path
from adapters.native_gate import digest
from selector import require


def snapshot(files):
    return {str(p): digest(p) for p in (Path(f).absolute() for f in files)}


def changed(item):
    paths = []
    for file, expected in item.get("files", {}).items():
        try:
            if digest(Path(file)) == expected:
                continue
        except (OSError, ValueError):
            pass
        paths.append(file)
    return paths


def inspect_task(task):
    results = {}
    for key, item in task["checks"].items():
        stale = changed(item)
        results[key] = {"state": "stale" if stale else item["state"], "changed": stale}
    pending = [key for key, item in results.items() if item["state"] != "passed"]
    vh = {}
    if "harness" in task:
        from runner import status
        vh = status(task)
    return {"checks": results, "pending": pending, "blocks": task.get("blocks", {}),
            "open_assignments": task.get("assignments", {}),
            "wait_for": task.get("wait_for"), "harness": vh,
            "ready": bool(results) and not pending and not task.get("blocks", {}) and not task.get("assignments")
                     and not task.get("wait_for") and not vh.get("hold")}


def evaluate(task, a):
    cmd, key, checks = a.action, a.key, task["checks"]
    require(cmd in ("fail", "pivot", "verify", "review"), "Unsupported operation")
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
        detail = a.note
    elif cmd == "verify":
        require(not item.get("automatic"), "Machine check requires run")
        if key.startswith("VH.") and "harness" in task:
            from runner import status
            require(not status(task).get("hold"),"Refresh the plan before verification")
        require(item["state"] != "replan", "Record a pivot before retrying")
        files = snapshot(a.file)
        item.update(state="review", files=files, author=a.author)
        detail = f"{a.author} · {a.note}"
    else:
        require(item["state"] == "review", "Verify before review")
        if key.startswith("VH.") and "harness" in task and not a.reject:
            from runner import status
            require(not status(task).get("hold"),"Harness is stale or stopped")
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
    return detail
