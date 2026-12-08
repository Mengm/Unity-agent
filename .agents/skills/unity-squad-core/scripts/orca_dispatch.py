"""Orca transport for the Unity squads. All workflow decisions belong to squad.py."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import lifecycle as flow
import workflow
from runtime import atomic, codex_home, data_root


def save(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2).encode())


def load(path):
    return json.loads(flow.read(path))


def cli(*args):
    exe = os.environ.get("ORCA_CLI_COMMAND") or shutil.which("orca")
    if not exe and os.name == "nt":
        exe = Path(os.environ["LOCALAPPDATA"]) / "Programs/orca/resources/bin/orca.exe"
    if not exe:
        raise ValueError("Set ORCA_CLI_COMMAND to the Orca CLI executable.")
    host = [] if "--environment" in args or "--on" in args else ["--environment", "local"]
    proc = subprocess.run([exe, *args, *host, "--json"],
                          capture_output=True, encoding="utf-8", errors="replace", timeout=240)
    try:
        envelope = json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError((proc.stderr or proc.stdout or "Missing Orca receipt").strip())
    return envelope


def result(receipt):
    if receipt.get("ok") is not True:
        raise ValueError("Orca: " + json.dumps(receipt.get("error") or receipt.get("result"), ensure_ascii=False))
    return receipt["result"]


def retained_dispatch(receipt):
    # A failed or uncertain launch can already own a supervised worker.
    entry = receipt.get("result")
    if isinstance(entry, dict) and all(entry.get(k) for k in ("dispatchId", "taskId", "runId")):
        return entry
    return None


def mutation(folder, args, lock, recover):
    """Serialize a single external mutation. Keep the original argv and receipt across restarts."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dispatch.lock").touch(exist_ok=True)
    record = folder / "operation.json"
    with lock(folder):
        if record.exists():
            op = load(record)
            flow.need(op["args"] == args, "This operation already has different inputs.")
            receipt = op.get("receipt", {})
            if receipt.get("ok") is True:
                return result(receipt)
            retained = retained_dispatch(receipt)
            if retained:
                return retained
            data = (receipt.get("error") or {}).get("data") or {}
            req = data.get("orchestrationRequestId")
            flow.need(recover, f"Inspect {record} and use --recover for exact recovery.")
            if req:
                args = [*args, "--retry-request", req]
            else:
                flow.need(data.get("requestSent") is False,
                          f"Outcome unconfirmed. Reconcile the original operation at {record} before continuing.")
        else:
            op = {"args": args}
        save(record, op)
        try:
            receipt = cli(*args)
        except (FileNotFoundError, PermissionError) as exc:
            receipt = {"ok": False, "error": {"message": str(exc), "data": {"requestSent": False}}}
        # Startup prompts may contain terminal contents. Persist identity, state and recovery data only.
        if isinstance(receipt.get("result"), dict):
            receipt["result"].pop("screen", None)
            if args[:2] == ["terminal", "create"]:
                receipt["result"] = {"terminal": {"handle": receipt["result"]["terminal"]["handle"]}}
        op["receipt"] = receipt
        save(record, op)
        return retained_dispatch(receipt) or result(receipt)


def role_settings(role, agent):
    if agent == "codex":
        path = codex_home() / "agents" / (role + ".toml")
        try:
            import tomllib
        except ImportError:
            try:
                import tomli as tomllib
            except ImportError as exc:
                raise ValueError("Use Python 3.11+ or install tomli for Codex role files.") from exc
        cfg = tomllib.loads(flow.read(path))
        flow.need(cfg["name"] == role, "Unexpected Codex role.")
        return cfg["developer_instructions"], cfg.get("model"), cfg.get("model_reasoning_effort")
    path = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "agents" / (role + ".md")
    # Generated Claude roles have a flat frontmatter. Keep the complete instruction body.
    parts = flow.read(path).split("---\n", 2)
    flow.need(len(parts) == 3 and not parts[0], f"Malformed role {path}")
    meta = dict(line.split(": ", 1) for line in parts[1].splitlines() if ": " in line and not line.startswith("#"))
    flow.need(meta.get("name") == role, "Unexpected Claude role.")
    return parts[2].strip(), meta.get("model"), meta.get("effort")


def choose_agent(explicit, team, role):
    path = data_root() / "orca.json"
    cfg = load(path) if path.is_file() else {}
    agent = explicit or cfg.get("roles", {}).get(role) or cfg.get("teams", {}).get(team) or "codex"
    flow.need(agent in ("codex", "claude"), "Unsupported Orca agent: " + str(agent))
    return agent


