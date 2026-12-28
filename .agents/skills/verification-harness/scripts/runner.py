"""Plan and execute verification for either host. The caller owns state persistence."""
import json
import re
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import selector
from selector import TOOLS, expand, plan, load, fingerprint, require
from adapters.native_gate import digest, save
from adapters import executors, offline_queries
from evaluator import stat_map
from recovery import failure, record_attempt

HERE = Path(__file__).resolve().parent
HOST_FILES = ()
PROOF = Path(TOOLS["proof"]["entry"])
CLI = Path(TOOLS["cli"]["entry"])
DEFAULT = {"engine": "jnunity", "packages": "jnunity-packages", "project": "Project-T3"}
OPTIONAL_SCRIPTS = {"learning.py"}
OPTIONAL_ADAPTERS = {"offline_queries.py", "qa_render.py", "win_replay.py"}


def bound_files(cfg, spec, selection):
    resolved = set()
    pending = [p for p in HERE.glob("*.py") if p.name not in OPTIONAL_SCRIPTS]
    pending.append(HERE / "tools.json")
    pending.extend(p for p in (HERE / "adapters").glob("*.py") if p.name not in OPTIONAL_ADAPTERS)
    pending.extend(HOST_FILES)
    if selection.get("features"):
        pending.extend([selector.SKILL_DIR / "SKILL.md", selector.SKILL_DIR / "features/README.md", selector.CATALOG_PATH])
        pending.extend(Path(row["recipe"]) for row in selection["features"])
    if offline_queries.selected(cfg):
        pending.append(HERE / "adapters/offline_queries.py")
        pending.extend(offline_queries.dependencies(cfg))
    pending.extend(executors.dependencies(cfg))
    building = cfg.get("build")
    pending.extend(map(Path, cfg.get("inputs", [])))
    for entry in cfg.get("patches", {}).values():
        pending.append(Path(entry["file"]))
        if entry.get("manifest"):
            pending.append(Path(entry["manifest"]))
    if cfg["mode"] == "verify":
        bases = {}
        for rel in spec["files"]:
            name, sep, key = rel.replace("\\", "/").partition("/")
            require(sep and name in DEFAULT and ".." not in key.split("/"), "bad source path")
            if name not in bases:
                if name == "project" and cfg.get("p4"):
                    raw_base = cfg["p4"].get("root", "Project-T3")
                else:
                    raw_base = cfg.get("git", {}).get(name, {}).get("root", cfg.get("roots", {}).get(name, DEFAULT[name]))
                bases[name] = Path(raw_base).resolve(strict=True)
            base = bases[name]
            f = (base / key).resolve()
            require(f.is_relative_to(base), "unexpected source root")
            if rel in spec.get("deleted", []):
                require(not f.exists(), "deleted path returned")
            else:
                require(f.exists(), "missing source path: " + rel)
                resolved.add(str(f))
        require(cfg.get("environment") and cfg.get("candidate"), "set environment and candidate")
    else:
        require(cfg.get("inputs") or cfg.get("patches"), "replay needs immutable source evidence")
    opts = cfg.get("cli")
    if opts:
        pending.append(CLI)
        if not building:
            pending.append(Path(opts["editor"]))
    native = cfg.get("native")
    if native:
        pending.append(Path(TOOLS["utp"]["entry"]))
        if not building:
            pending.append(Path(native["editor"]))
        if native.get("red"):
            pending.append(Path(native["red"]["editor"]))
    history = cfg.get("archived_native")
    if history:
        pending.extend([PROOF, Path(TOOLS["utp"]["entry"]), Path(history["candidate"])])
        for record in map(Path, history["records"]):
            pending.extend([record, record.parent / "console.log"])
    if cfg.get("preview877525") or cfg.get("nunit"):
        pending.append(PROOF)
    if cfg.get("scene"):
        pending.append(Path(TOOLS["screen"]["entry"]))
    if cfg.get("batch"):
        pending.append(Path(TOOLS["batch"]["entry"]))
    if cfg.get("pump"):
        pending.append(HERE / "adapters/win_replay.py")
    for f in pending:
        resolved.add(str(Path(f).resolve(strict=True)))
    return sorted(resolved)


