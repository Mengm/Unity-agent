"""Versioned team policies. Actions here can only narrow the native review gates."""
import json
import re
import subprocess
from pathlib import Path

import candidate

import lifecycle as flow
from lifecycle import digest, frozen, need

ROOT = Path(__file__).resolve().parents[2]
TEAMS = ("engine", "bugfix", "crash", "performance")
LEADS = {"unity_architect", "unity_crash_engineer", "unity_performance_engineer",
         "unity_rendering_investigator"}
DESIGN = {"investigate", "research", "prepare-test", "test-result", "assist"}
DELIVERIES = {"analysis", "plan", "change", "setup_only", "observe", "environment"}
INITIAL = {"new", "investigated", "researched", "prepared", "not_reproduced",
           "reproduced", "preparation_incomplete", "researching", "research_failed"}
CODE = {"developing", "reviewing_code", "code_review_failed", "revise_code"}
VERIFICATION = {"code_pass", "testing", "tested", "accepted"}
# Each policy declares its path. The core rejects any weakening of review boundaries.
MANDATORY = {
    "analysis": ["finish"], "plan": ["plan-review", "finish"],
    "change": ["plan-review", "approve", "develop", "code-review", "test", "test-result", "accept", "finish"],
    "environment": ["prepare-test", "test-result", "finish"],
    "setup_only": ["prepare-test", "test-result", "finish"],
    "observe": ["prepare-test", "test-result", "finish"]
}


def validate(policy, team):
    need(isinstance(policy, dict) and team in TEAMS and policy.get("id") == team
         and policy.get("version") == 1, "Unsupported workflow identity or version.")
    need(set(policy) == {"id", "version", "step", "lead", "goals", "guidance", "routes", "on_failure"},
         "Unknown or missing policy field.")
    need(policy["lead"] in LEADS and isinstance(policy["step"], str)
         and policy["step"].endswith("_design"), "Invalid lead or design step.")
    need(isinstance(policy["routes"], list), "Expected route list.")
    for route in policy["routes"]:
        need(isinstance(route, dict) and set(route) == {"lead", "keywords"} and route["lead"] in LEADS and isinstance(route["keywords"], list)
             and all(isinstance(k, str) and k for k in route["keywords"]), "Invalid route.")
    failures = policy["on_failure"]
    need(isinstance(failures, dict) and set(failures) == {"fail", "blocked", "not_run", "inconclusive"}
         and set(failures.values()) <= {"assist", "investigate", "block", "test", "develop"},
         "Unexpected verification recovery path.")
    goals = policy["goals"]
    need(isinstance(goals, dict) and goals and isinstance(policy["guidance"], str)
         and policy["guidance"].strip(), "Missing goals or guidance.")
    for name, cfg in goals.items():
        need(re.fullmatch("[a-z][a-z_]*", name) and isinstance(cfg, dict)
             and set(cfg) == {"delivery", "actions", "requires", "path"}, "Invalid goal definition.")
        mode, actions, required = cfg["delivery"], cfg["actions"], cfg["requires"]
        need(mode in DELIVERIES and isinstance(actions, list) and set(actions) <= DESIGN,
             "Unknown delivery or unsafe design action.")
        need(cfg["path"] == MANDATORY[mode], "Invalid or incomplete delivery path.")
        need(isinstance(required, list) and all(isinstance(k, str) and k.strip() for k in required)
             and len(set(required)) == len(required), "Invalid evidence list.")
        if mode in {"analysis", "plan", "change"}:
            need(required and "investigate" in actions, "No evidence path to delivery.")
            need(mode == "analysis" or "research" in actions, "Missing path to plan review.")
        else:
            need(not required and {"prepare-test", "test-result"} <= set(actions),
                 "Missing preparation path.")
        need(("prepare-test" in actions) == ("test-result" in actions), "Incomplete preparation path.")
    return policy


def decode(raw, team):
    try:
        return validate(json.loads(raw), team)
    except (TypeError, KeyError, AttributeError) as exc:
        raise ValueError("Malformed workflow: " + str(exc)) from exc


def source(team):
    need(team in TEAMS, "Unknown team.")
    raw = (ROOT/f"unity-{team}-squad"/"workflow.json").read_bytes()
    return decode(raw, team), raw


def route(policy, task, lead):
    if lead:
        return lead, "explicit"
    for rule in policy["routes"]:
        for word in rule["keywords"]:
            if word.casefold() in task.casefold():
                return rule["lead"], word
    return policy["lead"], "team_default"


