"""Shared evidence review, drift detection and acceptance for harness and auto-goal checks."""
from pathlib import Path
import time

from adapters.native_gate import digest
from selector import require

STAT_FASTPATH_BYTES = 1024 * 1024
STAT_SETTLE_NS = 2_000_000_000


def snapshot(files):
    result = {}
    for raw in files:
        p = Path(raw).absolute()
        require(p.is_file(), f"Not a file: {p}")
        result[str(p)] = digest(p)
    return result


def stat_map(paths):
    stats = {}
    for file in paths:
        st = Path(file).stat()
        stats[str(file)] = [st.st_size, st.st_mtime_ns]
    return stats


def changed(item):
    paths = []
    recorded = item.get("file_stats", {})
    now_ns = time.time_ns()
    for file, expected in item.get("files", {}).items():
        try:
            p = Path(file)
            st = p.stat()
            prev = recorded.get(file)
            if (prev is not None and st.st_size > STAT_FASTPATH_BYTES
                    and prev == [st.st_size, st.st_mtime_ns]
                    and now_ns - st.st_mtime_ns > STAT_SETTLE_NS):
                continue
            if digest(p) == expected:
                continue
        except (OSError, ValueError):
            pass
        paths.append(file)
    return paths


def inspect_task(task, vh=None):
    results = {}
    for key, item in task["checks"].items():
        stale = changed(item)
        results[key] = {"state": "stale" if stale else item["state"], "changed": stale}
    pending = [key for key, item in results.items() if item["state"] != "passed"]
    if vh is None:
        vh = {}
        if "harness" in task:
            from runner import status
            vh = status(task)
    return {"checks": results, "pending": pending, "blocks": task.get("blocks", {}),
            "open_assignments": task.get("assignments", {}),
            "wait_for": task.get("wait_for"), "harness": vh,
            "ready": bool(results) and not pending and not task.get("blocks", {}) and not task.get("assignments")
                     and not task.get("wait_for") and not vh.get("hold")}


def evaluate(task, a, vh=None):
    cmd, key, checks = a.action, a.key, task["checks"]
    require(cmd in ("fail", "pivot", "verify", "review"), "Unsupported operation")
    require(key in checks, "Unknown check")
    item = checks[key]
    if cmd == "fail":
        require(item["state"] != "replan", "Record a pivot before retrying")
        repeat = item.get("symptom") == a.symptom
        item.update(state="replan" if repeat else "failed", symptom=a.symptom)
        item.pop("files", None)
        item.pop("file_stats", None)
        detail = f"{a.symptom} · {a.note} · {item['state']}"
    elif cmd == "pivot":
        require(item["state"] in ("replan", "failed"), "No failed attempt to reconsider")
        item["state"] = "pending"
        detail = a.note
    elif cmd == "verify":
        require(not item.get("automatic"), "Machine check requires run")
        if key.startswith("VH.") and "harness" in task:
            if vh is None:
                from runner import status
                vh = status(task)
            require(not vh.get("hold"), "Refresh the plan before verification")
        require(item["state"] != "replan", "Record a pivot before retrying")
        files = snapshot(a.file)
        item.update(state="review", files=files, file_stats=stat_map(files), author=a.author)
        detail = f"{a.author} · {a.note}"
    else:
        require(item["state"] == "review", "Verify before review")
        if key.startswith("VH.") and "harness" in task and not a.reject:
            if vh is None:
                from runner import status
                vh = status(task)
            require(not vh.get("hold"), "Harness is stale or stopped")
        if not a.reject:
            require(not changed(item), "Evidence changed. Verify again")
            independent = a.reviewer.strip().casefold() not in ("self", item["author"].strip().casefold())
            require(independent or not item["independent"], "Independent reviewer required")
            extra = snapshot(a.file)
            for name, file_hash in extra.items():
                require(item["files"].get(name, file_hash) == file_hash, "Evidence changed. Verify again")
            item["files"].update(extra)
            item.setdefault("file_stats", {}).update(stat_map(extra))
            item["state"] = "passed"
            item.pop("symptom", None)
        else:
            item["state"] = "rejected"
        detail = f"{a.reviewer} · {item['state']} · {a.note}"
    return detail