def select(cfg):
    require(cfg["mode"] in ("verify", "replay"), "choose verify or replay")
    for k in ("claims", "files", "required", "symbols", "inputs", "independent"):
        require(isinstance(cfg.get(k, []), list) and all(isinstance(x, str) and x.strip() for x in cfg.get(k, [])), k)
    spec = expand(cfg)
    p = plan(spec)
    chosen = {g["id"] for g in p["gates"]}
    adapters = {}
    if cfg.get("cli"):
        launch = cfg.get("launch")
        require(cfg["cli"].get("editor") and (launch or all(cfg["cli"].get(key) for key in ("pid", "port"))),
                "pin CLI editor, pid and port from whoami")
        adapters["identity"] = "launch" if launch else "cli"
        auto = {"lod": True, "assets": bool(cfg["cli"].get("guid")),
                "managed": cfg["cli"].get("target") == "Windows64-PUBLISH_VERSION",
                "backend": bool(cfg["cli"].get("pipeline"))}
        for k in cfg["cli"].get("checks", [k for k in auto if k in chosen and auto[k]]):
            require(k in ("assets", "managed", "lod", "backend") and k in chosen, "unselected CLI check " + k)
            # A backend snapshot is only a probe. Full graphics validation stays mandatory.
            if k in ("backend", "managed", "assets"):
                probe = k + "_probe"
                p["gates"].append(dict(id=probe, criterion="CLI 专项探针 " + k, tools=["cli"], why=[k]))
                adapters[probe] = "cli"
            else:
                adapters[k] = "cli"
    for field, key in (("native", "native"), ("archived_native", "native"), ("preview877525", "preview"),
                       ("pump", "player"), ("scene", "render"), ("batch", "delivery")):
        if cfg.get(field):
            require(key in chosen and key not in adapters, "no unique matching gate for " + field)
            require(cfg["mode"] == "replay" or field == "native", field + " is replay-only")
            adapters[key] = field
    for key in cfg.get("nunit", {}):
        require(key in ("editmode", "playmode") and key in chosen, "unselected Unity Test Framework target")
        adapters[key] = "nunit"
    adapters = executors.configure(cfg, spec, p, adapters)
    for key in offline_queries.selected(cfg):
        adapters[key] = "offline"
    if cfg["mode"] == "replay":
        require(adapters, "replay needs at least one matching adapter")
    require(set(cfg.get("independent", [])) <= {g["id"] for g in p["gates"] if cfg["mode"] == "verify" or g["id"] in adapters},
            "unknown or inactive independent check")
    p["adapters"] = adapters
    p.pop("plan_id")
    p["plan_id"] = fingerprint(p)
    return spec, p


def prepare(src):
    cfg = load(src)
    spec, p = select(cfg)
    inputs = bound_files(cfg, spec, p)
    p["watched"] = {s: digest(s) for s in inputs}
    p["scope_id"] = fingerprint(p)
    return cfg, spec, p


