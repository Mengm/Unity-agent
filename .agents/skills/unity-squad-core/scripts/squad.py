"""Unity squad dispatch checkpoints. Only the main chat can attest user approval and author identity."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

sys.dont_write_bytecode = True
import antigravity
import bot_bridge
from runtime import atomic, codex_home
import candidate
import orca_dispatch
import workflow
import lifecycle as flow
from lifecycle import need, digest, read, frozen

MODELS = {"research": ("gemini-4-carbon-high", "gemini-4-carbon-medium"),
          "plan-review": (), "code-review": ()}
CRASH = "unity_crash_engineer"
SPECIALISTS = ("unity_performance_engineer", CRASH, "unity_rendering_investigator")
TESTER = "unity_tester"
VCS = "unity_vcs_engineer"
ADVISORS = (*SPECIALISTS, "unity_architect", TESTER, VCS)
VCS_ACTIONS = ("inspect", "git-sync", "git-branch", "git-commit", "git-push",
               "mr-create", "mr-status", "p4-sync", "p4-change", "p4-shelve", "p4-submit")
TEAMS = workflow.TEAMS


def invoke(stage, *args, **options):
    if stage == "research":
        return antigravity.invoke(stage, *args, **options)
    return bot_bridge.review(stage, *args, **options)


def routing(team, task, lead):
    return workflow.route(workflow.source(team)[0], task, lead)


def dispatch(lead):
    path = codex_home()/"agents"/(lead+".toml")
    info = dict(agent_type=lead, role_file=str(path), installed=path.is_file(), backend="orca")
    if lead == VCS:
        skills = Path.home()/".agents"/"skills"
        info["skills"] = {name: str(skills/name/"SKILL.md") for name in ("bytedance-auth","bytedance-codebase")}
        info["missing_skills"] = [name for name, f in info["skills"].items() if not Path(f).is_file()]
    return info

def attempt(a, run, st, brief, **options):
    # Independent records survive a retry, a supplemental query and a process exit.
    folder = run/"acp-attempts"
    folder.mkdir(exist_ok=True)
    prior = sorted(folder.glob("[0-9]*.json"))
    number = max((int(p.stem) for p in prior if p.stem.isdigit()), default=0)+1
    path = folder/f"{number:08}.json"
    def now():
        return datetime.now(timezone.utc).isoformat()
    rec = dict(number=number, stage=a.action, model=a.model,
               transport="acp" if a.action == "research" else "orca-bot", timeout=a.timeout,
               started=now(), status="pending", plan_sha=st.get("plan_sha"),
               changes_sha=st.get("changes_sha"), input_sha=digest(brief.encode()))
    write(path, rec)
    try:
        result = invoke(a.action, a.root, brief, a.model, a.timeout, **options)
        rec.update(status="complete", conversation_id=result["conversation_id"],
                   verdict=result.get("verdict"), session_action=result.get("session_action"))
        return result
    except Exception as exc:
        rec.update(status="failed", error=str(exc), error_type=type(exc).__name__)
        raise
    finally:
        rec["finished"] = now()
        write(path, rec)

def child_status(parent, state, link):
    child = Path(link["run"])
    out = dict(link)
    try:
        data = json.loads(read(child/"state.json"))
        origin = data["parent"]
        need(Path(origin["run"]) == parent and data["team"] == link["team"], "Broken child link")
        history = data.get("investigations", [])
        out.update(phase=data["phase"], reports=len(history),
                   parent_changed=not flow.current(state, origin))
        if not history:
            out["handoff"] = "pending"
            return out
        record = history[-1]
        sha = record["report_sha"]
        need(bool(re.fullmatch("[a-f0-9]{64}",sha)), "Invalid report SHA")
        snapshot = child/f"investigation-{sha}.md"
        raw = snapshot.read_bytes()
        need(digest(raw)==sha, "Report checksum mismatch")
        body = raw.decode("utf-8-sig")
        # Legacy reports may open with a task ID. Prefer the first substantive paragraph.
        paragraphs = [p.strip() for p in re.split(r"\r?\n\s*\r?\n",body)
                      if p.strip() and not p.lstrip().startswith(("#","|","~~~"))]
        summary = next((p for p in paragraphs if len(p)>=40), next(iter(paragraphs),body.strip()))
        stale = not flow.current(data, record)
        out.update(handoff="stale" if stale or out["parent_changed"] else "ready",
                   lead=record["lead"], agent_id=record["agent_id"], assist=record.get("assist"),
                   report_sha=sha, snapshot=str(snapshot), summary=record.get("summary") or summary[:400])
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        out.update(handoff="invalid", error=str(exc))
    return out

def status(run, st):
    for item in st.get("assists", []):
        sha = item["report_sha"]
        try:
            snapshot = run/f"assist-{sha}.md"
            need(bool(re.fullmatch("[a-f0-9]{64}", sha)) and digest(snapshot.read_bytes()) == sha,
                 "Invalid assistance snapshot")
            job = st.get("assignments", {}).get(item.get("assignment_id"))
            if not job:
                item["handoff"] = "unverified"
            else:
                need(job.get("report_sha") == sha and job["kind"] == "assist", "Invalid assignment")
                item["handoff"] = "ready" if flow.current(st, job) and not job.get("stale") else "stale"
        except (OSError, ValueError):
            item["handoff"] = "invalid"
    if "children" in st:
        st["children"] = [child_status(run, st, link) for link in st["children"]]
    attempts = sorted((run/"acp-attempts").glob("[0-9]*.json"))
    if attempts:
        st["acp_attempts"] = [json.loads(read(p)) for p in attempts]
    if (run / "orca").is_dir():
        st["orca_jobs"] = orca_dispatch.saved_jobs(run)
    info = st["progress"] = flow.progress(st)
    if info["lead"]:
        st["dispatch"] = dict(dispatch(info["lead"]), agent_id=info["lead_id"])
    details = workflow.explain(run, st)
    if details["mode"] != "legacy":
        st["orchestration"] = details
        info["next_step"] = details["next_action"]
    return st

def write(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"))


@contextmanager
def lock(run):
    with (run/"dispatch.lock").open("r+b") as f:
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try: yield
        finally:
            f.seek(0)
            if os.name=="nt": msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else: fcntl.flock(f,fcntl.LOCK_UN)

def assist(a, run, st):
    # Advice stays in this run. It cannot authorize development or execute tests.
    question = a.question.strip()
    need(question, "Give the shared agent a concrete question.")
    investigations = st.get("investigations", [])
    lead = investigations[-1]["lead"] if investigations else st.get("suggested_lead")
    need(a.role != lead, "Continue the current lead directly.")
    mode = "test_design_only" if a.role == TESTER else "investigation_only"
    if a.role == VCS:
        mode = getattr(a, "operation", "inspect")
    prior = next((r["agent_id"] for r in reversed(st.get("assists", [])) if r["role"]==a.role), None)
    if a.assign:
        need(run and not a.report and not a.assignment_id and not a.summary, "Assign before registering a report.")
        agent = (a.agent_id or "").strip() or None
        need(not agent or not investigations or investigations[-1]["agent_id"] != agent,
             "Use a separate supporting agent.")
        if mode in ("git-push", "mr-create", "p4-submit", "p4-shelve") and st.get("changes_sha"):
            flow.require_authorized_candidate(run, st)
        if st.get("candidate") and st["phase"] not in ("developing", "revise_code"):
            candidate.verify(st["candidate"])
        job = flow.assign(st, "assist", a.role, mode, agent, question=question)
        write(run/"state.json", st)
        return dict(run=str(run), dispatch=dict(dispatch(a.role), previous_agent_id=prior, **job))
    if a.agent_id is None and a.report is None and not a.assignment_id:
        need(a.summary is None, "A summary requires an agent ID and a report.")
        return dict(run=str(run) if run else None, team=st.get("team"), phase=st.get("phase"), question=question,
                    dispatch=dict(dispatch(a.role), mode=mode, previous_agent_id=prior))
    need(run is not None, "Use --run to register a report in an existing task.")
    agent = (a.agent_id or "").strip()
    need(agent and a.report, "Provide both --agent-id and --report for the actual handoff.")
    need(not investigations or investigations[-1]["agent_id"]!=agent, "Use a separate supporting agent.")
    job = flow.assignment(st, a.assignment_id) if a.assignment_id else None
    if job:
        need(job["kind"] == "assist" and job["role"] == a.role and job["mode"] == mode
             and job["question"] == question and job["agent_id"] in (None, agent),
             "Report does not match the assignment.")
    raw = a.report.read_bytes()
    body = raw.decode("utf-8-sig").strip()
    need(body, "Empty assistance report.")
    summary = (a.summary or "").strip() or body[:400]
    need(len(summary)<=600, "Keep the handoff summary within 600 characters.")
    sha = digest(raw)
    snapshot = run/f"assist-{sha}.md"
    if job:
        need(job.get("report_sha", sha) == sha, "Conflicting assistance report.")
        if "report_sha" in job:
            record = next(r for r in st["assists"] if r.get("assignment_id") == a.assignment_id)
            return dict(run=str(run), team=st.get("team"), phase=st["phase"], assist=record)
        job.update(report_sha=sha, agent_id=agent, finished=flow.now())
        if flow.current(st, job) and st.get("candidate"):
            try:
                candidate.verify(st["candidate"])
            except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
                job.update(stale=True, reason=str(exc))
    frozen(snapshot, raw)
    record = dict(role=a.role, agent_id=agent, mode=mode, question=question, summary=summary,
                  report_sha=sha, snapshot=str(snapshot), assignment_id=a.assignment_id,
                  **{k: (job or {}).get(k) for k in flow.version(st)})
    history = st.setdefault("assists", [])
    if record not in history:
        history.append(record)
        if st.get("acp_code_pass") and mode in ("git-sync", "git-branch", "git-commit", "p4-sync", "p4-change", "p4-submit"):
            flow.recheck(st, "p4" if mode.startswith("p4") else "git")
        write(run/"state.json", st)
    return dict(run=str(run),team=st.get("team"),phase=st["phase"],assist=record)


def investigate(a, run, st):
    agent_id = a.agent_id.strip()
    need(agent_id, "Missing lead agent ID.")
    need(a.lead != a.assist, "Choose a different supporting specialist.")
    raw = a.report.read_bytes()
    need(raw.decode("utf-8-sig").strip(), "Empty investigation report.")
    sha = digest(raw)
    snapshot = run/f"investigation-{sha}.md"
    frozen(snapshot, raw)
    record = dict(lead=a.lead, agent_id=agent_id, assist=a.assist,
                  report_sha=sha, snapshot=str(snapshot), **flow.version(st))
    if a.summary and a.summary.strip():
        need(len(a.summary.strip()) <= 600, "Keep the handoff summary within 600 characters.")
        record["summary"] = a.summary.strip()
    history = st.setdefault("investigations", [])
    if not history or history[-1] != record:
        history.append(record)
    if st["phase"] == "new" or (st.get("workflow") and a.evidence
            and st["phase"] in workflow.INITIAL and not st.get("active_test")
            and not st.get("research")):
        st["phase"] = "investigated"


def code_folder(run, st):
    folder = run/"dialogue"/("code-"+st["plan_sha"])
    transfers = [t for t in st.get("transfers", []) if t["plan_sha"] == st["plan_sha"]]
    return folder/("transfer-" + str(len(transfers))) if transfers else folder


def develop(a, run, st):
    identity = code_folder(run, st)/"author.json"
    previous = json.loads(read(identity)) if identity.exists() else None
    crash_id = st.get("crash_author_id")
    if previous and previous["role"] == CRASH:
        crash_id = previous["agent_id"]
    if a.crash_author_id is not None:
        requested = a.crash_author_id.strip()
        need(any(r["lead"] == CRASH and r["agent_id"] == requested
                 for r in st.get("investigations", [])), "Record the crash lead's investigation first.")
        need(not crash_id or crash_id == requested, "Continue the original crash engineer.")
        need(not previous or previous == dict(role=CRASH, agent_id=requested),
             "Continue the original author session.")
        crash_id = requested
    known = st.get("code_author_id") or (previous or {}).get("agent_id") or crash_id
    requested = (a.agent_id or "").strip() or known
    need(not known or requested == known, "Continue the original author session.")
    if requested:
        st["code_author_id"] = requested
    if crash_id:
        need(requested == crash_id, "Continue the original crash engineer.")
        st["crash_author_id"] = crash_id
    st.update(phase="developing", implementer=CRASH if crash_id else "unity_developer")
    flow.clear_environment(st)
    for key in ("review_id", "acceptance", "active_test"):
        st.pop(key, None)
    st.pop("code_review", None)
    st.pop("acp_code_pass", None)


def review(a, run, st, artifact, body, sha):
    plan = a.action=="plan-review"
    folder = run/"dialogue"/"plan" if plan else code_folder(run, st)
    folder.mkdir(parents=True,exist_ok=True)
    identity=folder/"author.json"
    agent_id=a.author_id.strip()
    author=read(a.author_note).strip()
    need(agent_id and author, "Missing original author agent ID or reply.")
    role = "unity_architect" if plan else st.get("implementer", "unity_developer")
    if role == CRASH:
        need(agent_id == st["crash_author_id"], "Continue the original crash engineer.")
    if not plan and st.get("code_author_id"):
        need(st["code_author_id"] == agent_id, "Continue the original author session.")
    if identity.exists():
        need(json.loads(read(identity)) == dict(role=role, agent_id=agent_id),
             "Continue the original author session.")
    else: write(identity, dict(role=role, agent_id=agent_id))
    previous=sorted((p for p in folder.glob("[0-9]*.json") if p.stem.isdigit()),key=lambda p:int(p.stem))
    old = (st.get("reviewed_diff_sha") or (json.loads(read(previous[-1]))["artifact_sha"] if previous else None)) if not plan else None
    if not plan and old and old!=sha:
        need(a.replaces==old, "Diff changed. Declare --replaces <previous full SHA> and address previous findings.")
    elif not plan and a.replaces:
        need(False,"--replaces applies only when the diff changed.")
    idx=max((int(p.stem) for p in folder.glob("[0-9]*.json") if p.stem.isdigit()),default=0)+1
    log=folder/f"{idx:04}.json"
    rec={"stage":a.action,"round":idx,"author_id":agent_id,"author_position":a.author_position,
         "author_note":author,"artifact_sha":sha,"snapshot":str(artifact),"plan_sha":st["plan_sha"],"status":"pending"}
    if not plan:
        rec.update(replaces=a.replaces, candidate_sha=st["candidate"]["sha"], review_id=uuid4().hex)
        frozen(run/f"candidate-{rec['candidate_sha']}.json",
               json.dumps(st["candidate"], ensure_ascii=False, sort_keys=True).encode())
        st.update(review_id=rec["review_id"], code_author_id=agent_id)
    flow.clear_environment(st)
    for key in ("active_test", "acceptance", "invalidated"):
        st.pop(key, None)
    write(log,rec)
    if plan:
        st["plan_author_id"] = agent_id
        for key in ("approval","plan_review","acp_plan_consensus","changes_sha","reviewed_diff_sha","code_review","acp_code_pass","implementer","crash_author_id","review_id","code_author_id"):
            st.pop(key,None)
        st.update(phase="reviewing_plan", plan_file=str(artifact), required_cases=a.case or st.get("required_cases", []))
    else:
        st.update(phase="reviewing_code",changes_sha=sha,reviewed_diff_sha=sha)
        st.pop("code_review",None)
        st.pop("acp_code_pass",None)
    st.pop("last_error",None)
    write(run/"state.json",st)
    brief=(f"作者身份 {agent_id}；轮次 {idx}；当前版本 SHA-256 {sha}；作者立场 {a.author_position}。\n"
           +("替换的 diff SHA-256 "+old+"\n" if not plan and old and old!=sha else "")
           +"作者本轮原话：\n"+author+"\n"+body)
    if not plan:
        brief += "\n候选基线 SHA-256 " + rec["candidate_sha"]
    try:
        report=attempt(a,run,st,brief,session_file=folder/"session.json",
                       run_path=run, lock=lock, artifact_sha=sha, author_id=agent_id)
        agreed=report["verdict"]=="pass" and a.author_position=="agree"
        rec.update(status="complete",review=report,consensus=agreed)
        write(log,rec)
        write(run/(a.action+".json"),rec)
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError,KeyError) as exc:
        rec.update(status="failed",error=str(exc)); write(log,rec)
        st.update(phase=a.action.replace("-","_")+"_failed",last_error=str(exc)); write(run/"state.json",st)
        raise
    if plan:
        st.update(phase="awaiting_user" if agreed else "revise_plan",acp_plan_consensus=agreed,plan_review=report["conversation_id"])
    else:
        st.update(phase="code_pass" if agreed else "revise_code",code_review=report["conversation_id"],acp_code_pass=agreed)
    return report

def new_run(a):
    policy, raw = workflow.source(a.team)
    if a.goal is not None:
        need(a.goal in policy["goals"], "Choose --goal from " + ", ".join(policy["goals"]))
    lead, reason = workflow.route(policy, a.task, a.lead)
    state = dict(team=a.team, phase="new", task=a.task, created=flow.now(), suggested_lead=lead,
                 route_reason=reason, scope=a.scope, required_cases=a.case or [])
    if a.workspace:
        state["candidate"] = candidate.capture(candidate.load(a.workspace), source_only=True)
        if a.goal and policy["goals"][a.goal]["delivery"] == "analysis":
            state["environment"] = candidate.environment(state["candidate"]["spec"])
    parent = a.parent_run.resolve(strict=True) if a.parent_run else None
    if bot_bridge.profile_path().exists() and a.base.resolve() == (codex_home()/"unity-engine-squad/runs").resolve():
        cfg = orca_dispatch.load(bot_bridge.profile_path())
        if cfg["defaults"]["taskScheduling"] == "serial":
            state["serial_workspace"] = cfg["workspace"]["id"]
    if parent:
        parent_state = json.loads(read(parent/"state.json"))
        workflow.load(parent, parent_state)
        if parent_state.get("serial_workspace"):
            state["serial_workspace"] = parent_state["serial_workspace"]
            state["serial_parent"] = parent_state.get("serial_parent", str(parent))
        need(parent_state["phase"] not in ("blocked", "completed"), "Parent task is not active.")
        state["parent"] = dict(run=str(parent), team=parent_state.get("team"), reason=a.independent.strip(),
                               **flow.version(parent_state))
    a.base.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="task-", dir=a.base)).resolve()
    (run/"dispatch.lock").write_bytes(b"0")
    if a.goal is not None:
        workflow.create(run, state, policy, raw, a.goal)
    write(run/"state.json", state)
    if parent:
        parent_state.setdefault("children", []).append(dict(run=str(run), team=a.team, reason=a.independent.strip()))
        write(parent/"state.json", parent_state)
    result = dict(state, run=str(run), dispatch=dispatch(lead))
    if a.goal is not None:
        result["orchestration"] = workflow.explain(run, state)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    orca_dispatch.arguments(sub)
    new=sub.add_parser("new")
    new.add_argument("--workspace", type=Path)
    new.add_argument("--scope", default="")
    new.add_argument("--case", action="append")
    new.add_argument("--team", choices=TEAMS, default="engine")
    new.add_argument("--goal", help="Delivery goal defined by the selected team's workflow.json. Omit for legacy mode.")
    new.add_argument("--task", default="", help="Short symptom or goal used for routing")
    new.add_argument("--lead", choices=(*SPECIALISTS, "unity_architect"), help="Override routing")
    new.add_argument("--parent-run", type=Path, help="Link an independent task to the originating squad run.")
    new.add_argument("--independent", metavar="REASON", help="Why this needs separate tracking, repair and acceptance")
    new.add_argument("--base",type=Path,default=Path(os.getenv("CODEX_HOME") or Path.home()/".codex")/"unity-engine-squad/runs")
    vcs=sub.add_parser("vcs",help="Request a version-control agent, standalone or on an existing run. No VCS commands executed.")
    vcs.set_defaults(role=VCS)
    vcs.add_argument("--run",type=Path,help="Existing squad task. Omit for standalone dispatch.")
    vcs.add_argument("--operation",choices=VCS_ACTIONS,default="inspect",help="Requested scope, not write authorization")
    vcs.add_argument("--task",dest="question",required=True,help="Repository or client, target and requested action")
    vcs.add_argument("--agent-id")
    vcs.add_argument("--report",type=Path)
    vcs.add_argument("--summary")
    vcs.add_argument("--assign", action="store_true")
    vcs.add_argument("--assignment-id")
    listing = sub.add_parser("list")
    listing.add_argument("--base", type=Path, default=new.get_default("base"))
    for action in ("explain","change-goal","assist","investigate","research","plan-review","approve","develop","code-review",
                   "test","status","check","handoff","block","bind","switch-upm","resume","prepare-test","test-result","accept","finish"):
        p=sub.add_parser(action); p.add_argument("--run",required=True,type=Path)
        if action == "explain":
            p.add_argument("--action", dest="requested", required=True)
        if action == "change-goal":
            p.add_argument("--goal", required=True)
            p.add_argument("--reason", required=True)
        if action == "investigate":
            p.add_argument("--evidence", action="append", help="Repeat for each confirmed evidence kind in this report.")
        if action in ("code-review", "prepare-test"):
            p.add_argument("--workspace", type=Path)
        if action in ("test", "plan-review"):
            p.add_argument("--case", action="append")
        if action in ("test", "prepare-test"):
            p.add_argument("--agent-id")
            p.add_argument("--scope", required=action=="prepare-test", default="")
            if action == "test":
                p.add_argument("--mode", choices=("verification", "regression"), default="verification")
            else:
                p.add_argument("--mode", choices=("environment", "reproduction"), required=True)
                p.add_argument("--goal", choices=("setup_only", "observe"))
        if action in ("test-result", "accept"):
            p.add_argument("--agent-id", required=True)
        if action == "test-result":
            p.add_argument("--assignment-id", required=True)
            p.add_argument("--report", type=Path, required=True)
        if action in ("accept", "finish"):
            p.add_argument("--summary", required=True)
        if action == "block":
            p.add_argument("--reason", required=True)
            p.add_argument("--owner", required=True)
            p.add_argument("--until", required=True)
        if action == "resume":
            p.add_argument("--scene")
            p.add_argument("--takeover", metavar="NEW_AUTHOR_ID")
            p.add_argument("--scope", help="Scope to re-review after an explicit author transfer")
        if action in ("bind", "switch-upm"):
            p.add_argument("--assignment-id", required=True)
            p.add_argument("--agent-id", required=True)
        if action=="assist":
            p.add_argument("--assign", action="store_true")
            p.add_argument("--assignment-id")
            p.add_argument("--role", choices=ADVISORS, required=True)
            p.add_argument("--question", required=True)
            p.add_argument("--agent-id", help="Original supporting agent ID when registering the result")
            p.add_argument("--report", type=Path, help="Actual UTF-8 assistance report")
            p.add_argument("--summary", help="Conclusion and remaining gaps")
        if action=="investigate":
            p.add_argument("--lead", required=True, choices=(*SPECIALISTS, "unity_architect"))
            p.add_argument("--agent-id", required=True, help="Actual lead session ID.")
            p.add_argument("--assist", choices=SPECIALISTS)
            p.add_argument("--report", required=True, type=Path)
            p.add_argument("--summary", help="Brief conclusion and remaining gap for the parent")
        if action=="develop":
            p.add_argument("--agent-id")
            p.add_argument("--crash-author-id", help="Continue the recorded crash lead as the repair author.")
        if action in MODELS:
            p.add_argument("--root",required=True,action="append",type=Path)
            if action == "research":
                p.add_argument("--model", choices=MODELS[action], default=MODELS[action][0])
            else:
                p.set_defaults(model="bot-configured")
            p.add_argument("--timeout",type=int,default=900)
        if action in ("plan-review","code-review"):
            p.add_argument("--author-id",required=True,help="Stable author session ID returned at dispatch.")
            p.add_argument("--author-note",required=True,type=Path,help="This round's exact author reply.")
            p.add_argument("--author-position",required=True,choices=("agree","discuss"),help="Author endorses this exact snapshot, or requests discussion.")
        if action in ("research","plan-review"): p.add_argument("--brief",required=action=="research",type=Path)
        if action=="plan-review": p.add_argument("--plan",required=True,type=Path)
        if action=="approve":
            p.add_argument("--plan-sha",required=True); p.add_argument("--reply",required=True)
        if action in ("code-review","test"): p.add_argument("--changes",required=True,type=Path)
        if action=="code-review": p.add_argument("--replaces",help="Previous exact diff SHA when submitting changed bytes.")
    a=parser.parse_args()
    if a.action == "list":
        tasks = []
        for path in sorted(a.base.glob("task-*/state.json")):
            try:
                state = json.loads(read(path))
                info = flow.progress(state)
                if "workflow" in state:
                    details = workflow.explain(path.parent, state)
                    info.update(goal=state.get("goal"), step=details.get("step"), next_step=details["next_action"])
                tasks.append(dict(run=str(path.parent), **info))
            except (ValueError, OSError, KeyError, TypeError) as exc:
                tasks.append(dict(run=str(path.parent), error=str(exc)))
        return tasks
    if a.action=="vcs" and not a.run:
        if not a.assign:
            return assist(a,None,{})
        # Standalone VCS still needs durable assignment and worker receipts.
        init = argparse.Namespace(team="engine", goal=None, task=a.question, lead=None, workspace=None,
                                  parent_run=None, scope=a.question, case=None, base=new.get_default("base"))
        a.run = Path(new_run(init)["run"])
    if a.action=="new":
        if a.parent_run:
            need((a.independent or "").strip(), "For shared expertise use assist --run <run> --role <role> --question <question>. Separate tasks require --independent <reason>.")
            with lock(a.parent_run):
                return new_run(a)
        need(a.independent is None, "--independent requires --parent-run.")
        return new_run(a)
    run=a.run.resolve(strict=True); path=run/"state.json"; report=None
    if a.action in ("orca-start", "orca-read", "orca-inbox", "orca-feedback"):
        return orca_dispatch.handle(a, run, lock)
    if a.action == "explain":
        return workflow.explain(run, json.loads(read(path)), a.requested)
    if a.action in ("status", "handoff", "check"):
        st = json.loads(read(path))
        if a.action == "check":
            candidate.verify(st.get("candidate"))
            actual = candidate.verify_environment(st["candidate"]["spec"], st.get("environment"))
            return dict(run=str(run), verified=True, checked_environment_sha=actual["sha"], **flow.version(st))
        return status(run, st)
    with lock(run):
        st=json.loads(read(path))
        need(st["phase"] != "completed", "This task is completed.")
        need(st["phase"] != "blocked" or a.action == "resume", "Resume the blocked task first.")
        if a.action in ("research", "plan-review", "approve", "develop", "code-review", "test", "prepare-test", "accept"):
            bot_bridge.serial_turn(run, st)
        policy = workflow.authorize(run, st, a)
        if a.action == "change-goal":
            workflow.change_goal(st, policy, a.goal, a.reason)
            write(path, st)
            return status(run, st)
        if a.action == "switch-upm":
            result = flow.switch_upm(a, run, st)
            write(path, st)
            return result
        if a.action == "bind":
            flow.bind(st, a.assignment_id, a.agent_id)
            write(path, st)
            return flow.assignment(st, a.assignment_id)
        if a.action == "resume":
            flow.resume(a, st)
            write(path, st)
            return status(run, st)
        if a.action in ("block", "test-result", "accept", "finish", "prepare-test"):
            if a.action == "block":
                flow.block(a, st)
            elif a.action == "prepare-test":
                job = flow.begin_test(a, run, st)
            elif a.action == "test-result":
                flow.record_result(a, run, st)
            elif a.action == "accept":
                flow.accept(a, run, st)
            else:
                flow.finish(a, run, st)
            write(path, st)
            return dict(st, dispatch=dict(dispatch(TESTER), **job)) if a.action == "prepare-test" else st
        if st.get("active_test") and not flow.assignment(st, st["active_test"])["formal"]:
            need(a.action in ("assist", "vcs", "investigate"), "Record the preparation outcome first.")
        if a.action in ("assist","vcs"): return assist(a,run,st)
        if a.action=="investigate":
            if policy and a.evidence:
                need(a.lead == st["suggested_lead"], "Only the assigned lead can attest team evidence.")
            investigate(a, run, st)
            workflow.record(st, policy, a.evidence)
        elif a.action=="research":
            if st.get("plan_sha"):
                report=attempt(a,run,st,read(a.brief))
                extra = run/f"research-{uuid4().hex}.json"
                write(extra, report)
                st.setdefault("supplemental_research", []).append(str(extra))
                write(path,st)
                return dict(st,result=report)
            st.update(phase="researching")
            st.pop("last_error", None)
            st.pop("research", None)
            write(path,st)
            try: report=attempt(a,run,st,read(a.brief))
            except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as exc:
                st.update(phase="research_failed",last_error=str(exc)); write(path,st); raise
            write(run/"research.json",report)
            st.update(phase="researched",research=report["conversation_id"])
        elif a.action=="plan-review":
            need(st.get("research"),"Run real Antigravity research first.")
            raw=a.plan.read_bytes(); plan=raw.decode("utf-8-sig"); need(plan.strip(),"Empty plan.")
            if policy:
                cases = a.case or st.get("required_cases")
                need(cases and all(case.strip() for case in cases), "Declare acceptance cases for the reviewed plan.")
                plan += "\n必测项：" + json.dumps(cases, ensure_ascii=False)
            sha=digest(raw); snap=run/f"plan-{sha}.md"; frozen(snap,raw)
            st["plan_sha"]=sha
            report=review(a,run,st,snap,"方案全文：\n"+plan+"\n需求与证据：\n"+(read(a.brief) if a.brief else ""),sha)
        else:
            sha=st.get("plan_sha")
            need(sha and digest((run/f"plan-{sha}.md").read_bytes())==sha,"Missing or modified plan snapshot.")
            if a.action=="approve":
                need(st["phase"]=="awaiting_user" and st.get("acp_plan_consensus") and a.plan_sha==sha,"No reviewed plan awaiting this approval.")
                need(a.reply.strip(),"Missing user approval reply.")
                st.update(phase="approved",approval={"plan_sha":sha,"reply":a.reply.strip()})
            else:
                need(st.get("approval",{}).get("plan_sha")==sha,"Explicit user approval required for this plan.")
                if a.action=="develop":
                    develop(a, run, st)
                else:
                    raw=a.changes.read_bytes(); need(raw.strip(),"Empty scoped diff."); chash=digest(raw)
                    if a.action=="code-review":
                        need(st["phase"] in ("developing","reviewing_code","code_review_failed","revise_code","code_pass","testing","tested","accepted"),"Dispatch development first.")
                        if st.get("reviewed_diff_sha") and st["reviewed_diff_sha"]!=chash:
                            # A changed candidate invalidates the prior pass even if its submission is incomplete.
                            flow.invalidate(st, "Diff changed.")
                            write(path, st)
                        spec = candidate.load(a.workspace) if a.workspace else st.get("candidate", {}).get("spec")
                        st["candidate"] = candidate.capture(spec, a.root, source_only=True)
                        snap=run/f"diff-{chash}.patch"; frozen(snap,raw)
                        report=review(a,run,st,snap,"已批准方案：\n"+read(run/f"plan-{sha}.md")+"\n本轮完整 diff：\n"+raw.decode("utf-8-sig"),chash)
                    else:
                        need(st["phase"] in ("code_pass","testing","tested") and st.get("acp_code_pass") and chash==st.get("changes_sha"),"Test requires CodeReview Bot consensus for this exact diff.")
                        job = flow.begin_test(a, run, st)
        write(path,st)
        if a.action=="test":
            return dict(st, dispatch=dict(dispatch(TESTER), **job))
        return dict(st,result=report) if report else st

def cli():
    sys.stdout.reconfigure(encoding="utf-8")
    try: print(json.dumps(main(),ensure_ascii=False))
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as exc:
        sys.exit("Squad stopped: "+str(exc))


if __name__ == "__main__":
    cli()
