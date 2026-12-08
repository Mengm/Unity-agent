"""Assignments, evidence and completion gates for one locked squad run."""
from datetime import datetime, timezone
import hashlib
import subprocess
import json
import re
from runtime import atomic
from pathlib import Path
from uuid import uuid4

import candidate


def now():
    return datetime.now(timezone.utc).isoformat()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return path.read_text(encoding="utf-8-sig")


def frozen(path, data):
    if path.exists():
        need(path.read_bytes() == data, "Snapshot content mismatch: " + str(path))
    else:
        with path.open("xb") as stream:
            stream.write(data)


def version(st):
    return dict(plan_sha=st.get("plan_sha"), changes_sha=st.get("changes_sha"),
                candidate_sha=st.get("candidate", {}).get("sha"), review_id=st.get("review_id"),
                environment_sha=st.get("environment", {}).get("sha"), preparation_id=st.get("preparation_id"))


def current(st, record):
    return all(record.get(k) == v for k, v in version(st).items())


def assignment(st, key):
    entries = st.get("assignments", {})
    need(key in entries, "Unknown assignment for this run.")
    return entries[key]


def assign(st, kind, role, mode, agent_id=None, **details):
    key = uuid4().hex
    record = dict(assignment_id=key, kind=kind, role=role, mode=mode, agent_id=agent_id,
                  started=now(), **version(st), **details)
    st.setdefault("assignments", {})[key] = record
    return record


def authors(st):
    return {st.get("code_author_id"), *(t["previous"] for t in st.get("transfers", []))}


def bind(st, key, agent_id):
    job = assignment(st, key)
    agent = agent_id.strip()
    need(current(st, job) and not job.get("result") and not job.get("report_sha")
         and (job["kind"] != "test" or st.get("active_test") == key),
         "Assignment is no longer active.")
    need(agent and job.get("agent_id") in (None, agent), "Cannot change an assigned agent.")
    if job.get("formal") or job.get("post_review"):
        need(agent not in authors(st), "Use an independent tester.")
    if job["kind"] == "assist":
        need(agent != (st.get("investigations") or [{}])[-1].get("agent_id"), "Use a separate supporting agent.")
    job["agent_id"] = agent


def require_authorized_candidate(run, st, *, source_only=False):
    sha = st.get("plan_sha")
    need(sha and st.get("approval", {}).get("plan_sha") == sha and st.get("acp_code_pass"),
         "Current plan approval and code consensus required.")
    for name, value, ext in (("plan", sha, "md"), ("diff", st["changes_sha"], "patch")):
        need(digest((run/f"{name}-{value}.{ext}").read_bytes()) == value, f"Modified {name} snapshot.")
    need(st.get("review_id") and st.get("code_author_id"), "Repeat code review for this legacy candidate.")
    candidate.verify(st.get("candidate"))
    if not source_only:
        need(not st.get("environment_pending"), "Complete prepare-test --mode environment before verification.")
        if st["candidate"].get("source_only"):
            need("upm" not in st["candidate"]["spec"] or st.get("environment"),
                 "Run prepare-test --mode environment and confirm Unity resolution before verification.")
            actual = candidate.verify_environment(st["candidate"]["spec"], st.get("environment"))
            if actual["observed"]:
                st["environment"] = actual


def invalidate(st, reason):
    st["invalidated"] = reason
    clear_environment(st)
    st.pop("acceptance", None)
    st.pop("active_test", None)
    st.pop("review_id", None)
    st["acp_code_pass"] = False
    st["phase"] = "revise_code"


def clear_environment(st):
    for key in ("environment", "preparation_id", "environment_pending", "environment_error"):
        st.pop(key, None)


def prepare_packages(run, st, job):
    spec = st.get("candidate", {}).get("spec", {})
    if "upm" not in spec:
        return
    plan = candidate.package_plan(spec["upm"])
    original = Path(plan["manifest"]).read_bytes()
    sha = digest(original)
    snapshot = run/f"manifest-{sha}.json"
    frozen(snapshot, original)
    job["upm"] = dict(plan, original_sha=sha, snapshot=str(snapshot))