def assignment(run, st, slot):
    if slot == "takeover":
        flow.need(st["phase"] == "blocked" and (st.get("code_author_id") or st.get("crash_author_id"))
                  and st.get("approval", {}).get("plan_sha") and st["approval"]["plan_sha"] == st.get("plan_sha"),
                  "Explicit takeover requires a blocked, approved implementation with an existing author.")
        return st.get("implementer") or "unity_developer", None, {"mode": "read_only_takeover_identity"}
    flow.need(st["phase"] not in ("completed", "blocked"), "The local run is closed or blocked.")
    policy = workflow.load(run, st)
    phase = st["phase"]
    if slot == "lead":
        flow.need(phase in workflow.INITIAL and not st.get("active_test"), "Lead investigation is not active.")
        if policy:
            flow.need("investigate" in workflow.describe(run, st, policy)["allowed_actions"], "Use the goal's preparation assignment.")
        role = st["suggested_lead"]
        previous = next((i["agent_id"] for i in reversed(st.get("investigations", [])) if i["lead"] == role), None)
        return role, previous, {"mode": "investigation_only"}
    if slot == "plan":
        flow.need(phase in workflow.INITIAL | {"revise_plan", "reviewing_plan", "plan_review_failed"}
                  and not st.get("active_test"), "Plan author is not active.")
        if policy:
            flow.need(policy["goals"][st["goal"]]["delivery"] in ("change", "plan"), "This goal has no plan author.")
        author = run / "dialogue/plan/author.json"
        previous = load(author)["agent_id"] if author.exists() else next(
            (i["agent_id"] for i in reversed(st.get("investigations", [])) if i["lead"] == "unity_architect"), None)
        return "unity_architect", previous, {"mode": "design_only"}
    if slot == "develop":
        flow.need(phase in workflow.CODE and st.get("plan_sha") and st.get("approval", {}).get("plan_sha") == st["plan_sha"]
                  and st.get("implementer"), "Run the approved develop step first.")
        return st["implementer"], st.get("code_author_id") or st.get("crash_author_id"), {"mode": "approved_implementation"}
    if slot == "accept":
        flow.require_authorized_candidate(run, st)
        flow.need(phase == "tested" and st.get("acp_code_pass"), "Complete formal testing first.")
        return "unity_architect", None, {"mode": "independent_acceptance"}
    job = flow.assignment(st, slot)
    flow.need(flow.current(st, job) and not job.get("result") and not job.get("report_sha")
              and (job["kind"] != "test" or slot == st.get("active_test")), "Assignment is not active.")
    return job["role"], job.get("agent_id"), job


def saved_jobs(run):
    return sorted((load(p) for p in (run / "orca/jobs").glob("*/job.json")), key=lambda job: job.get("created", ""))


def author_session(dispatch, worktree, agent):
    shown = result(cli("orchestration", "worker-show", "--dispatch", dispatch, "--full"))
    worker = shown["worker"]
    handle = worker.get("agentTerminalHandle") or (shown.get("terminalResource") or {}).get("terminalHandle")
    canonical = handle if handle and handle.startswith("orca_session_id:") else None
    incarnation = (shown.get("dispatch") or {}).get("processIncarnation") or ""
    if not canonical and incarnation.startswith("structured:"):
        canonical = "orca_session_id:" + incarnation.split(":", 1)[1]
    pane = (shown.get("dispatch") or {}).get("assigneePaneKey") or worker.get("paneKey")
    if not pane and handle and not canonical:
        term = cli("terminal", "show", "--terminal", handle)
        if term.get("ok"):
            pane = term["result"]["terminal"].get("paneKey")
    if pane or canonical:
        rows = result(cli("agent", "list", "--worktree", worktree))["agents"]
        ids = {r["orcaSessionId"] for r in rows if r.get("orcaSessionId") and r.get("agent") == agent
               and (("orca_session_id:" + r["orcaSessionId"] == canonical) if canonical else r.get("paneKey") == pane)
               and (not worker.get("worktreeId") or r.get("worktreeId") == worker["worktreeId"])}
        if len(ids) == 1:
            return "orca_session_id:" + ids.pop(), handle
    return None, handle


