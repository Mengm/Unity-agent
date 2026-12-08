"""Plan, apply or verify a machine-local Orca deployment. Never overwrite a Bot."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".agents/skills/unity-squad-core/scripts"))
import bot_bridge as bridge
import orca_dispatch as orca
from runtime import data_root
from lifecycle import need, digest


def discover(target, workspace, worker_host, placement=None, bot_agent=None):
    need(bot_agent in (None, "codex", "antigravity", "claude"), "Invalid Bot agent.")
    catalog = orca.load(ROOT / "docs/research/orca-bot-groups.json")
    if placement:
        need(placement in ("execution-host", "bot-direct"), "Invalid Worker placement.")
        catalog["executionDefaults"]["workerPlacement"] = placement
    listing = orca.result(orca.cli("bot", "list"))
    bots = [b for b in listing["bots"] if ((b.get("server") or {}).get("on") or "local") == target]
    # Paired hosts may be offline while this machine is running independently.
    if target != "local":
        need(not listing.get("unreachable") and bots, "Incomplete inventory or no reachable Bot on this host.")
    need((target == "local") == (worker_host == "local"), "For remote Bots supply the reverse --worker-host.")
    location = bridge.workspace(workspace)
    bound, missing, sources = {}, {}, {}
    for role, entry in catalog["roles"].items():
        name = entry["name"]
        source = ROOT / ".agents/agents" / ("antigravity" if role == bridge.REVIEWER else "") / (role + ".md")
        body = source.read_text(encoding="utf-8-sig").split("---\n", 2)[2].strip()
        if role == bridge.REVIEWER:
            body += "\n正式方案和代码评审由你独立完成。不得代替用户批准，不调用 ACP。"
        else:
            body += "\n收到阶段咨询时仅在聊天内分析并回复，不派工、不使用工具。仅明确要求直派时按绑定主机与固定目录派工。调查只读，实施需当前方案批准。"
        sources[role] = body
        matches = [b for b in bots if b["name"] == name]
        need(len(matches) <= 1, "Ambiguous Bot: " + name)
        if not matches:
            missing[role] = name
            continue
        bot = matches[0]
        need(not bot.get("paused"), "Paused Bot: " + name)
        need(not bot_agent or bot["agent"] == bot_agent, f"{name} runs {bot['agent']}, expected {bot_agent}. No Bot was changed.")
        bound[role] = {k: bot[k] for k in ("id", "name", "agent")}
    need(len({b["id"] for b in bound.values()}) == len(bound), "Duplicate Bot identity.")
    profile = dict(schema=1, target=target, worker_host=worker_host, workspace=location,
                   roles=bound, missing=missing, groups=catalog["groups"], defaults=catalog["executionDefaults"],
                   definitions={k: digest(v.encode()) for k, v in sources.items()})
    if bot_agent:
        profile["bot_agent"] = bot_agent
    return profile, sources


def offer_missing(profile):
    """Ask an existing owner-side Bot for native creation cards, once per deployment."""
    import squad
    role = "unity_architect"
    need(role in profile["roles"] and profile["missing"], "No architect or no missing roles.")
    purposes = {
        "unity_developer": "实现已获用户批准的 Unity 方案，按原作者续办修订并交付差异和证据。",
        "unity_crash_engineer": "负责崩溃、卡死和 GPU Hang 调查，保留现场，仅在获批后执行专项修复。",
        bridge.REVIEWER: "独立完成 Unity 方案和实际差异的正式评审，直接回传裁决，不派 Worker，不调用 ACP，不代替用户批准。",
        "unity_tester": "四队共享测试，按授权复现、独立验证候选并回报证据。",
        "unity_vcs_engineer": "四队共享版本管理，只在明确授权范围办理 Git 和 P4 操作。",
        "unity_rendering_investigator": "按既有现场、异常帧和管线证据进行只读渲染调查。",
        "unity_performance_engineer": "对照基线和采样证据分析性能回退与优化收益。",
    }
    requests = {name: purposes[key] for key, name in profile["missing"].items()}
    agent = profile.get("bot_agent")
    identity = [profile["target"], profile["roles"][role]["id"], requests]
    if agent:
        identity.append(agent)
    fingerprint = digest(json.dumps(identity,
                                    sort_keys=True).encode())
    folder = data_root()/"bot-offers"/fingerprint
    body = ("部署请求 @@REQUEST@@。请在当前 Bot 主机核实下列名字，仅为确实缺失的本机角色逐个运行 "
            "orca bot create --offer --name <名字> --purpose <职责>，保留给所有者确认。"
            "不要直接创建，不改已有角色，不触碰项目、工作区、登录或其他设置。若此版本或本聊天不支持提议，请如实报告。"
            "最后回复各角色是否已出卡。不要重复提议。\n" + json.dumps(requests, ensure_ascii=False))
    if agent:
        body = body.replace("--offer --name", f"--offer --agent {agent} --name")
        body += (f"\n仅使用 {agent}。只核对当前主机的 Bot，配对主机同名角色不算本机角色。"
                 "不支持指定后端时停止，不得改用其他后端或其他主机。")
    return bridge.send(folder, profile, role, folder/"request", body, "handoff", squad.lock)


def probe(profile, check_id, timeout):
    """Check role replies without applying a plan or authorizing any Worker."""
    import squad
    need(check_id and check_id.strip() and timeout > 0, "Supply a non-empty --check-id and a positive timeout.")
    need(not profile["missing"], "Complete the Bot inventory before checking replies.")
    key = digest(json.dumps([profile, check_id], sort_keys=True).encode())
    folder = data_root()/"bot-probes"/key
    results = {}
    pending = {}
    for role in profile["roles"]:
        path = folder/role
        body = ("独立部署联通自检 @@REQUEST@@。仅在当前聊天直接回复下列 JSON，不使用工具、"
                "不派工、不操作项目、不审批、不发送其他消息。\n" +
                json.dumps(dict(request="@@REQUEST@@", role=role, status="ready"), ensure_ascii=False))
        try:
            pending[role] = bridge.send(folder, profile, role, path, body, "question", squad.lock)
        except (OSError, RuntimeError, ValueError) as exc:
            results[role] = dict(status="send_failed", reason=str(exc))
    deadline = time.monotonic() + timeout
    while pending:
        for role, req in list(pending.items()):
            try:
                answer = bridge.response(profile, role, req)
                if not answer:
                    continue
                identity, report = answer
                ok = report.get("role") == role and report.get("status") == "ready"
                results[role] = dict(status="ready" if ok else "invalid", chat=identity["chat"])
            except (OSError, RuntimeError, ValueError) as exc:
                results[role] = dict(status="read_failed", reason=str(exc))
            del pending[role]
        if not pending or time.monotonic() >= deadline:
            break
        time.sleep(3)
    for role in pending:
        results[role] = dict(status="pending")
    passed = all(item["status"] == "ready" for item in results.values())
    report = dict(check_id=check_id, target=profile["target"], passed=passed, results=results, folder=str(folder))
    orca.save(folder/"result.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["plan", "apply", "verify", "offer", "probe"])
    p.add_argument("--target", default="local", help="Bot host on this machine")
    p.add_argument("--worker-host", default="local", help="This machine's name on the Bot host")
    p.add_argument("--worker-placement", choices=["execution-host", "bot-direct"],
                   help="Plan only. Remote Bot direct launches may always start in ask mode.")
    p.add_argument("--bot-agent", choices=["codex", "antigravity", "claude"],
                   help="Plan only. Require this backend for every Bot, including new creation cards.")
    p.add_argument("--workspace", type=Path)
    p.add_argument("--plan", type=Path)
    p.add_argument("--check-id", help="Probe batch identifier. Repeat to collect without resending.")
    p.add_argument("--timeout", type=int, default=180, help="Probe response polling window in seconds")
    a = p.parse_args()
    if a.action == "plan":
        need(a.workspace and a.plan, "Supply --workspace and --plan.")
        expected = None
        args = (a.target, a.workspace, a.worker_host, a.worker_placement, a.bot_agent)
    else:
        need(a.action != "apply" or a.plan, "Supply the reviewed --plan.")
        expected = orca.load(a.plan or bridge.profile_path())
        need(not a.worker_placement and not a.bot_agent, "Set placement and backend when generating the plan.")
        args = (expected["target"], Path(expected["workspace"]["path"]), expected["worker_host"],
                expected["defaults"].get("workerPlacement"), expected.get("bot_agent"))
    profile, sources = discover(*args)
    if expected is not None:
        need(profile == expected, "Inventory, root or definitions changed. Regenerate and inspect the plan.")
    if a.action == "plan":
        need(a.plan.resolve() != bridge.profile_path().resolve(), "Plan must be distinct from the live profile.")
        orca.save(a.plan, profile)
    elif a.action == "probe":
        result = probe(profile, a.check_id, a.timeout)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result["passed"]:
            sys.exit(1)
        return
    elif a.action == "offer":
        print(json.dumps(offer_missing(profile), ensure_ascii=False))
        return
    elif a.action == "apply":
        need(bridge.REVIEWER in profile["roles"], "Bind CodeReview Bot first.")
        need(not profile.get("bot_agent") or not profile["missing"],
             "Complete the requested Bot inventory before replacing the active profile.")
        if bridge.profile_path().exists():
            old = orca.load(bridge.profile_path())
            if old != profile:
                orca.save(data_root() / "orca-bots.previous.json", old)
        for role, body in sources.items():
            out = data_root() / "bot-drafts" / role / (profile["definitions"][role] + ".md")
            if not out.exists():
                from runtime import atomic
                atomic(out, body.encode())
        orca.save(bridge.profile_path(), profile)
    print(json.dumps(dict(action=a.action, profile=str(bridge.profile_path()), deployment=profile,
                          plan_path=str(a.plan) if a.plan else None,
                          inventory_complete=not profile["missing"],
                          manual_checks=["native Group membership", "merge role drafts without replacing memory",
                                         "effective Full Access in new Bot and Worker sessions", "reverse pairing"]),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError) as e:
        sys.exit("Orca setup stopped: " + str(e))