def switch_upm(a, run, st):
    """Tester-only operation. Never edit a lock file or invoke Unity on the user's behalf."""
    job = assignment(st, a.assignment_id)
    need(job.get("mode") == "environment" and job.get("upm") and current(st, job)
         and st.get("active_test") == a.assignment_id and a.agent_id.strip() == job.get("agent_id"),
         "Bind the active environment assignment to this tester first.")
    if job.get("post_review"):
        require_authorized_candidate(run, st, source_only=True)
    else:
        candidate.verify(st["candidate"])
    spec = st["candidate"]["spec"]
    plan = job["upm"]
    path = Path(plan["manifest"])
    original = path.read_bytes()
    if plan.get("switched_sha") == digest(original):
        return plan
    need(digest(original) == plan["original_sha"], "Manifest changed since dispatch. Inspect before switching.")
    before = json.loads(original.decode("utf-8-sig"))
    text = original.decode("utf-8")
    for name, change in plan["packages"].items():
        if not change["switch"]:
            continue
        value = change["before"]
        need(isinstance(value, str) and value.startswith("file:"), "Only existing file: references can switch.")
        # Replace exactly one JSON value and confirm that no other property changed.
        pattern = r'(' + re.escape(json.dumps(name)) + r'\s*:\s*)"(?:[^"\\]|\\.)*"'
        text, count = re.subn(pattern, lambda match: match[1] + json.dumps(change["target"], ensure_ascii=False), text)
        need(count == 1, "Missing or ambiguous package reference: " + name)
        before["dependencies"][name] = change["target"]
    updated = text.encode("utf-8")
    need(json.loads(updated.decode("utf-8-sig")) == before, "Unexpected change outside the requested packages.")
    if updated != original:
        if "p4" in spec:
            p4 = spec["p4"]
            relative = path.relative_to(candidate.absolute(p4["root"])).as_posix()
            rows = candidate.p4_state(dict(p4, files=[relative]))["files"]
            need(next(iter(rows.values())).get("action") == "edit", "Run authorized p4 edit on manifest.json first.")
        need(path.read_bytes() == original, "Manifest changed during preparation.")
        atomic(path, updated)
    plan["switched_sha"] = digest(updated)
    return plan


def begin_test(a, run, st):
    formal = a.action == "test"
    post_review = not formal and bool(st.get("acp_code_pass"))
    if formal:
        require_authorized_candidate(run, st)
        scope = list(dict.fromkeys(st.get("required_cases", []) + (a.case or [])))
        scope = scope or ["default"]
        need(all(case.strip() for case in scope), "Empty test case.")
        if a.agent_id:
            need(a.agent_id.strip() and a.agent_id.strip() not in authors(st), "Use an independent tester.")
        st["required_cases"] = scope
        st["phase"] = "testing"
    else:
        need(bool(a.goal) == (a.mode == "reproduction"), "Use --goal setup_only or observe only for reproduction.")
        need(a.scope.strip(), "Describe the authorized scope and stop condition.")
        if post_review:
            need(a.mode == "environment" and st["phase"] in ("code_pass", "tested", "accepted"),
                 "Only environment preparation is available after review, outside active verification.")
            require_authorized_candidate(run, st, source_only=True)
            spec = st["candidate"]["spec"]
            if a.workspace:
                supplied = candidate.load(a.workspace)
                need(all(spec.get(k) == v for k, v in supplied.items()) and spec.keys() - supplied.keys() <= {"git"},
                     "Cannot replace the reviewed workspace during preparation.")
            if a.agent_id:
                need(a.agent_id.strip() not in authors(st), "Use an independent tester.")
        else:
            need(st["phase"] in ("new", "investigated", "researched", "prepared", "reproduced",
                                 "not_reproduced", "preparation_incomplete"),
                 "Prepare before plan review or after code consensus.")
            if a.workspace or st.get("candidate"):
                spec = candidate.load(a.workspace) if a.workspace else st["candidate"]["spec"]
                st["candidate"] = candidate.capture(spec, source_only=True)
                if a.mode == "environment" and "upm" not in spec and "artifacts" in spec:
                    try:
                        st["candidate"] = candidate.capture(spec)
                    except (ValueError, OSError):
                        pass  # Preparing a missing build is allowed.
        st.pop("invalidated", None)
        scope = [a.goal or "environment"]
    previous = st.get("active_test")
    if previous:
        active = assignment(st, previous)
        need(active["mode"] == a.mode and active["cases"] == scope
             and active["scope"] == a.scope and current(st, active)
             and (not a.agent_id or active["agent_id"] == a.agent_id.strip()),
             "A different test is still active. Record or block it first.")
        return active
    if post_review:
        clear_environment(st)
        st.pop("acceptance", None)
        st.update(phase="code_pass", environment_pending=True, preparation_id=uuid4().hex)
    job = assign(st, "test", "unity_tester", a.mode, (a.agent_id or "").strip() or None,
                 cases=scope, scope=a.scope, goal=None if formal else a.goal, formal=formal, post_review=post_review)
    if a.mode == "environment":
        prepare_packages(run, st, job)
    st["active_test"] = job["assignment_id"]
    return job