def coordinator(run, worktree, lock, recover):
    base = run / "orca"
    binding = base / "coordinator.json"
    base.mkdir(exist_ok=True)
    caller = {k: os.environ[k] for k in ("ORCA_AGENT_SESSION_ID", "ORCA_TERMINAL_HANDLE", "ORCA_PANE_KEY") if os.getenv(k)}
    if binding.exists():
        owner = load(binding)
        if owner.get("caller") or caller:
            flow.need(any(caller.get(k) == value for k, value in owner.get("caller", {}).items()),
                      "Use this run's original Orca coordinator for new dispatches. External reads remain available.")
        return owner
    if caller:
        sender = []
    else:
        # Mint a separate local terminal for this external chat. Never adopt the focused pane.
        terminal = mutation(base / "terminal-create", ["terminal", "create", "--worktree", worktree,
                            "--title", "Unity " + run.name], lock, recover)
        sender = ["--from", terminal["terminal"]["handle"]]
    created = mutation(base / "run-create", ["orchestration", "run-create", "--objective",
                       load(run / "state.json")["task"] or run.name, *sender, "--full"], lock, recover)
    binding_data = {"run": created["run"]["id"], "sender": sender, "caller": caller,
                    "coordinator_handle": created["run"].get("coordinator_handle")}
    save(binding, binding_data)
    return binding_data


