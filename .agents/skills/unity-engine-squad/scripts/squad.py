"""Codex dispatch checkpoints. Only the main chat can attest user approval and author identity."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

sys.dont_write_bytecode = True
from antigravity import invoke
from runtime import codex_home

MODELS = {"research": ("gemini-4-carbon-high", "gemini-4-carbon-medium"),
          "plan-review": ("gemini-4-carbon-high",),
          "code-review": ("gemini-4-carbon-high", "gemini-4-neon-xhigh")}
CRASH = "unity_crash_engineer"
SPECIALISTS = ("unity_performance_engineer", CRASH, "unity_rendering_investigator")
TESTER = "unity_tester"
VCS = "unity_vcs_engineer"
ADVISORS = (*SPECIALISTS, "unity_architect", TESTER, VCS)
VCS_ACTIONS = ("inspect", "git-sync", "git-branch", "git-commit", "git-push",
               "mr-create", "mr-status", "p4-sync", "p4-change", "p4-shelve", "p4-submit")
TEAMS = {"engine": "unity_architect", "bugfix": "unity_architect",
         "crash": CRASH, "performance": "unity_performance_engineer"}
RENDER = "unity_rendering_investigator"
VISUAL = re.compile(
    r"闪烁|闪屏|花屏|黑屏|白屏|全黑|全白|粉色|紫色材质|贴图丢失|错色|偏色|重影|破面|"
    r"渲染异常|画面异常|显示异常|首绘|首次绘制|材质异常|模型消失|像素异常|"
    r"\.rdc\b|\b(renderdoc|flicker(?:s|ing)?|black (?:screen|frame)|visual artifacts?|"
    r"rendering (?:glitch|artifact|issue)s?|z-fighting|pink materials?)\b", re.I)

def routing(team, task, lead):
    if lead:
        return lead, "explicit"
    if team == "bugfix":
        match = VISUAL.search(task)
        if match:
            return RENDER, match.group()
    return TEAMS[team], "team_default"

def dispatch(lead):
    path = codex_home()/"agents"/(lead+".toml")
    info = dict(agent_type=lead, role_file=str(path), installed=path.is_file())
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
    rec = dict(number=number, stage=a.action, model=a.model, timeout=a.timeout,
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
                   parent_changed=any(origin.get(k)!=state.get(k) for k in ("plan_sha","changes_sha")))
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
        stale = any(record.get(k)!=data.get(k) for k in ("plan_sha","changes_sha"))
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
            item["handoff"] = "stale" if any(item.get(k)!=st.get(k) for k in ("plan_sha","changes_sha")) else "ready"
        except (OSError, ValueError):
            item["handoff"] = "invalid"
    if "children" in st:
        st["children"] = [child_status(run, st, link) for link in st["children"]]
    attempts = sorted((run/"acp-attempts").glob("[0-9]*.json"))
    if attempts:
        st["acp_attempts"] = [json.loads(read(p)) for p in attempts]
    if st.get("suggested_lead"):
        st["dispatch"] = dispatch(st["suggested_lead"])
    return st

def write(path, obj):
    tmp = path.with_name(path.name+"."+uuid4().hex+".tmp")
    try:
        tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def need(ok, why):
    if not ok: raise ValueError(why)

def digest(b):
    return hashlib.sha256(b).hexdigest()

def read(p):
    return p.read_text(encoding="utf-8-sig")

def frozen(p, b):
    if p.exists():
        need(p.read_bytes()==b,"Snapshot content mismatch: "+str(p))
    else:
        with p.open("xb") as f: f.write(b)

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
    if a.agent_id is None and a.report is None:
        need(a.summary is None, "A summary requires an agent ID and a report.")
        return dict(run=str(run) if run else None, team=st.get("team"), phase=st.get("phase"), question=question,
                    dispatch=dict(dispatch(a.role), mode=mode, previous_agent_id=prior))
    need(run is not None, "Use --run to register a report in an existing task.")
    agent = (a.agent_id or "").strip()
    need(agent and a.report, "Provide both --agent-id and --report for the actual handoff.")
    need(not investigations or investigations[-1]["agent_id"]!=agent, "Use a separate supporting agent.")
    raw = a.report.read_bytes()
    body = raw.decode("utf-8-sig").strip()
    need(body, "Empty assistance report.")
    summary = (a.summary or "").strip() or body[:400]
    need(len(summary)<=600, "Keep the handoff summary within 600 characters.")
    sha = digest(raw)
    snapshot = run/f"assist-{sha}.md"
    frozen(snapshot, raw)
    record = dict(role=a.role, agent_id=agent, mode=mode, question=question, summary=summary,
                  report_sha=sha, snapshot=str(snapshot), plan_sha=st.get("plan_sha"),
                  changes_sha=st.get("changes_sha"))
    history = st.setdefault("assists", [])
    if record not in history:
        history.append(record)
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
                  report_sha=sha, snapshot=str(snapshot), plan_sha=st.get("plan_sha"),
                  changes_sha=st.get("changes_sha"))
    if a.summary and a.summary.strip():
        need(len(a.summary.strip()) <= 600, "Keep the handoff summary within 600 characters.")
        record["summary"] = a.summary.strip()
    history = st.setdefault("investigations", [])
    if not history or history[-1] != record:
        history.append(record)
    if st["phase"] == "new":
        st["phase"] = "investigated"


def develop(a, run, st):
    identity = run/"dialogue"/("code-"+st["plan_sha"])/"author.json"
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
             "Continue the original Codex author agent.")
        crash_id = requested
    if crash_id:
        st["crash_author_id"] = crash_id
    st.update(phase="developing", implementer=CRASH if crash_id else "unity_developer")
    st.pop("code_review", None)
    st.pop("acp_code_pass", None)


def review(a, run, st, artifact, body, sha):
    plan = a.action=="plan-review"
    folder = run/"dialogue"/("plan" if plan else "code-"+st["plan_sha"])
    folder.mkdir(parents=True,exist_ok=True)
    identity=folder/"author.json"
    agent_id=a.author_id.strip()
    author=read(a.author_note).strip()
    need(agent_id and author, "Missing original author agent ID or reply.")
    role = "unity_architect" if plan else st.get("implementer", "unity_developer")
    if role == CRASH:
        need(agent_id == st["crash_author_id"], "Continue the original crash engineer.")
    if identity.exists():
        need(json.loads(read(identity)) == dict(role=role, agent_id=agent_id),
             "Continue the original Codex author agent.")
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
    if not plan: rec["replaces"]=a.replaces
    write(log,rec)
    if plan:
        for key in ("approval","plan_review","acp_plan_consensus","changes_sha","reviewed_diff_sha","code_review","acp_code_pass","implementer","crash_author_id"):
            st.pop(key,None)
        st.update(phase="reviewing_plan",plan_file=str(artifact))
    else:
        st.update(phase="reviewing_code",changes_sha=sha,reviewed_diff_sha=sha)
        st.pop("code_review",None)
        st.pop("acp_code_pass",None)
    st.pop("last_error",None)
    write(run/"state.json",st)
    brief=(f"作者身份 {agent_id}；轮次 {idx}；当前版本 SHA-256 {sha}；作者立场 {a.author_position}。\n"
           +("替换的 diff SHA-256 "+old+"\n" if not plan and old and old!=sha else "")
           +"作者本轮原话：\n"+author+"\n"+body)
    try:
        report=attempt(a,run,st,brief,session_file=folder/"session.json")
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
    lead, reason = routing(a.team, a.task, a.lead)
    state = dict(team=a.team, phase="new", suggested_lead=lead, route_reason=reason)
    parent = a.parent_run.resolve(strict=True) if a.parent_run else None
    if parent:
        parent_state = json.loads(read(parent/"state.json"))
        state["parent"] = dict(run=str(parent), team=parent_state.get("team"), reason=a.independent.strip(),
                               plan_sha=parent_state.get("plan_sha"), changes_sha=parent_state.get("changes_sha"))
    a.base.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="task-", dir=a.base)).resolve()
    (run/"dispatch.lock").write_bytes(b"0")
    write(run/"state.json", state)
    if parent:
        parent_state.setdefault("children", []).append(dict(run=str(run), team=a.team, reason=a.independent.strip()))
        write(parent/"state.json", parent_state)
    return dict(state, run=str(run), dispatch=dispatch(lead))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    new=sub.add_parser("new")
    new.add_argument("--team", choices=TEAMS, default="engine")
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
    for action in ("assist","investigate","research","plan-review","approve","develop","code-review","test","status"):
        p=sub.add_parser(action); p.add_argument("--run",required=True,type=Path)
        if action=="assist":
            p.add_argument("--role", choices=ADVISORS, required=True)
            p.add_argument("--question", required=True)
            p.add_argument("--agent-id", help="Original supporting agent ID when registering the result")
            p.add_argument("--report", type=Path, help="Actual UTF-8 assistance report")
            p.add_argument("--summary", help="Conclusion and remaining gaps")
        if action=="investigate":
            p.add_argument("--lead", required=True, choices=(*SPECIALISTS, "unity_architect"))
            p.add_argument("--agent-id", required=True, help="Actual Codex lead agent ID.")
            p.add_argument("--assist", choices=SPECIALISTS)
            p.add_argument("--report", required=True, type=Path)
            p.add_argument("--summary", help="Brief conclusion and remaining gap for the parent")
        if action=="develop":
            p.add_argument("--crash-author-id", help="Continue the recorded crash lead as the repair author.")
        if action in MODELS:
            p.add_argument("--root",required=True,action="append",type=Path)
            p.add_argument("--model",choices=MODELS[action],default=MODELS[action][0])
            p.add_argument("--timeout",type=int,default=900)
        if action in ("plan-review","code-review"):
            p.add_argument("--author-id",required=True,help="Stable Codex agent ID returned at dispatch.")
            p.add_argument("--author-note",required=True,type=Path,help="This round's exact author reply.")
            p.add_argument("--author-position",required=True,choices=("agree","discuss"),help="Author endorses this exact snapshot, or requests discussion.")
        if action in ("research","plan-review"): p.add_argument("--brief",required=action=="research",type=Path)
        if action=="plan-review": p.add_argument("--plan",required=True,type=Path)
        if action=="approve":
            p.add_argument("--plan-sha",required=True); p.add_argument("--reply",required=True)
        if action in ("code-review","test"): p.add_argument("--changes",required=True,type=Path)
        if action=="code-review": p.add_argument("--replaces",help="Previous exact diff SHA when submitting changed bytes.")
    a=parser.parse_args()
    if a.action=="vcs" and not a.run:
        return assist(a,None,{})
    if a.action=="new":
        if a.parent_run:
            need((a.independent or "").strip(), "For shared expertise use assist --run <run> --role <role> --question <question>. Separate tasks require --independent <reason>.")
            with lock(a.parent_run):
                return new_run(a)
        need(a.independent is None, "--independent requires --parent-run.")
        return new_run(a)
    run=a.run.resolve(strict=True); path=run/"state.json"; report=None
    with lock(run):
        st=json.loads(read(path))
        if a.action=="status": return status(run,st)
        if a.action in ("assist","vcs"): return assist(a,run,st)
        if a.action=="investigate":
            investigate(a, run, st)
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
                        need(st["phase"] in ("developing","reviewing_code","code_review_failed","revise_code","code_pass","testing"),"Dispatch development first.")
                        if st.get("reviewed_diff_sha") and st["reviewed_diff_sha"]!=chash:
                            # A changed candidate invalidates the prior pass even if its submission is incomplete.
                            st.update(phase="revise_code",acp_code_pass=False); write(path,st)
                        snap=run/f"diff-{chash}.patch"; frozen(snap,raw)
                        report=review(a,run,st,snap,"已批准方案：\n"+read(run/f"plan-{sha}.md")+"\n本轮完整 diff：\n"+raw.decode("utf-8-sig"),chash)
                    else:
                        need(st["phase"] in ("code_pass","testing") and st.get("acp_code_pass") and chash==st.get("changes_sha"),"Test requires ACP consensus for this exact diff.")
                        st.update(phase="testing")
        write(path,st)
        if a.action=="test":
            return dict(st,dispatch=dict(dispatch(TESTER),mode="verification",changes_sha=st["changes_sha"]))
        return dict(st,result=report) if report else st

if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try: print(json.dumps(main(),ensure_ascii=False))
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as exc:
        sys.exit("Squad stopped: "+str(exc))