def record_result(a, run, st):
    job = assignment(st, a.assignment_id)
    agent = a.agent_id.strip()
    need(job["kind"] == "test" and agent and job["agent_id"] in (None, agent), "Wrong tester or assignment.")
    data = a.report.read_bytes()
    sha = digest(data)
    if "result" in job:
        need(job["result"]["report_sha"] == sha, "Conflicting result for completed assignment.")
        return
    stale = st.get("active_test") != a.assignment_id or not current(st, job)
    if job["formal"] or job.get("post_review"):
        need(agent not in authors(st), "Use an independent tester.")
    report = json.loads(data.decode("utf-8-sig"))
    need(isinstance(report, dict) and isinstance(report.get("cases"), dict), "Expected a cases object.")
    if job["formal"]:
        need(all(isinstance(report.get(k), str) and report[k].strip() for k in ("environment", "command"))
             and "exit_code" in report and (report["exit_code"] is None or type(report["exit_code"]) is int)
             and isinstance(report.get("uncovered"), list),
             "Include environment, command, exit_code (null for manual checks) and uncovered list.")
    cases = report["cases"]
    need(cases and set(cases).issubset(job["cases"]), "Empty result or undeclared case.")
    allowed = {"pass", "fail", "blocked", "not_run", "inconclusive"}
    if job["mode"] == "reproduction":
        allowed = {"blocked", "inconclusive", "not_run"}
        allowed.update({"ready"} if job["goal"] == "setup_only" else {"reproduced", "not_reproduced"})
    for name, item in cases.items():
        need(isinstance(item, dict) and isinstance(item.get("status"), str)
             and item["status"] in allowed, "Invalid outcome for " + name)
        if job["formal"] and item["status"] == "pass":
            need(name not in report["uncovered"], "A passing case cannot also be uncovered: " + name)
        need(isinstance(item.get("evidence"), str) and item["evidence"].strip(),
             "Provide evidence or a reason for " + name)
    ready = None
    if not stale and job["mode"] == "environment" and cases["environment"]["status"] == "pass" and st.get("candidate"):
        if job.get("post_review"):
            require_authorized_candidate(run, st, source_only=True)
        else:
            candidate.verify(st["candidate"])
        spec = st["candidate"]["spec"]
        ready = candidate.environment(spec)
        if "upm" in spec:
            resolved = report.get("resolved_packages")
            need(isinstance(resolved, dict), "Report Unity resolved_packages from PackageInfo.resolvedPath.")
            for name, expected in spec["upm"]["packages"].items():
                need(name in resolved and candidate.absolute(resolved[name]) == candidate.absolute(expected),
                     "Unity resolved package mismatch: " + name)
    frozen(run/f"test-{sha}.json", data)
    job["agent_id"] = agent
    job["result"] = dict(report_sha=sha, cases=cases, finished=now(), snapshot=str(run/f"test-{sha}.json"))
    for field in ("environment", "command", "exit_code", "uncovered", "temporary_changes", "resolved_packages"):
        if field in report:
            job["result"][field] = report[field]
    if stale:
        job["result"]["stale"] = True
        return
    st.pop("active_test")
    if ready:
        job["result"]["environment_snapshot"] = ready
        st["environment"] = ready
    if job.get("post_review"):
        st["last_preparation"] = job["assignment_id"]
        st["environment_pending"] = ready is None
        st["phase"] = "code_pass"
        return
    if job["formal"]:
        if not recheck(st):
            job["result"]["stale"] = True
            return
        st["phase"] = "tested"
    else:
        outcome = next(iter(cases.values()))["status"]
        st["phase"] = {"reproduced": "reproduced", "not_reproduced": "not_reproduced",
                       "ready": "prepared", "pass": "prepared"}.get(outcome, "preparation_incomplete")
        st["last_preparation"] = job["assignment_id"]