def start(a, run, lock):
    statefile = run / "state.json"
    base = run / "orca/jobs"
    workspace = a.root.resolve(strict=True)
    flow.need(workspace.is_dir(), "Choose the registered project workspace directory.")
    worktree = "path:" + str(workspace)
    with lock(run):
        st = load(statefile)
        import bot_bridge as bots
        bots.serial_turn(run, st)
        role, expected, scope = assignment(run, st, a.slot)
        instructions = flow.read(a.brief).strip()
        flow.need(instructions, "Supply the authorized scope and expected deliverable.")
        revision = [a.slot, a.round, st.get("goal"), len(st.get("transfers", [])), flow.version(st)]
        key = hashlib.sha256(json.dumps(revision, sort_keys=True).encode()).hexdigest()[:32]
        folder = base / key
        folder.mkdir(parents=True, exist_ok=True)
        job_file = folder / "job.json"
        old = load(job_file) if job_file.exists() else {}
        jobs = saved_jobs(run)
        # A second round may precede local report registration; use the recorded first author.
        prior = [j for j in jobs if j["slot"] == a.slot and j.get("key") != key
                 and (a.slot != "develop" or j["version"].get("plan_sha") == st.get("plan_sha"))]
        if prior and not expected and a.slot != "takeover":
            ids = {j.get("agent_id") for j in prior}
            flow.need(len(ids) == 1 and None not in ids, "Earlier dispatch needs reconciliation.")
            expected = ids.pop()
        previous = next((j for j in reversed(jobs) if expected and j.get("agent_id") == expected), None)
        if expected and not previous:
            raise ValueError("Existing author belongs to a legacy or unverified session. Continue there or use explicit takeover.")
        agent = (previous or {}).get("agent") or choose_agent(a.agent, st["team"], role)
        flow.need(not a.agent or agent == a.agent, "Continue the original author or use explicit takeover.")
        body, model, effort = role_settings(role, agent)
        spec = folder / "task.md"
        text = (f"# {role}\n\n{body}\n\n## 本次派工\n\n小队目标：{st['task']}\n工作区：{workspace}\n"
                f"阶段：{st['phase']}\n本地任务：{run}\n范围：{st.get('scope', '')}\n"
                f"派工记录：{json.dumps(scope, ensure_ascii=False)}\n版本：{json.dumps(flow.version(st))}\n\n"
                f"{instructions}\n\n遵循工作区规则及上述授权范围。调查、设计和验收只读项目文件。"
                "接管身份确认阶段只回复已就绪，等待主聊天重新派工。将结果及证据位置回报协调者，由协调者核验并登记。\n")
        if old:
            flow.need(not expected or expected in (old.get("expected"), old.get("agent_id")), "Original author changed; reconcile the prior dispatch.")
            flow.need(old["agent"] == agent and old["workspace"] == str(workspace)
                      and old["brief"] == instructions, "This slot and round already have different inputs.")
        else:
            flow.frozen(spec, text.encode())
            save(job_file, {"key": key, "created": flow.now(), "round": a.round, "expected": expected, "slot":a.slot, "role":role, "agent":agent, "workspace":str(workspace),
                            "brief":instructions, "version":flow.version(st), "spec_sha":flow.digest(spec.read_bytes())})
        flow.need(flow.digest(spec.read_bytes()) == load(job_file)["spec_sha"], "Task file changed.")
        job = load(job_file)
        if "route" not in job:
            if previous:
                job["route"] = previous.get("route", "direct")
            elif (folder/"start/operation.json").exists() or not bots.profile_path().exists():
                job["route"] = "direct"
            else:
                cfg = load(bots.profile_path())
                flow.need(role in cfg["roles"] or role in cfg["missing"], "Unrecognized deployment role.")
                placement = cfg.get("defaults", {}).get("workerPlacement", "execution-host")
                flow.need(placement in ("execution-host", "bot-direct"), "Invalid Worker placement.")
                job["route"] = "direct"
                if role in cfg["roles"]:
                    job["route"] = "bot-local" if placement == "execution-host" else "bot"
            save(job_file, job)
        if job["route"] == "direct" and bots.profile_path().exists():
            flow.need(bots.workspace(workspace) == load(bots.profile_path())["workspace"], "Wrong fixed workspace.")
        if job["route"] == "bot":
            if job.get("bot_request"):
                return job
            return bots.dispatch(run, folder, job, spec, previous, model, effort, lock)
        if job["route"] == "bot-local" and not job.get("dispatch"):
            cfg = bots.consult(run, folder, job, previous, lock)
    if job["route"] == "bot-local" and not job.get("dispatch"):
        advice = bots.wait_for_advice(cfg, job)
        with lock(run):
            job = load(job_file)
            flow.need(job["bot_request"]["token"] == advice["bot_request"]["token"], "Bot request changed.")
            job.update(advice)
            save(job_file, job)
            flow.need(job["consultation"] == "ready", "Bot blocked dispatch: " + job["bot_summary"])
            current = load(statefile)
            bots.serial_turn(run, current)
            flow.need(current == st and assignment(run, current, a.slot)[0] == role
                      and flow.digest(spec.read_bytes()) == job["spec_sha"],
                      "Stage or task changed during Bot consultation. Recheck authorization.")
            flow.need(bots.profile(role, workspace) == cfg, "Deployment changed during Bot consultation.")
    binding = coordinator(run, worktree, lock, a.recover)
    opfile = folder / "start/operation.json"
    if opfile.exists():
        args = load(opfile)["args"]
    elif previous:
        flow.need(previous["workspace"] == str(workspace), "Resume in the original workspace.")
        observed = result(cli("orchestration", "worker-show", "--dispatch", previous["dispatch"]))
        flow.need(observed.get("state") in ("succeeded", "failed", "completed"),
                  "Wait for the author's current dispatch to settle before sending another round.")
        # Orca can reopen a sleeping worker or start fresh. Only reveal the task after identity verification.
        envelope = folder / "resume.md"
        grant = folder / "authorized.json"
        flow.frozen(envelope, (f"等待协调者验证原作者身份。仅在 {grant} 存在且其中的 dispatch 等于"
                               f"本次 Orca Dispatch ID 时，读取其中的 spec 并执行。可以等候至 120 秒。"
                               "未获确认只报告无法接管，不执行项目工作。").encode())
        args = ["orchestration", "send", *binding["sender"], "--to", "dispatch:" + previous["dispatch"],
                "--subject", "Continue " + role, "--body-file", str(envelope)]
    else:
        args = ["orchestration", "worker-start", "--run", binding["run"], *binding["sender"],
                "--worktree", worktree, "--agent", agent, "--spec-file", str(spec), "--task-title", role, "--keep-open"]
        if model:
            args += ["--model", model]
            if effort:
                args += ["--effort", effort]
    launched = mutation(folder / "start", args, lock, a.recover)
    flow.need(launched.get("runId") == binding["run"] and launched.get("dispatchId") and launched.get("taskId"),
              "No matching supervised dispatch in Orca receipt.")
    with lock(run):
        job = load(job_file)
        job.update(dispatch=launched["dispatchId"], task_id=launched["taskId"], orca_run=binding["run"],
                   launch_state=launched.get("state"), blocked_reason=launched.get("blockedReason"))
        if launched.get("state") == "failed":
            job["identity_status"] = "launch_failed"
        if launched.get("delivery") == "started_fresh":
            job["identity_status"] = "takeover_required"
        save(job_file, job)
    return refresh(run, key, lock)