def register(task, src, folder):
    src = src.resolve(strict=True)
    old = task.get("harness", {})
    if old:
        require(old["mode"] == load(src)["mode"], "cannot change between live and replay")
    cfg, spec, p = prepare(src)
    if old:
        require(not old.get("stopped"), "cross-repository stop remains in force")
        if (old["scope_id"] == p["scope_id"] and old["spec"] == str(src)
                and old["spec_sha"] == digest(src) and old["plan_sha"] == digest(old["plan"])):
            return "unchanged " + p["scope_id"]
    checks = task["checks"]
    ids = []
    for gate in p["gates"]:
        k = gate["id"]
        if cfg["mode"] == "replay" and k not in p["adapters"]:
            continue
        key = "VH." + k
        ids.append(key)
        prev = checks.get(key, {})
        require(not prev or prev.get("vh"), "check id already in use")
        require(not prev.get("automatic") or k in p["adapters"], "do not downgrade a machine check")
        require(prev.get("state") != "replan", "pivot before refreshing " + key)
        item = dict(vh=True, criterion=("仅回放 · " if cfg["mode"] == "replay" else "") + gate["criterion"],
                    automatic=k in p["adapters"], independent=bool(prev.get("independent") or k in cfg.get("independent", [])),
                    state="pending")
        if prev.get("symptom"):
            item["symptom"] = prev["symptom"]
        checks[key] = item
    require(set(old.get("ids", [])) <= set(ids), "missing prior gates, preserve via required")
    dest = folder / "harness" / uuid4().hex[:12]
    dest.mkdir(parents=True)
    save(dest / "plan.json", p)
    task["harness"] = dict(mode=cfg["mode"], spec=str(src), spec_sha=digest(src), plan=str(dest / "plan.json"),
                           plan_sha=digest(dest / "plan.json"), scope_id=p["scope_id"], ids=ids,
                           adapters=p["adapters"], failures=old.get("failures", 0),
                           cross=bool(old.get("cross") or cfg.get("cross_repo")
                                      or len({s.split("/")[0] for s in spec["files"]}) > 1))
    return f"{cfg['mode']} {p['scope_id']} {','.join(ids)}"


def status_with_plan(task):
    h = task["harness"]
    info = {"mode": h["mode"], "plan": h["plan"], "hold": None, "machine": list(h["adapters"])}
    p = None
    try:
        require(not h.get("stopped"), "cross_repo_three_failures")
        require(digest(h["spec"]) == h["spec_sha"] and digest(h["plan"]) == h["plan_sha"], "spec/plan changed")
        p = load(h["plan"])
        info["not_replayed"] = [g["id"] for g in p["gates"] if "VH." + g["id"] not in h["ids"]]
        require(all(k in task["checks"] for k in h["ids"]), "missing check")
        # Recompute the source set and HEAD, even if no existing file changed.
        fresh = expand(load(h["spec"]))
        require(fingerprint(fresh) == p["inputs"], "change set drift")
        require(bound_files(fresh, fresh, p) == sorted(p["watched"]), "source paths changed")
        for name, sha in p["watched"].items():
            require(digest(name) == sha, "changed " + name)
        scope = task["checks"].get("VH.scope", {})
        if h["adapters"].get("scope") == "snapshot" and scope.get("state") in ("review", "passed"):
            manifests = [Path(f) for f in scope["files"] if Path(f).name == "candidate.json" and Path(f).parent.name == "vh"]
            require(len(manifests) == 1 and digest(manifests[0]) == scope["files"][str(manifests[0])], "snapshot evidence changed")
            executors.check_snapshot(manifests[0].parent.parent)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        info["hold"] = str(exc) or "invalid evidence"
    return info, p


def status(task):
    return status_with_plan(task)[0]


def gate_view(task, key):
    """Resolve one active check without emitting the task, evidence or other routes."""
    key = key.removeprefix("VH.")
    require("VH." + key in task.get("harness", {}).get("ids", ()), "Unknown or inactive gate")
    status_info, plan_data = status_with_plan(task)
    require(not status_info["hold"], status_info["hold"])
    gate = next(g for g in plan_data["gates"] if g["id"] == key)
    adapter = plan_data["adapters"].get(key)
    entries = {} if adapter else selector.selected_tools({"gates": [gate]})
    for tid, entry in entries.items():
        entry["capability"] = TOOLS[tid]["capability"]
    return dict(id="VH." + key, criterion=gate["criterion"], adapter=adapter,
                tool_entries=entries, recipes=[f["recipe"] for f in plan_data.get("features", ())
                                              if key in f["gates"]])


def external(out, script, *argv):
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), *map(str, argv)],
                          capture_output=True, encoding="utf-8", timeout=600)
    (out / "adapter.txt").write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    obj = json.loads(proc.stdout)
    expected = ("SCREEN_CLEAR",) if Path(script) == Path(TOOLS["screen"]["entry"]) else ("REPLAY_OK", "CONSISTENT")
    require(proc.returncode == 0 and obj.get("status") in expected, "adapter held: " + proc.stdout[:500])
    return obj