def results(run, st):
    latest = {}
    testers = set()
    for job in st.get("assignments", {}).values():
        if (not job.get("formal") or not current(st, job) or "result" not in job
                or job["result"].get("stale")):
            continue
        result = job["result"]
        sha = result["report_sha"]
        raw = (run/f"test-{sha}.json").read_bytes()
        need(digest(raw) == sha and json.loads(raw.decode("utf-8-sig"))["cases"] == result["cases"],
             "Modified test evidence.")
        testers.add(job["agent_id"])
        latest.update(result["cases"])
    return latest, testers


def accept(a, run, st):
    need(st["phase"] == "tested" and not st.get("active_test"), "Complete current verification first.")
    require_authorized_candidate(run, st)
    cases, testers = results(run, st)
    reviewer = a.agent_id.strip()
    need(reviewer and reviewer not in testers and reviewer not in authors(st),
         "Acceptance must be independent of the implementer and testers.")
    missing = [name for name in st["required_cases"] if cases.get(name, {}).get("status") != "pass"]
    need(cases and not missing, "Unpassed cases: " + ", ".join(missing))
    need(a.summary.strip(), "Summarize the independent evidence check.")
    st["acceptance"] = dict(reviewer=reviewer, summary=a.summary.strip(), time=now(), **version(st))
    st["phase"] = "accepted"


def finish(a, run, st):
    phase = st["phase"]
    need(not st.get("active_test") and a.summary.strip(), "Complete active work and provide a delivery summary.")
    if phase == "accepted":
        need(current(st, st["acceptance"]), "Stale acceptance.")
        require_authorized_candidate(run, st)
        results(run, st)
    elif phase in ("prepared", "reproduced", "not_reproduced", "preparation_incomplete"):
        job = assignment(st, st["last_preparation"])
        result = job["result"]
        sha = result["report_sha"]
        need(digest((run/f"test-{sha}.json").read_bytes()) == sha, "Modified preparation evidence.")
        outcome = next(iter(result["cases"].values()))["status"]
        need(outcome in ("ready", "reproduced", "not_reproduced", "pass"), "Preparation incomplete.")
    else:
        need(phase in ("investigated", "researched", "awaiting_user"), "Independent acceptance required.")
    st["delivery"] = dict(summary=a.summary.strip(), from_phase=phase, time=now(), **version(st))
    st["phase"] = "completed"


def block(a, st):
    need(a.until.strip() and a.reason.strip() and a.owner.strip(), "Record the blocker and scene owner.")
    st["blocker"] = dict(reason=a.reason.strip(), until=a.until.strip(), owner=a.owner.strip(), resume_phase=st["phase"],
                         time=now(), **version(st))
    st["phase"] = "blocked"


def recheck(st, required=None):
    try:
        saved = st.get("candidate")
        if required and not (saved or {}).get("spec", {}).get(required):
            raise ValueError("Unverified workspace after " + required + " operation.")
        candidate.verify(saved)
        if st.get("environment"):
            try:
                candidate.verify_environment(saved["spec"], st["environment"])
            except (ValueError, OSError, KeyError) as exc:
                clear_environment(st)
                st.pop("acceptance", None)
                st.pop("active_test", None)
                st.update(phase="code_pass", environment_pending=True, environment_error=str(exc))
                return False
        return True
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        invalidate(st, str(exc))
        return False