def refresh(run, key, lock, verified=None):
    flow.need(re.fullmatch("[0-9a-f]{32}", key), "Invalid Orca job key.")
    path = run / "orca/jobs" / key / "job.json"
    job = load(path)
    if not job.get("dispatch") or job.get("identity_status") in ("takeover_required", "launch_failed"):
        return job
    if verified:
        identity = verified
    else:
        flow.need(job.get("route") != "bot", "Verify the Bot receipt first.")
        identity, _ = author_session(job["dispatch"], "path:" + job["workspace"], job["agent"])
    if not identity:
        return job if job.get("agent_id") else dict(job, identity_status="unconfirmed")
    with lock(run):
        job = load(path)
        flow.need(job.get("agent_id", identity) == identity, "Worker session changed. Inspect before takeover.")
        st = load(run / "state.json")
        if not job.get("agent_id"):
            role, expected, _ = assignment(run, st, job["slot"])
            flow.need(role == job["role"] and flow.current(st, job["version"]) and expected in (None, identity)
                      and job.get("expected") in (None, identity),
                      "Stage or author changed after dispatch. Inspect the retained receipt.")
            if job["slot"] in st.get("assignments", {}):
                flow.bind(st, job["slot"], identity)
                save(run / "state.json", st)
            if job["slot"] == "accept":
                _, testers = flow.results(run, st)
                flow.need(identity not in testers and identity not in flow.authors(st), "Use an independent acceptance session.")
            if job["slot"] == "develop":
                st["code_author_id"] = identity
                save(run / "state.json", st)
            if job.get("expected"):
                save(path.parent / "authorized.json", {"dispatch": job["dispatch"], "spec": str(path.parent / "task.md")})
            job["agent_id"] = identity
            save(path, job)
    return job


def arguments(sub):
    p = sub.add_parser("orca-start", help="Dispatch an authorized role, or recover the same start.")
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--slot", required=True, help="lead, plan, develop, accept or a local assignment ID")
    p.add_argument("--root", required=True, type=Path, help="Registered local Orca workspace")
    p.add_argument("--brief", required=True, type=Path, help="UTF-8 scope, inputs and expected report")
    p.add_argument("--agent", choices=("codex", "claude"))
    p.add_argument("--round", default="1", help="Distinct iteration of an authorized assignment")
    p.add_argument("--recover", action="store_true")
    p = sub.add_parser("orca-read", help="Inspect an Orca job and read its worker output")
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--job", required=True)
    p = sub.add_parser("orca-feedback", help="Ask the original role Bot to check selected Worker evidence")
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--job", required=True)
    p.add_argument("--report", required=True, type=Path)
    p = sub.add_parser("orca-inbox", help="Read the local run's Orca inbox without consuming messages")
    p.add_argument("--run", required=True, type=Path)


def handle(a, run, lock):
    if a.action == "orca-start":
        return start(a, run, lock)
    if a.action == "orca-inbox":
        bot_sender = run / "orca/bot-sender/operation.json"
        if bot_sender.exists():
            handle = load(bot_sender)["receipt"]["result"]["terminal"]["handle"]
            mail = result(cli("orchestration", "check", "--terminal", handle, "--all"))
            if not (run / "orca/coordinator.json").exists():
                return mail
            return {"bot": mail, "direct": result(cli("orchestration", "inbox", "--terminal",
                    "run:" + load(run / "orca/coordinator.json")["run"], "--limit", "100"))}
        owner = load(run / "orca/coordinator.json")
        return result(cli("orchestration", "inbox", "--terminal", "run:" + owner["run"], "--limit", "100"))
    flow.need(re.fullmatch("[0-9a-f]{32}", a.job), "Invalid Orca job key.")
    folder = run / "orca/jobs" / a.job
    if a.action == "orca-feedback":
        import bot_bridge
        return bot_bridge.feedback(run, folder, a.report, lock)
    job = load(folder/"job.json")
    if job.get("route") == "bot":
        import bot_bridge
        return bot_bridge.observe(run, folder, job, lock)
    job = refresh(run, a.job, lock)
    if job.get("agent_id"):
        job["identity_status"] = "confirmed"
    if job.get("dispatch"):
        job["observation"] = result(cli("orchestration", "worker-show", "--dispatch", job["dispatch"]))
        job["output"] = result(cli("orchestration", "worker-read", "--dispatch", job["dispatch"]))
        job["execution_state"] = (job["output"].get("status") or {}).get("worker") or job["observation"].get("state")
    return job