def create(run, st, policy, raw, goal):
    need(goal in policy["goals"], "Choose --goal from " + ", ".join(policy["goals"]))
    frozen(run/"workflow.json", raw)
    st.update(workflow=dict(id=policy["id"], version=policy["version"], sha256=digest(raw)),
              goal=goal, goal_history=[dict(goal=goal, time=flow.now(), reason=st["task"])],
              evidence=[])


def load(run, st):
    if "workflow" not in st:
        need(not any(k in st for k in ("goal", "goal_history", "evidence"))
             and not (run/"workflow.json").exists(), "Missing workflow identity.")
        return None
    raw = (run/"workflow.json").read_bytes()
    policy = decode(raw, st["team"])
    need(st["workflow"] == dict(id=st["team"], version=policy["version"], sha256=digest(raw))
         and st.get("goal") in policy["goals"] and st["goal_history"]
         and st["goal_history"][-1]["goal"] == st["goal"], "Workflow snapshot or goal mismatch.")
    return policy


def change_goal(st, policy, goal, reason):
    need(st["phase"] in INITIAL and not st.get("active_test") and not st.get("plan_sha"),
         "Change goal before review and outside an active test.")
    need(goal in policy["goals"] and goal != st["goal"] and reason.strip(),
         "Supply a different valid goal and the user's scope decision.")
    st["goal_history"].append(dict(previous=st["goal"], goal=goal, reason=reason.strip(), time=flow.now()))
    st["goal"] = goal


def record(st, policy, kinds):
    if not kinds:
        return
    allowed = set(policy["goals"][st["goal"]]["requires"])
    need(set(kinds) <= allowed, "Unknown evidence. Expected " + ", ".join(sorted(allowed)))
    item = st["investigations"][-1]
    for kind in dict.fromkeys(kinds):
        entry = dict(kind=kind, **item)
        if entry not in st["evidence"]:
            st["evidence"].append(entry)


def missing(run, st, cfg):
    available = {e["kind"]: e for e in st["evidence"]}
    gaps = []
    for kind in cfg["requires"]:
        item = available.get(kind)
        if item:
            sha = item["report_sha"]
            path = run/f"investigation-{sha}.md"
            bound = item.get("candidate_sha")
            if bound and not st.get("implementer") and bound != st.get("candidate", {}).get("sha"):
                gaps.append(kind)
                continue
            if (re.fullmatch("[0-9a-f]{64}", sha) and path.is_file()
                    and digest(path.read_bytes()) == sha):
                continue
        gaps.append(kind)
    return gaps


