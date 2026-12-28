"""Unified verification CLI: candidate snapshot, test runs, log assertions, judge and report.

Every command writes a verify-result-v1 JSON file under
<root>/<task>/<check-id>/result.json and exits with the status code map below.
Standard library only. Python 3.11+.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SCHEMA = "verify-result-v1"
CANDIDATE_SCHEMA = "verify-candidate-v1"
STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_RUN", "INCONCLUSIVE", "NEEDS_HUMAN")
HUMAN_REASONS = ("visual", "subjective", "device", "login", "approval")
STATUS_EXIT = {"PASS": 0, "FAIL": 1, "BLOCKED": 2, "NOT_RUN": 3, "INCONCLUSIVE": 3, "NEEDS_HUMAN": 3}
LINE_LIMIT = 300


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def resolve_root(explicit):
    if explicit:
        return Path(explicit).resolve()
    env = os.environ.get("VERIFY_ROOT")
    if env:
        return Path(env).resolve()
    cwd = Path.cwd().resolve()
    for folder in (cwd, *cwd.parents):
        candidate = folder / ".validation"
        if candidate.is_dir():
            return candidate
    raise ValueError("Evidence root not found: pass --root or set VERIFY_ROOT")


def run_process(cmd, cwd=None, timeout=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


# ---------------------------------------------------------------- result schema

def write_result(root, task, check_id, check_type, status, *, command=None, exit_code=None,
                 evidence=None, started=None, human_reason=None, human_request=None, extra=None):
    if status not in STATUSES:
        raise ValueError(f"Unknown status: {status}")
    if status == "NEEDS_HUMAN":
        if human_reason not in HUMAN_REASONS:
            raise ValueError(f"NEEDS_HUMAN needs human_reason in {HUMAN_REASONS}")
        if not human_request:
            raise ValueError("NEEDS_HUMAN needs human_request")
    check_dir = Path(root) / task / check_id
    check_dir.mkdir(parents=True, exist_ok=True)
    result = {
        "schema": SCHEMA,
        "check_id": check_id,
        "type": check_type,
        "candidate": task_candidate_id(Path(root) / task),
        "command": command or [],
        "exit_code": exit_code,
        "status": status,
        "human_reason": human_reason,
        "human_request": human_request,
        "evidence": evidence or [],
        "started_at": started or now_iso(),
        "ended_at": now_iso(),
        "host": {"hostname": socket.gethostname(), "workspace": str(Path(root).parent)},
    }
    if extra:
        result.update(extra)
    target = check_dir / "result.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return STATUS_EXIT[status]


def task_candidate_id(task_dir):
    path = Path(task_dir) / "candidate.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("candidate_id")
    except (OSError, json.JSONDecodeError):
        return None


# -------------------------------------------------------------------- candidate

def _git_snapshot(path):
    def git(*args):
        proc = subprocess.run(["git", "-C", str(path), *args], capture_output=True)
        if proc.returncode != 0:
            raise RuntimeError("git failed: " + proc.stderr.decode("utf-8", errors="replace").strip())
        return proc.stdout

    head = git("rev-parse", "HEAD").decode().strip()
    diff = git("diff", "HEAD", "--binary")
    others = git("ls-files", "--others", "--exclude-standard", "-z")
    untracked = {}
    for relative in filter(None, others.decode("utf-8", errors="replace").split("\0")):
        target = Path(path) / relative
        if target.is_file():
            untracked[relative] = sha256_file(target)
    return {"vcs": "git", "path": str(path), "head": head,
            "diff_sha256": sha256_bytes(diff), "untracked": dict(sorted(untracked.items()))}


def _parse_ztag(output):
    records, current = [], {}
    for line in output.splitlines():
        if line.startswith("... "):
            key, _, value = line[4:].partition(" ")
            current[key] = value
        elif not line.strip() and current:
            records.append(current)
            current = {}
    if current:
        records.append(current)
    return records


def _p4_snapshot(path):
    root = Path(path)

    def p4(*args, tagged=True):
        cmd = ["p4", "-d", str(root)]
        if tagged:
            cmd.append("-ztag")
        proc = subprocess.run([*cmd, *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError("p4 failed: " + (proc.stderr or proc.stdout).strip())
        return proc.stdout

    info = p4("info", tagged=False)
    client = ""
    for line in info.splitlines():
        if line.startswith("Client name:"):
            client = line.split(":", 1)[1].strip()
            break
    opened = []
    for record in _parse_ztag(p4("opened")):
        client_file = record.get("clientFile", "")
        local = root / client_file[len(f"//{client}/"):] if client and client_file.startswith(f"//{client}/") else None
        opened.append({"depot_file": record.get("depotFile", ""),
                       "client_file": client_file,
                       "action": record.get("action", ""),
                       "change": record.get("change", ""),
                       "sha256": sha256_file(local) if local and local.is_file() else None})
    opened.sort(key=lambda item: item["depot_file"])
    have_change = None
    if client:
        try:
            changes = _parse_ztag(p4("changes", "-m1", f"//{client}/...#have"))
            if changes:
                have_change = changes[0].get("change")
        except RuntimeError:
            have_change = None
    return {"vcs": "p4", "path": str(root), "client": client,
            "have_change": have_change, "opened": opened}


def snapshot_repo(vcs, path):
    if vcs == "git":
        return _git_snapshot(Path(path))
    if vcs == "p4":
        return _p4_snapshot(Path(path))
    raise ValueError(f"Unsupported vcs: {vcs}")


def snapshot_candidate(repos):
    state = {"schema": CANDIDATE_SCHEMA, "repos": [snapshot_repo(vcs, path) for vcs, path in repos]}
    candidate_id = sha256_bytes(json.dumps(state, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return state, candidate_id


def default_repos(workspace):
    found = []
    for name, vcs in (("jnunity", "git"), ("jnunity-packages", "git"), ("Project-T3", "p4")):
        candidate = Path(workspace) / name
        if vcs == "git" and (candidate / ".git").exists():
            found.append((vcs, str(candidate.resolve())))
        elif vcs == "p4" and candidate.is_dir():
            found.append((vcs, str(candidate.resolve())))
    return found


def candidate_check(task_dir):
    """Return (recorded_id, ok) or (None, None) when no manifest exists."""
    path = Path(task_dir) / "candidate.json"
    if not path.is_file():
        return None, None
    data = json.loads(path.read_text(encoding="utf-8"))
    recorded = data.get("candidate_id")
    try:
        _, actual = snapshot_candidate([(r["vcs"], r["path"]) for r in data["repos"]])
    except Exception:
        return recorded, False
    return recorded, actual == recorded


def cmd_candidate(args, root):
    if args.action == "create":
        if args.repo:
            repos = []
            for item in args.repo:
                vcs, sep, path = item.partition(":")
                if not sep or not path:
                    raise ValueError(f"Bad --repo value: {item} (expected git:<path> or p4:<path>)")
                repos.append((vcs, str(Path(path).resolve())))
        else:
            repos = default_repos(Path(root).parent)
        if not repos:
            raise ValueError("No repositories to snapshot; pass --repo git:<path> or p4:<path>")
        state, candidate_id = snapshot_candidate(repos)
        task_dir = Path(root) / args.task
        task_dir.mkdir(parents=True, exist_ok=True)
        manifest = {"schema": CANDIDATE_SCHEMA, "created_at": now_iso(),
                    "repos": [{"vcs": vcs, "path": path} for vcs, path in repos],
                    "state": state, "candidate_id": candidate_id}
        (task_dir / "candidate.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"candidate_id": candidate_id, "task": args.task,
                          "repos": [r["vcs"] + ":" + r["path"] for r in manifest["repos"]]},
                         ensure_ascii=False, sort_keys=True))
        return 0
    recorded, ok = candidate_check(Path(root) / args.task)
    if recorded is None:
        print(json.dumps({"ok": False, "reason": "no candidate.json in task"}, ensure_ascii=False))
        return 4
    print(json.dumps({"ok": bool(ok), "candidate_id": recorded}, ensure_ascii=False, sort_keys=True))
    return 0 if ok else 1


# ----------------------------------------------------------------------- runner

def _powershell():
    return shutil.which("powershell") or "powershell"


def script_path(name):
    """PowerShell helpers live next to this CLI inside the skill directory."""
    return Path(__file__).resolve().parent / name


def ps_command(script, params):
    cmd = [_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    for key, value in params:
        if value is None or value == "" or value is False:
            continue
        if value is True:
            cmd.append("-" + key)
            continue
        cmd.extend(["-" + key, str(value)])
    return cmd


def parse_nunit(path):
    try:
        top = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    node = top if top.tag == "test-run" else top.find(".//test-run")
    if node is None:
        node = top

    def num(key):
        value = node.get(key)
        return int(value) if value and value.lstrip("-").isdigit() else 0

    return {"total": num("total"), "passed": num("passed"),
            "failed": num("failed") + num("errors"), "skipped": num("skipped")}


def _first_error_line(output):
    patterns = re.compile(r"(?i)(error|exception|fatal|failed)")
    for line in output.splitlines():
        if patterns.search(line):
            return line.strip()[:LINE_LIMIT]
    return None


def _classify_run(mode, code, output, results_path):
    issues = []
    if code == 0:
        if mode in ("editmode", "playmode"):
            totals = parse_nunit(results_path) if results_path.is_file() else None
            if totals is None:
                return "INCONCLUSIVE", ["results xml missing: " + str(results_path)]
            if totals["failed"]:
                return "FAIL", [f"failed={totals['failed']} total={totals['total']}"]
            if totals["total"] == 0:
                return "INCONCLUSIVE", ["no tests executed"]
            return "PASS", []
        return "PASS", []
    lowered = output.lower()
    for marker in ("project busy", "no unity.exe found", "engine not found"):
        if marker in lowered:
            line = _first_error_line(output) or marker
            return "BLOCKED", [line]
    if "timed out" in lowered:
        return "INCONCLUSIVE", ["timed out: " + (_first_error_line(output) or "")]
    error = _first_error_line(output)
    if error:
        issues.append(error)
    return "FAIL", issues


def _resolve_timeout(args, default):
    return (args.timeout_minutes or default)


def cmd_run(args, root):
    workspace = Path(root).parent
    task_dir = Path(root) / args.task
    check_dir = task_dir / args.check
    logs = check_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    started = now_iso()
    mode = args.run_mode
    timeout_minutes = _resolve_timeout(args, 180 if mode == "build" else 120)
    console_log = logs / "console.txt"
    result_log = logs / "run.log"
    results_xml = logs / "results.xml"
    evidence = []
    extra = {}

    if mode == "build":
        script = script_path("jn-build-test.ps1")
        params = [("Target", args.target), ("JamTarget", args.jam_target),
                  ("JamConfig", args.jam_config if args.jam_target else None),
                  ("NativeFilter", args.native_filter), ("Engine", args.engine),
                  ("Workspace", str(workspace)), ("Log", str(result_log)),
                  ("TimeoutMinutes", timeout_minutes)]
        check_type = "build"
    else:
        script = script_path("run-test.ps1")
        mode_name = {"native": "Native", "editmode": "EditMode", "playmode": "PlayMode"}[mode]
        params = [("Mode", mode_name), ("Filter", args.filter),
                  ("Categories", args.categories if mode == "native" else None),
                  ("Engine", args.engine), ("Workspace", str(workspace)),
                  ("Log", str(result_log)), ("TimeoutMinutes", timeout_minutes)]
        if mode != "native":
            params.append(("Results", str(results_xml)))
        check_type = mode

    if not script.is_file():
        console_log.write_text(f"script not found: {script}\n", encoding="utf-8")
        evidence.append({"kind": "log", "path": str(console_log), "detail": "wrapper script missing"})
        return write_result(root, args.task, args.check, check_type, "BLOCKED",
                            command=[str(script)], exit_code=None, evidence=evidence,
                            started=started, extra={"issues": ["wrapper script missing: " + str(script)]})

    command = ps_command(script, params)
    timed_out = False
    try:
        proc = run_process(command, cwd=str(workspace), timeout=timeout_minutes * 60)
        code = proc.returncode
        output = text(proc.stdout) + text(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        code = None
        output = text(exc.stdout) + text(exc.stderr) + f"\nTIMED OUT after {timeout_minutes} minutes\n"
    except OSError as exc:
        console_log.write_text(str(exc) + "\n", encoding="utf-8")
        evidence.append({"kind": "log", "path": str(console_log), "detail": "runner failed to start"})
        return write_result(root, args.task, args.check, check_type, "BLOCKED",
                            command=command, exit_code=None, evidence=evidence, started=started,
                            extra={"issues": [str(exc)]})

    console_log.write_text(output, encoding="utf-8")
    evidence.append({"kind": "log", "path": str(console_log), "detail": "process output"})
    if result_log.is_file():
        evidence.append({"kind": "log", "path": str(result_log), "detail": "unity log"})
    if results_xml.is_file():
        evidence.append({"kind": "results", "path": str(results_xml), "detail": "nunit xml"})

    if timed_out:
        status, issues = "INCONCLUSIVE", [f"timed out after {timeout_minutes} minutes"]
    else:
        status, issues = _classify_run(mode, code, output, results_xml)
    if issues:
        extra["issues"] = issues
    if mode in ("editmode", "playmode"):
        totals = parse_nunit(results_xml)
        if totals is not None:
            extra["totals"] = totals
    return write_result(root, args.task, args.check, check_type, status, command=command,
                        exit_code=None if code is None else code, evidence=evidence,
                        started=started, extra=extra)


# ------------------------------------------------------------------------ env

def cmd_env(args, root):
    workspace = Path(root).parent
    check_dir = Path(root) / args.task / args.check
    logs = check_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    started = now_iso()
    console = logs / "console.txt"
    script = script_path("t3-env.ps1")
    if args.env_action == "manifest":
        check_type = "env-manifest"
        params = [("Action", "manifest"), ("Workspace", str(workspace)),
                  ("Restore", True if args.restore else None),
                  ("Overrides", ";".join(args.override) if args.override else None)]
    else:
        check_type = "env-launch"
        params = [("Action", "launch"), ("Workspace", str(workspace)),
                  ("Engine", args.engine), ("Gfx", args.gfx), ("Mode", args.mode),
                  ("Log", args.log)]
    evidence = []
    if not script.is_file():
        console.write_text(f"script not found: {script}\n", encoding="utf-8")
        evidence.append({"kind": "log", "path": str(console), "detail": "helper script missing"})
        return write_result(root, args.task, args.check, check_type, "BLOCKED",
                            command=[str(script)], exit_code=None, evidence=evidence,
                            started=started, extra={"issues": ["helper script missing: " + str(script)]})
    command = ps_command(script, params)
    try:
        proc = run_process(command, cwd=str(workspace), timeout=120)
        code = proc.returncode
        output = text(proc.stdout) + text(proc.stderr)
    except (OSError, subprocess.TimeoutExpired) as exc:
        console.write_text(str(exc) + "\n", encoding="utf-8")
        evidence.append({"kind": "log", "path": str(console), "detail": "runner failed"})
        return write_result(root, args.task, args.check, check_type, "BLOCKED",
                            command=command, exit_code=None, evidence=evidence, started=started,
                            extra={"issues": [str(exc)]})
    console.write_text(output, encoding="utf-8")
    evidence.append({"kind": "log", "path": str(console), "detail": "process output"})
    if code == 0:
        status, issues = "PASS", []
    else:
        lowered = output.lower()
        if any(marker in lowered for marker in ("project busy", "engine not found", "no manifest backup")):
            status, issues = "BLOCKED", [_first_error_line(output) or "environment blocked"]
        else:
            status, issues = "FAIL", [_first_error_line(output) or f"exit {code}"]
    return write_result(root, args.task, args.check, check_type, status, command=command,
                        exit_code=code, evidence=evidence, started=started,
                        extra={"issues": issues} if issues else None)


# ------------------------------------------------------------------ assert log

def cmd_assert_log(args, root):
    if not args.pattern and not args.forbid:
        raise ValueError("assert log needs --pattern or --forbid")
    started = now_iso()
    target = Path(args.file)
    if not target.is_file():
        console = Path(root) / args.task / args.check / "logs"
        console.mkdir(parents=True, exist_ok=True)
        missing = console / "missing.txt"
        missing.write_text(f"log not found: {target}\n", encoding="utf-8")
        return write_result(root, args.task, args.check, "log-assert", "BLOCKED",
                            command=["assert", "log", str(target)], exit_code=None,
                            evidence=[{"kind": "log", "path": str(missing), "detail": "missing input log"}],
                            started=started, extra={"issues": ["log not found: " + str(target)]})
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    flags = re.IGNORECASE if args.ignore_case else 0
    checks = []

    def collect(pattern, kind, min_count):
        rx = re.compile(pattern, flags)
        hits = []
        for number, line in enumerate(lines, 1):
            if rx.search(line):
                hits.append({"line": number, "text": line.strip()[:LINE_LIMIT]})
        ok = len(hits) >= min_count if kind == "require" else len(hits) == 0
        return {"kind": kind, "pattern": pattern, "matched": len(hits),
                "min": min_count if kind == "require" else 0, "ok": ok, "lines": hits[:20]}

    for pattern in args.pattern or []:
        checks.append(collect(pattern, "require", args.min_count))
    for pattern in args.forbid or []:
        checks.append(collect(pattern, "forbid", 0))
    status = "PASS" if all(item["ok"] for item in checks) else "FAIL"
    evidence = [{"kind": "log", "path": str(target), "detail": "asserted log"}]
    return write_result(root, args.task, args.check, "log-assert", status,
                        command=["assert", "log", str(target)], exit_code=0 if status == "PASS" else 1,
                        evidence=evidence, started=started, extra={"assertions": checks})


# ------------------------------------------------------------------------ judge

def cmd_judge(args, root):
    started = now_iso()
    task_dir = Path(root) / args.task
    plan_path = Path(args.plan)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    required = [item if isinstance(item, str) else item["check_id"] for item in plan.get("required") or []]
    optional = [item if isinstance(item, str) else item["check_id"] for item in plan.get("optional") or []]
    if not required:
        raise ValueError("plan.required must be a nonempty list")

    results = {}
    for check_id in dict.fromkeys(required + optional):
        path = task_dir / check_id / "result.json"
        if path.is_file():
            results[check_id] = json.loads(path.read_text(encoding="utf-8"))
        else:
            results[check_id] = {"status": "NOT_RUN", "evidence": []}

    recorded, candidate_ok = candidate_check(task_dir)

    issues = []
    adjusted = {}
    evidence = []
    for check_id in required + optional:
        item = results[check_id]
        status = item.get("status", "NOT_RUN")
        if status == "PASS" and not item.get("evidence"):
            status = "INCONCLUSIVE"
            issues.append(f"{check_id}: PASS without evidence")
        if status == "PASS" and recorded is not None and item.get("candidate") != recorded:
            status = "INCONCLUSIVE"
            issues.append(f"{check_id}: candidate mismatch")
        adjusted[check_id] = status
        if status == "NOT_RUN":
            issues.append(f"{check_id}: not run")
        if check_id in required and status != "PASS":
            issues.append(f"{check_id}: required status {status}")
        if item.get("evidence"):
            evidence.extend(item["evidence"])

    if recorded is None:
        issues.append("candidate manifest missing")
    elif not candidate_ok:
        issues.append("candidate changed since checks ran")

    review_ok = None
    if plan.get("require_review"):
        review_path = task_dir / "review.json"
        review_ok = False
        if review_path.is_file():
            review = json.loads(review_path.read_text(encoding="utf-8"))
            author = review.get("author") or ""
            verifier = review.get("verifier") or ""
            verdict = review.get("verdict") or ""
            review_evidence = review.get("evidence") or []
            if not author or not verifier or author == verifier:
                issues.append("review: verifier must differ from author")
            elif verdict != "PASS":
                issues.append("review: verdict " + str(verdict))
            elif not review_evidence:
                issues.append("review: no evidence")
            else:
                review_ok = True
                evidence.extend(review_evidence)
        else:
            issues.append("review.json missing")
        if not review_ok:
            evidence.append({"kind": "review", "path": str(review_path), "detail": "missing or invalid"})

    required_results = [adjusted[c] for c in required]
    if "FAIL" in required_results:
        status = "FAIL"
    elif "BLOCKED" in required_results:
        status = "BLOCKED"
    elif not all(s == "PASS" for s in required_results):
        status = "INCONCLUSIVE"
    elif recorded is None or not candidate_ok or (plan.get("require_review") and not review_ok):
        status = "INCONCLUSIVE"
    else:
        status = "PASS"
    summary = {
        "schema": SCHEMA,
        "check_id": "judge",
        "type": "judge",
        "candidate": recorded,
        "command": ["judge", "--plan", str(plan_path)],
        "exit_code": STATUS_EXIT[status],
        "status": status,
        "human_reason": None,
        "human_request": None,
        "evidence": evidence,
        "started_at": started,
        "ended_at": now_iso(),
        "host": {"hostname": socket.gethostname(), "workspace": str(Path(root).parent)},
        "required": {c: adjusted[c] for c in required},
        "optional": {c: adjusted[c] for c in optional},
        "issues": issues,
    }
    (task_dir / "judge").mkdir(parents=True, exist_ok=True)
    (task_dir / "judge" / "result.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return STATUS_EXIT[status]


# ----------------------------------------------------------------------- report

def cmd_report(args, root):
    task_dir = Path(root) / args.task
    checks = []
    for path in sorted(task_dir.glob("*/result.json")):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        checks.append({"check_id": item.get("check_id", path.parent.name),
                       "type": item.get("type"),
                       "status": item.get("status"),
                       "human_reason": item.get("human_reason"),
                       "human_request": item.get("human_request"),
                       "evidence": item.get("evidence", []),
                       "issues": item.get("issues", [])})
    if not checks:
        raise ValueError(f"No verification results under {task_dir}")
    counts = {}
    for item in checks:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    blocking = [c for c in checks if c["status"] in ("FAIL", "BLOCKED", "INCONCLUSIVE", "NEEDS_HUMAN")]
    report = {"schema": "verify-report-v1", "task": args.task, "generated_at": now_iso(),
              "candidate": task_candidate_id(task_dir), "counts": counts,
              "checks": checks, "blocking": blocking}
    (task_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.markdown:
        lines = [f"# Verify report: {args.task}", "",
                 f"Candidate: {report['candidate']}", "", "| Check | Type | Status | Human |",
                 "|---|---|---|---|"]
        for item in checks:
            lines.append(f"| {item['check_id']} | {item['type']} | {item['status']} | "
                         f"{item['human_reason'] or ''} |")
        if blocking:
            lines += ["", "## Blocking", ""]
            for item in blocking:
                detail = "; ".join(item["issues"][:3]) or item["human_request"] or ""
                lines.append(f"- **{item['check_id']}** ({item['status']}): {detail}")
        print("\n".join(lines))
    else:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if not blocking else 3


# ---------------------------------------------------------------------- process

def cmd_process_clean(args, root):
    started = now_iso()
    workspace = Path(root).parent
    lock = Path(args.lock) if args.lock else workspace / "Project-T3" / "client" / "Temp" / "UnityLockfile"
    check_dir = Path(root) / args.task / args.check
    logs = check_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    console = logs / "console.txt"
    evidence = []
    issues = []
    command = ["process", "clean"]
    output = ""
    if os.name == "nt":
        query = ("Get-Process -Name Unity,Game,T3,ProjectT3 -ErrorAction SilentlyContinue | "
                 "ForEach-Object { \"$($_.Name):$($_.Id)\" }")
        ps = _powershell()
        command = [ps, "-NoProfile", "-Command", query]
        if args.kill:
            stop = ("Get-Process -Name Unity,Game,T3,ProjectT3 -ErrorAction SilentlyContinue | "
                    "Stop-Process -Force")
            try:
                run_process([ps, "-NoProfile", "-Command", stop], timeout=60)
            except (OSError, subprocess.TimeoutExpired) as exc:
                issues.append("kill failed: " + str(exc))
            command = [ps, "-NoProfile", "-Command", query + "; " + stop]
        try:
            proc = run_process([ps, "-NoProfile", "-Command", query], timeout=60)
            output = text(proc.stdout) + text(proc.stderr)
        except (OSError, subprocess.TimeoutExpired) as exc:
            output = str(exc) + "\n"
            issues.append("process query failed: " + str(exc))
    else:
        output = "non-Windows host: process query skipped\n"
    running = [line.strip() for line in output.splitlines() if line.strip() and ":" in line]
    console.write_text(output, encoding="utf-8")
    evidence.append({"kind": "log", "path": str(console), "detail": "process query"})
    if running:
        issues.append("residual processes: " + ", ".join(running))
    if lock.exists():
        issues.append("lockfile exists: " + str(lock))
        evidence.append({"kind": "lock", "path": str(lock), "detail": "editor lock present"})
    status = "PASS" if not issues else "BLOCKED"
    return write_result(root, args.task, args.check, "process-clean", status, command=command,
                        exit_code=0 if status == "PASS" else None, evidence=evidence,
                        started=started, extra={"running": running, "lockfile": str(lock),
                                                "issues": issues})


# ------------------------------------------------------------------------- main

class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        raise SystemExit(4)


def build_parser():
    parser = Parser(prog="verify", description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=None, help="validation evidence root (default: VERIFY_ROOT or nearest .validation)")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=Parser)

    cand = sub.add_parser("candidate", help="freeze or recheck the candidate")
    csub = cand.add_subparsers(dest="action", required=True, parser_class=Parser)
    create = csub.add_parser("create", help="freeze candidate state")
    create.add_argument("--task", required=True)
    create.add_argument("--repo", action="append", default=[], help="git:<path> or p4:<path>")
    check = csub.add_parser("check", help="recheck candidate state")
    check.add_argument("--task", required=True)

    run = sub.add_parser("run", help="run one verification check")
    rsub = run.add_subparsers(dest="run_mode", required=True, parser_class=Parser)

    def common_run(name, help_text, extra_args=None):
        p = rsub.add_parser(name, help=help_text)
        p.add_argument("--task", required=True)
        p.add_argument("--check", required=True)
        p.add_argument("--engine", default="")
        p.add_argument("--timeout-minutes", type=int, default=0)
        p.add_argument("--filter", default="")
        p.add_argument("--categories", default="Unit Regression Integration")
        p.add_argument("--target", default="editor")
        p.add_argument("--jam-target", default="")
        p.add_argument("--jam-config", default="release")
        p.add_argument("--native-filter", default="")
        return p

    common_run("native", "engine NativeTests through run-test.ps1")
    common_run("editmode", "project EditMode tests through run-test.ps1")
    common_run("playmode", "project PlayMode tests through run-test.ps1")
    common_run("build", "jam build through jn-build-test.ps1")

    env = sub.add_parser("env", help="workspace environment helpers (manifest override, editor launch)")
    esub = env.add_subparsers(dest="env_action", required=True, parser_class=Parser)
    eman = esub.add_parser("manifest", help="override or restore local UPM package paths")
    eman.add_argument("--task", required=True)
    eman.add_argument("--check", required=True)
    eman.add_argument("--override", action="append", default=[], help="<pkg>=<dir>")
    eman.add_argument("--restore", action="store_true")
    elaunch = esub.add_parser("launch", help="launch the T3 Editor")
    elaunch.add_argument("--task", required=True)
    elaunch.add_argument("--check", required=True)
    elaunch.add_argument("--engine", default="")
    elaunch.add_argument("--gfx", default="d3d12", choices=["d3d12", "vulkan"])
    elaunch.add_argument("--mode", default="gui", choices=["gui", "batch"])
    elaunch.add_argument("--log", default="")

    assert_ = sub.add_parser("assert", help="deterministic assertions")
    asub = assert_.add_subparsers(dest="assert_mode", required=True, parser_class=Parser)
    alog = asub.add_parser("log", help="assert patterns in a log file")
    alog.add_argument("--task", required=True)
    alog.add_argument("--check", required=True)
    alog.add_argument("--file", required=True)
    alog.add_argument("--pattern", action="append", default=[])
    alog.add_argument("--forbid", action="append", default=[])
    alog.add_argument("--min-count", type=int, default=1)
    alog.add_argument("--ignore-case", action="store_true")

    judge = sub.add_parser("judge", help="gate required checks, candidate and review")
    judge.add_argument("--task", required=True)
    judge.add_argument("--plan", required=True)

    report = sub.add_parser("report", help="summarize all checks in a task")
    report.add_argument("--task", required=True)
    report.add_argument("--markdown", action="store_true")

    proc = sub.add_parser("process", help="process and lockfile checks")
    psub = proc.add_subparsers(dest="process_action", required=True, parser_class=Parser)
    pclean = psub.add_parser("clean", help="check residual processes and UnityLockfile")
    pclean.add_argument("--task", required=True)
    pclean.add_argument("--check", required=True)
    pclean.add_argument("--lock", default="")
    pclean.add_argument("--kill", action="store_true")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        root = resolve_root(args.root)
        if args.command == "candidate":
            return cmd_candidate(args, root)
        if args.command == "run":
            return cmd_run(args, root)
        if args.command == "env":
            return cmd_env(args, root)
        if args.command == "assert":
            return cmd_assert_log(args, root)
        if args.command == "judge":
            return cmd_judge(args, root)
        if args.command == "report":
            return cmd_report(args, root)
        if args.command == "process":
            return cmd_process_clean(args, root)
    except ValueError as exc:
        print(f"verify: {exc}", file=sys.stderr)
        return 4
    except (OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"verify: {exc}", file=sys.stderr)
        return 4
    parser.error("unknown command")
    return 4


if __name__ == "__main__":
    sys.exit(main())