def adapter(cfg, key, kind, out):
    extra = []
    if kind == "offline":
        return offline_queries.run(cfg, key, out)
    if kind == "cli":
        from adapters import t3_cli
        result = t3_cli.run(cfg["cli"], key.removesuffix("_probe"), out)
    elif kind == "native":
        from adapters import native_gate
        result = native_gate.run(cfg["native"], out)
    elif kind == "archived_native":
        n = cfg[kind]
        require(n["expected"] and n["records"], "missing original test plan")
        result = external(out, PROOF, "native", TOOLS["utp"]["entry"], n["candidate"], *n["records"],
                          *[a for name in n["expected"] for a in ("--expect", name)])
    elif kind in ("nunit", "unitytest", "archivexml"):
        n = cfg["nunit"][key]
        if kind == "unitytest":
            n, extra = executors.batch(cfg, key, out)
        f = Path(n["xml"]).resolve(strict=True)
        if kind == "archivexml":
            extra = executors.archive(n, key, 0)
        else:
            receipt = Path(n["receipt"]).resolve(strict=True)
            rec = load(receipt)
            require(rec["candidate"] == cfg["candidate"] and rec["environment"] == cfg["environment"]
                    and rec["platform"].casefold() == key and rec["xml_sha256"] == digest(f)
                    and rec["exit_code"] == 0 and n["expected"], "unmatched NUnit run receipt")
            extra.extend([receipt, f])
        result = external(out, PROOF, "nunit", f, "--exit-code", "0", *[v for name in n["expected"] for v in ("--expect", name)])
    elif kind == "preview877525":
        first, second, after = map(Path, cfg[kind])
        extra = [after, *[f for d in (first, second) for f in [d / "run.log", *d.glob("*.png")]]]
        result = external(out, PROOF, kind, first, second, after)
    elif kind == "scene":
        c = cfg[kind]
        roots = list(map(Path, [c["before"], c["after"]]))
        extra = [f for d in roots for f in [d / "run_environment.json", d / "pixels.csv", *(d / "scene_artifacts").glob("*.png")]]
        result = external(out, TOOLS["screen"]["entry"], *roots, "--scene", c["scene"], "--total", c["total"])
    elif kind == "batch":
        b = cfg[kind]
        extra = [Path(b["expected"]), Path(b["observed"])]
        result = external(out, TOOLS["batch"]["entry"], "mrs", *extra)
    elif kind == "pump":
        require(cfg[kind] == "868635", "only the fixed #868635 replay fixture is supported")
        from adapters.win_replay import reproduce_and_repair
        d = out
        reproduce_and_repair(d)
        extra = [d / k for k in ("before.json", "after.json", "repair.patch", "harness.cpp", "A/WinMain.cpp", "B/WinMain.cpp")]
        a, b = load(extra[0]), load(extra[1])
        for r, source in ((a, extra[4]), (b, extra[5])):
            require(r["source"] == digest(source) and r["fixture"] == digest(extra[3]), "pump identity changed")
        require(a["source"] != b["source"] and b["patch"] == digest(extra[2]), "unchanged repair")

        def events(rows):
            checked = {}
            for r in rows["cases"]:
                row = {k: int(v) for k, v in re.findall(r"(\w+)=(-?\d+)", r["line"])}
                require(row["mode"] not in checked and r["exit"] == 1 - row["pass"], "invalid case")
                checked[row["mode"]] = row
            return checked

        old, new = events(a), events(b)
        require(7 in old and old[7]["unsafe"] > 0 and old[7]["pass"] == 0, "red did not reproduce")
        require(set(new) == set(range(19)) and all(r["pass"] == 1 and r["unsafe"] == 0 and r["late"] == 0
                                                   for r in new.values()), "Win32 pump regression")
        result = dict(reproduced=old[7], fixed=new[7], passed=len(new))
    else:
        return executors.run(cfg, kind, out)
    return result, extra