def resume(a, st):
    if a.takeover is not None:
        previous = st.get("code_author_id") or st.get("crash_author_id")
        agent = a.takeover.strip()
        need(st["phase"] == "blocked" and previous and agent and agent != previous and (a.scope or "").strip()
             and st.get("approval", {}).get("plan_sha") == st.get("plan_sha"),
             "Author transfer requires a blocked implementation, new author and review scope.")
        st.setdefault("transfers", []).append(dict(previous=previous, agent_id=agent, scope=a.scope.strip(),
                                                  reason=st["blocker"]["reason"], time=now(), **version(st)))
        st["code_author_id"] = agent
        if st.get("crash_author_id"):
            st["crash_author_id"] = agent
    if st["phase"] == "blocked":
        need((a.scene or "").strip(), "Confirm the scene and recovery condition with --scene.")
        stopped = st.pop("blocker")
        stopped.update(resumed=now(), scene=a.scene.strip())
        st.setdefault("block_history", []).append(stopped)
        st["phase"] = stopped["resume_phase"]
    if a.takeover:
        invalidate(st, "Author transferred. Re-review the declared scope and repeat verification.")
    elif st.get("acp_code_pass"):
        recheck(st)
    elif st.get("candidate") and st.get("active_test"):
        try:
            candidate.verify(st["candidate"])
        except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
            interrupted = assignment(st, st.pop("active_test"))
            interrupted["interrupted"] = str(exc)
            st.update(phase="preparation_incomplete", invalidated=str(exc))


def progress(st):
    phase = st["phase"]
    lead = (st.get("investigations") or [{}])[-1]
    job = st.get("assignments", {}).get(st.get("active_test"))
    next_step = {
        "new": "investigate or research", "investigated": "finish or research",
        "prepared": "finish or prepare-test", "reproduced": "finish or investigate",
        "not_reproduced": "finish or investigate", "preparation_incomplete": "prepare-test or block",
        "researched": "plan-review or finish", "awaiting_user": "await explicit approval",
        "approved": "develop", "developing": "code-review", "code_pass": "test",
        "testing": "test-result" if job else "test", "tested": "accept or retest",
        "accepted": "finish", "completed": "done", "blocked": "resume",
        "revise_code": "develop or code-review", "revise_plan": "plan-review",
        "reviewing_plan": "check Bot attempt before retrying plan-review",
        "reviewing_code": "check Bot attempt before retrying code-review",
        "researching": "check ACP attempt before retrying research",
    }.get(phase, phase.removesuffix("_failed").replace("_", "-"))
    if phase == "code_pass" and (st.get("environment_pending") or (not st.get("environment") and "upm" in st.get("candidate", {}).get("spec", {}))):
        next_step = "prepare-test --mode environment"
    if job and phase != "blocked":
        next_step = "test-result"
    outcomes = {}
    last = None
    for entry in st.get("assignments", {}).values():
        if entry.get("formal") and current(st, entry) and entry.get("result") and not entry["result"].get("stale"):
            last = entry
            outcomes.update({k: v["status"] for k, v in entry["result"]["cases"].items()})
    remaining = [k for k in st.get("required_cases", []) if outcomes.get(k) != "pass"]
    if phase == "tested" and remaining:
        next_step = "retest, block or develop"
    if phase == "blocked":
        actor = st["blocker"]["owner"]
    elif job:
        actor = job.get("agent_id")
    elif phase in ("developing", "revise_code", "reviewing_code", "code_review_failed"):
        actor = st.get("code_author_id") or st.get("crash_author_id")
    elif phase in ("reviewing_plan", "revise_plan", "plan_review_failed"):
        actor = st.get("plan_author_id")
    elif phase in ("new", "investigated", "researching"):
        actor = lead.get("agent_id")
    else:
        actor = None
    return dict(task=st.get("task"), current_agent_id=actor, scope=st.get("scope"), phase=phase, outcomes=outcomes,
                blocker=st.get("blocker"), remaining=remaining, last_error=st.get("environment_error") or st.get("invalidated") or st.get("last_error"),
                lead=lead.get("lead", st.get("suggested_lead")),
                lead_id=lead.get("agent_id"), implementer_id=st.get("code_author_id", st.get("crash_author_id")),
                tester_id=(job or last or {}).get("agent_id"), active_test=st.get("active_test"),
                next_step=next_step, **version(st))
