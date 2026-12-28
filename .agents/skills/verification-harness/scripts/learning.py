"""Save reviewed T3 examples separately from the immutable verification plan."""
import json
import os
from pathlib import Path
import re
import unicodedata

from selector import SKILL_DIR, atomic_write, fingerprint, load, load_catalog, require

SKILL = SKILL_DIR
GENERIC = {"scope", "identity", "classify", "docs", "delivery"}
TOPIC = re.compile(r"[a-z][a-z0-9_-]{0,62}")
PRIVATE = re.compile(
    r"(?i)(?:[a-z]:[\\/]|[\\/]{2}|https?:|@|[a-z0-9]{32,}|"
    r"password|passwd|secret|api[_-]?key|authorization|bearer|cookie|token[=: ]|"
    r"密码|密钥|令牌|(?:\d{1,3}\.){3}\d{1,3}|(?:^|\s)[~/\\]|[\x00-\x1f<>\x60])"
)


def enabled():
    return (SKILL / "features" / "README.md").is_file() and (Path.cwd() / "Project-T3").is_dir()


def auto_topics():
    return {row["auto_gate"]: row["id"] for row in load_catalog() if row.get("auto_gate")}


def options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--no-learn", action="store_true", help="audit without saving T3 examples")
    group.add_argument("--lesson", nargs=5, action="append",
                       metavar=("CHECK", "TOPIC", "WHEN", "ACTION", "OBSERVED"),
                       help="attach a concise observation to a verified check")


def directory(name):
    require(TOPIC.fullmatch(name), "invalid lesson topic")
    base = SKILL / "experience"
    dest = base / name
    require(base.resolve() == base and dest.resolve() == dest, "unexpected experience link")
    return dest


def suggest(plan):
    """An inaccessible local example must never prevent planning or execution."""
    try:
        return references(plan)
    except (OSError, ValueError):
        return []


def references(plan):
    if plan.get("mode") != "verify" or not enabled():
        return []
    names = {row["id"] for row in plan.get("features", [])}
    names.update("gate-" + g["id"] for g in plan["gates"] if g["id"] not in GENERIC)
    found = []
    for name in sorted(names):
        folder = directory(name)
        paths = [p for p in folder.glob("*.json") if re.fullmatch(r"[0-9a-f]{64}", p.stem)
                 and p.is_file() and p.resolve().parent == folder and not p.is_symlink()]
        if paths:
            latest = sorted(paths, key=lambda p: p.stat().st_mtime_ns, reverse=True)[:3]
            found.append(dict(topic=name, count=len(paths), examples=[p.as_posix() for p in latest]))
    return found


def clean(value):
    require(isinstance(value, str) and 1 <= len(value.strip()) <= 180, "use short lesson fields")
    text = unicodedata.normalize("NFKC", value.strip())
    require(not PRIVATE.search(text), "remove paths, identifiers, secrets or markup from lesson")
    return " ".join(text.split())


def automatic(plan, spec):
    from adapters.offline_queries import OPTIONS as OFFLINE_OPTIONS
    topics = auto_topics()
    for key, adapter in plan.get("adapters", {}).items():
        if adapter == "offline":
            opt = OFFLINE_OPTIONS[key]
            data = opt["example"](spec[key], clean)
            topic = opt["topic"]
        elif adapter == "qa_render":
            route = spec["qa_render"]
            data = dict(scene=route["scene"], quality=route["quality"], waypoints=route["total"],
                        compared=bool(route.get("baseline")))
            topic = topics.get(key, "gate-" + key)
        elif key in ("native", "editmode", "playmode") and adapter in ("native", "nunit", "unitytest"):
            opts = spec["native"] if key == "native" else spec["nunit"][key]
            names = sorted(set(opts["expected"]))
            if not names or len(names) > 100 or not all(
                    isinstance(n, str) and re.fullmatch(r"[\w.+:(), \-]{1,180}", n)
                    and not PRIVATE.search(n) for n in names):
                continue
            data = dict(cases=names)
            if key == "native":
                data["repeat"] = opts["repeat"]
            topic = topics.get(key, "gate-" + key)
        else:
            continue
        yield "VH." + key, topic, data


def publish(record):
    """Publish a complete file once even if multiple audits finish together."""
    folder = directory(record["topic"])
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (fingerprint(record["example"]) + ".json")
    created = atomic_write(dest, json.dumps(record, ensure_ascii=False, indent=2) + "\n", exclusive=True)
    if not created:
        require(not dest.is_symlink() and load(dest)["example"] == record["example"],
                "experience file conflict")
    return created


def capture(task, audit, args, plan_data=None):
    if args.no_learn or not audit["ready"] or not enabled():
        return {"status": "skipped"}
    h = task.get("harness", {})
    if h.get("mode", "verify") != "verify" or task.get("tester"):
        return {"status": "skipped"}
    owner = task.get("owner", task.get("thread", ""))
    if owner and owner != os.getenv("CODEX_THREAD_ID", ""):
        return {"status": "not_owner"}
    plan_obj = plan_data if plan_data is not None else (load(h["plan"]) if h else {})
    rows = list(automatic(plan_obj, load(h["spec"]))) if h else []
    for key, name, when, action, observed in args.lesson or []:
        gate = key.removeprefix("VH.")
        require(key in task["checks"] and gate not in GENERIC, "choose a verified functional check")
        require(TOPIC.fullmatch(name)
                and ((SKILL / "features" / (name + ".md")).is_file()
                     or (key.startswith("VH.") and name == "gate-" + gate)), "unknown lesson topic")
        rows.append((key, name, dict(when=clean(when), action=clean(action), observed=clean(observed))))
    records = []
    for key, name, example in rows:
        item = task["checks"][key]
        require(item["state"] == "passed" and item.get("files"), "lesson needs reviewed evidence")
        records.append(dict(topic=name, example=example, check=key, source=task["id"],
                            evidence=fingerprint(sorted(item["files"].values()))))
    added = sum(publish(record) for record in records)
    return dict(status="saved" if added else "unchanged", added=added,
                duplicates=len(records) - added, topics=sorted({r["topic"] for r in records}))


def finish(task, audit, args, plan_data=None):
    """Called only by audit under the task lock. Learning never changes acceptance."""
    try:
        return capture(task, audit, args, plan_data=plan_data)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return dict(status="error", reason=str(exc) if isinstance(exc, ValueError) else type(exc).__name__)


def report(cmd, task, audit, args, out, plan_data=None):
    """Attach learning or experience hints to CLI output for both harness and auto-goal."""
    if cmd == "audit":
        out["learning"] = finish(task, audit, args, plan_data=plan_data)
    elif cmd in ("start", "new", "harness", "show") and task.get("harness") and not audit["harness"].get("hold"):
        plan_obj = plan_data if plan_data is not None else load(task["harness"]["plan"])
        out["experience"] = suggest(plan_obj)