def execute(task, folder, only, *, state_out=None):
    require("harness" in task and not task.get("wait_for"), "no plan or still waiting")
    h = task["harness"]
    hold = status(task)["hold"]
    require(not hold, hold)
    cfg = load(h["spec"])
    jobs = h["adapters"]
    queue = list(dict.fromkeys(only or jobs))
    require(queue and all(k in jobs for k in queue), "no such machine gate")
    if executors.has_executors(cfg) or "redgreen" in jobs:
        # Preserve prerequisite order even for targeted retries.
        selected = set(queue)
        if "redgreen" in selected:
            selected.update(k for k, n in {"native": cfg.get("native", {}), **cfg.get("nunit", {})}.items() if n.get("red"))
        if "identity" in jobs and selected.intersection(
                {"render", "lod", "managed_probe", "assets_probe", "backend_probe", "package"}):
            selected.add("identity")
        if jobs.get("package") == "packages" and selected.intersection({"editmode", "playmode", "render", "managed", "lod"}):
            selected.add("package")
        if jobs.get("compile") == "build" and selected - {"scope"}:
            selected.add("compile")
        if jobs.get("scope") == "snapshot":
            selected.add("scope")
        queue = [k for k in jobs if k in selected]
    checks = task["checks"]
    require(all(checks["VH." + k]["state"] != "replan" for k in queue), "record pivot before retrying")
    base = Path(h["plan"]).parent / uuid4().hex[:12]
    base.mkdir()
    rows = {}
    if "redgreen" in jobs and "redgreen" not in queue and checks["VH.redgreen"]["state"] in ("passed", "review") and {"native", "editmode", "playmode"}.intersection(queue):
        checks["VH.redgreen"]["state"] = "pending"
    for k in queue:
        dest = base / k
        dest.mkdir()
        item = checks["VH." + k]
        try:
            result, extra = adapter(cfg, k, jobs[k], dest)
            if jobs[k] == "build":
                for dependent in set(jobs) - set(queue) - {"scope"}:
                    prior = checks["VH." + dependent]
                    if prior["state"] in ("passed", "review"):
                        prior["state"] = "pending"
                users = [cfg.get("native"), cfg.get("cli"), *[n for n in cfg.get("nunit", {}).values() if n.get("run")]]
                for user in filter(None, users):
                    require(Path(user["editor"]).resolve(strict=True) == Path(result["editor"]), "build target mismatch")
                    if user.get("sha256"):
                        require(user["sha256"] == result["sha256"], "build hash mismatch")
                    user["sha256"] = result["sha256"]
            if jobs[k] == "launch":
                cfg["cli"].update(pid=result["pid"], port=result["port"])
            save(dest / "reading.json", result)
            inputs = [dest / "reading.json", *[p for p in dest.rglob("*") if p.is_file()
                      and p.name in ("response.json", "adapter.txt", "console.log", "result.json", "original.json", "normalized.log")], *extra]
            files = {str(f.resolve(strict=True)): digest(f) for f in inputs}
            rows[k] = dict(state="review", path=str(dest))
            item.update(files=files, file_stats=stat_map(files), state="review", author="harness/" + jobs[k])
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, ImportError, OSError, subprocess.SubprocessError) as exc:
            rows[k] = failure(k, item, dest, exc)
            item.pop("file_stats", None)
            save(dest / "error.json", rows[k])
            if k in ("scope", "compile", "identity", "package") or jobs[k] == "unitytest" or (k == "native" and "redgreen" in queue):
                break
    end_status, end_plan = status_with_plan(task)
    drift = end_status["hold"]
    ok = not drift and len(rows) == len(queue) and all(r["state"] == "review" for r in rows.values())
    record_attempt(h, ok, queue, jobs)
    h["last"] = dict(ok=ok, attempt=str(base), results=rows, drift=drift)
    save(base / "result.json", h["last"])
    if state_out is not None:
        state_out["status"] = end_status
        state_out["plan"] = end_plan
    return f"{base} " + ",".join(f"{k}={r['state']}" for k, r in rows.items())