def describe(run, st, policy):
    phase = st["phase"]
    cfg = policy["goals"][st["goal"]]
    mode = cfg["delivery"]
    gaps = missing(run, st, cfg)
    actions = {"block", "assist", "vcs", "resume"}
    if any(not (job.get("result") or job.get("report_sha")) for job in st.get("assignments", {}).values()):
        actions.add("bind")
    if any(job["kind"] == "test" for job in st.get("assignments", {}).values()):
        actions.add("test-result")
    step, next_action = policy["step"], "investigate"
    if phase == "completed":
        step, next_action, actions = "completed", "done", set()
    elif phase == "blocked":
        step, next_action, actions = "blocked", "resume", {"resume"}
    elif st.get("active_test"):
        job = flow.assignment(st, st["active_test"])
        if job["formal"] or job.get("post_review"):
            step = "verification"
        if job.get("upm"):
            actions.add("switch-upm")
        if job["formal"]:
            actions.add("test")
        else:
            actions.add("prepare-test")
        next_action = "test-result"
    else:
        if phase in INITIAL:
            actions.add("change-goal")
            actions.update(set(cfg["actions"]) - {"test-result"})
        if mode in {"observe", "setup_only", "environment"}:
            job = st.get("assignments", {}).get(st.get("last_preparation"), {})
            outcome = (job.get("result") or {}).get("cases", {}).get(mode, {}).get("status")
            if outcome in {"ready", "reproduced", "not_reproduced", "pass"}:
                actions.add("finish")
                next_action = "finish"
            else:
                next_action = "prepare-test"
        elif mode == "analysis":
            if not gaps and phase in {"investigated", "researched", "prepared", "reproduced", "not_reproduced"}:
                actions.add("finish")
                next_action = "finish"
        else:
            actions.update({"research", "investigate"})
            if not gaps and st.get("research"):
                actions.add("plan-review")
            if phase in INITIAL:
                if not gaps:
                    next_action = "plan-review" if st.get("research") else "research"
            elif phase in {"reviewing_plan", "plan_review_failed", "revise_plan"}:
                next_action = "investigate" if gaps else "plan-review"
                if phase != "revise_plan":
                    step = "plan-review"
            elif phase == "awaiting_user":
                step = "await_approval" if mode == "change" else "plan_ready"
                next_action = "approve" if mode == "change" else "finish"
                if not gaps and st.get("acp_plan_consensus"):
                    actions.add(next_action)
            elif mode == "change" and phase == "approved":
                step, next_action = "implement", "develop"
                actions.add("develop")
            elif mode == "change" and phase in CODE | VERIFICATION:
                actions.update({"develop", "code-review"})
                step, next_action = "code-review", "code-review"
                if phase in VERIFICATION:
                    step, next_action = "verification", "test"
                    if phase != "accepted":
                        actions.add("test")
                    if phase != "testing":
                        actions.add("prepare-test")
                    progress = flow.progress(st)
                    if phase == "tested":
                        if progress["remaining"]:
                            outcomes = {progress["outcomes"].get(k, "not_run") for k in progress["remaining"]}
                            next_action = next(policy["on_failure"][outcome] for outcome in
                                               ("fail", "blocked", "inconclusive", "not_run") if outcome in outcomes)
                        else:
                            actions.add("accept")
                            next_action = "accept"
                    if phase == "accepted":
                        actions.add("finish")
                        next_action = "finish"
                    elif progress["next_step"].startswith("prepare-test"):
                        next_action = "prepare-test"
            if gaps:
                actions.difference_update({"approve", "develop", "code-review", "test", "accept", "finish"})
                next_action = "investigate"
    if mode in {"plan", "change"}:
        actions -= set(MANDATORY["change"]) - set(cfg["path"]) - {"test-result"}
    return dict(path=[policy["step"], *cfg["path"]], step=step, delivery=mode, allowed_actions=sorted(actions), missing_evidence=gaps,
                next_action=next_action, guidance=policy["guidance"])


def verify_scope(run, st, action):
    # Do not rehash large repositories for status, list, or unrelated actions.
    saved = st.get("candidate")
    if not saved or action not in {"plan-review", "finish", "approve"}:
        return
    if st["phase"] == "accepted":
        flow.require_authorized_candidate(run, st)
    elif not st.get("implementer"):
        candidate.verify(saved)
        if st.get("environment"):
            candidate.verify_environment(saved["spec"], st["environment"])


def explain(run, st, action=None):
    try:
        policy = load(run, st)
        if not policy:
            return dict(mode="legacy", next_action=flow.progress(st)["next_step"],
                        reason="No explicit goal. Existing lifecycle checks apply.")
        info = describe(run, st, policy)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        return dict(mode="read_only", allowed_actions=[], next_action="restore workflow snapshot",
                    allowed=False, reason=str(exc))
    if action:
        info.update(action=action, allowed=action in info["allowed_actions"])
        if info["allowed"]:
            try:
                verify_scope(run, st, action)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                return dict(mode="policy", goal=st["goal"], **dict(info, allowed=False,
                            reason=str(exc), next_action="check", allowed_actions=[
                                name for name in info["allowed_actions"] if name != action]))
        info["reason"] = ("Eligible for native command checks" if info["allowed"] else
                          f"{st['goal']} / {st['phase']}: next {info['next_action']}, "
                          f"missing evidence {info['missing_evidence']}")
    return dict(mode="policy", goal=st["goal"], **info)


def authorize(run, st, args):
    policy = load(run, st)
    if not policy:
        need(args.action != "change-goal" and not getattr(args, "evidence", None),
             "Explicit goal required on a new run.")
        return None
    info = describe(run, st, policy)
    need(args.action in info["allowed_actions"],
         f"{args.action} unavailable for {st['goal']} at {st['phase']}. "
         f"Next: {info['next_action']}. Missing evidence: {info['missing_evidence']}")
    if not (args.action == "finish" and st["phase"] == "accepted"):
        verify_scope(run, st, args.action)
    if args.action == "prepare-test" and info["delivery"] in {"setup_only", "observe", "environment"}:
        need((args.goal or "environment") == info["delivery"], "Preparation does not match the goal.")
    return policy
