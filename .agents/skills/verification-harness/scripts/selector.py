"""Deterministic T3 change selector. Separates test execution skills from diagnostic tools."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

SKILL_DIR = Path(__file__).resolve().parents[1]
CATALOG_PATH = SKILL_DIR / "features" / "catalog.json"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def require(cond, message):
    if not cond:
        raise ValueError(message)


def atomic_write(path, text, *, fsync=False, exclusive=False):
    """Write text to path atomically. With exclusive=True, link once without overwriting."""
    path = Path(path)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(text)
            if fsync:
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if exclusive:
            try:
                os.link(temp, path)
                return True
            except FileExistsError:
                return False
        os.replace(temp, path)
        return True
    finally:
        temp.unlink(missing_ok=True)


def patch_spec(path, repo, claims, manifest=None):
    """Plan from a conventional exported Git patch. Never apply it."""
    require(repo in ("engine", "packages", "project"), "provide --repo namespace")
    raw = Path(path).read_bytes()
    paths = set()
    for line in raw.decode("utf-8-sig").splitlines():
        if not line.startswith("diff --git "):
            continue
        match = re.fullmatch(r"diff --git a/(\S+) b/(\S+)", line)
        require(match is not None, "quoted or spaced paths need explicit JSON input")
        paths.update(match.groups())
    require(paths, "no Git headers, use JSON for P4")
    spec = {"mode": "plan", "claims": claims, "patch": hashlib.sha256(raw).hexdigest()}
    if manifest:
        data = load(manifest)
        files = set(data["files"])
        require(files, "empty frozen manifest")
        if files != paths:
            spec["required"] = ["classify"]
            spec["scope_delta"] = {"manifest_only": sorted(files - paths), "patch_only": sorted(paths - files)}
        paths.update(files)
    spec["files"] = [repo + "/" + f for f in sorted(paths)]
    return spec


def _gate(tools, criterion, diagnostics="", *, show_diagnostics=False):
    return {
        "tools": tools.split(),
        "diagnostics": diagnostics.split(),
        "criterion": criterion,
        "show_diagnostics": show_diagnostics,
    }


# Each gate binds ONLY test-execution skills/runners in `tools` (or delivery tools for `delivery`).
# Diagnostic/inspection/debugging tools live in `diagnostics` and surface only on failure or explicit diagnostic claims.
GATES = {
    "tai": _gate("tai_validate", "核对 TAI 实例、编译、目标关卡、加载状态及新增错误"),
    "tai_camera": _gate("tai_camera_validate", "在同一 TAI 关卡逐书签核实位姿、工作集预热、截图及回调清理"),
    "identity": _gate("cli cli_host", "T3 CLI 核对项目、Editor 进程和实际程序"),
    "scope": _gate("scope verify", "核对授权、任务差异、基线、实际启动产物和测试范围"),
    "classify": _gate("", "有未识别变更，复核影响并补路由，不能自动放行"),
    "compile": _gate("build", "同候选 WinEditor Release 编译成功，其他目标另验证", "ci"),
    "managed": _gate("cli local_compile runner pcc", "核实目标及脚本编译，local_compile_check 仅覆盖 Windows64 PUBLISH_VERSION"),
    "lod": _gate("cli lod", "Edit Mode 下验证 LOD 采样、调度、复用及清理"),
    "native": _gate("native utp summary proof", "必测全名、重复数、进程和完成事件匹配，零用例不通过", "cdb"),
    "redgreen": _gate("native runner feature qa_test_bug", "旧版同例同断言命中目标失败，新版通过；缺对照时记录缺口"),
    "bug_repro": _gate("qa_test_bug live_test qa_env", "按 Bug 单或复现步骤在目标环境复现并验证修复后通过", "watch runtime luac gm"),
    "package": _gate("env cli cli_host", "修改包、实际解析路径、程序集与候选匹配"),
    "editmode": _gate("runner proof", "目标 EditMode 用例已执行，NUnit 结果和预定集合一致"),
    "playmode": _gate("cli gametest runner proof feature", "目标 PlayMode 或已确定的业务场景断言命中", "runtime"),
    "preview": _gate("cli runner proof", "Inspector 首帧、稳定后 GPU 绑定、销毁及边界值，需专项夹具", "rdc"),
    "binding": _gate("cli gametest qa", "按样本、阶段和纹理类别核对 GPU 绑定及回退原因", "rdc runtime"),
    "backend": _gate("cli gametest", "核对图形 API、设备、开关、验证层生效及新增错误指纹", "snapshot rdc"),
    "render": _gate("qa gmcli report screen", "同路点运行，分别核对正常图、缺失、救援、异常图", "rdc snapshot"),
    "flicker": _gate("flicker", "连续画面录屏与时间戳证据核对无闪烁异常", "rdc"),
    "ue_compare": _gate("ue_compare", "Unity 与 UE 同视角多机位画面对标核验", "rdc"),
    "shader": _gate("qa", "编译变体并确认目标材质、实际 pass 与画面正确", "shader rdc runtime"),
    "parallel": _gate("runner cli", "关闭与开启并行的路径、提交顺序、实际工作线程和输出对照", "prof runtime"),
    "lifetime": _gate("native runner", "并发、取消、重复请求、退出、回调和清理顺序，检查泄漏与挂起", "watch runtime cdb"),
    "stream": _gate("feature qa", "实际加载和卸载，切场景后核对在途引用及资源回收", "watch runtime"),
    "player": _gate("win_dlls win_gameassembly runner", "Windows Player 实际构建和进程，核对启动、关窗、重入、清理和退出码", "ci cdb watch"),
    "device": _gate("android_workflow", "真机编译部署、安装包、架构、版本与 PID 一致，目标路径命中", "adb android"),
    "lua": _gate("lua luaci", "离线 Mock、单元和相关 Bot 用例", "luac"),
    "feature": _gate("feature live_test testmate bot_cli devprobe", "在目标环境读取业务状态并验证正向与反例", "luac runtime gm"),
    "assets": _gate("export", "导出清单、包映射、资源引用或场景层与改动匹配", "artifact jnfs silk"),
    "timeline": _gate("timeline_repro timeline_test", "按精确复现步骤播放 Timeline/脚本动画并核对录屏与对照结果", "watch"),
    "level_assembly": _gate("level_assembly", "拼接关卡配置扫描与运行时块内实体核对通过", "silk"),
    "combat": _gate("combat_test skill_group_test skill_plugin_test", "战斗技能帧、技能组/插件装配释放、伤害/Buff 与双端一致", "luac gm"),
    "influence": _gate("influence_test", "Influence 静态/语义与运行时触发、生效、移除清理全通过", "luac gm"),
    "monster": _gate("monster_test", "怪物配置链、AI/技能/词缀/表现与运行时行为通过", "luac gm"),
    "mecha": _gate("mecha_test", "战甲配置、模型动作、属性成长、持久化与双端一致", "artifact runtime"),
    "weapon": _gate("weapon_test", "武器模型配置、资源闭包、挂点、变形与显隐状态机通过", "artifact runtime"),
    "baymax": _gate("baymax_test", "Baymax AI 接口静态检查与运行时回放用例通过", "luac"),
    "task_chain": _gate("qa_task fuben_test", "任务链/副本目标流程、AI 节点与实机执行通过", "luac gm"),
    "hotfix": _gate("hotfix_test", "客户端 hotfix 或服务端 runscript 热更前后独立只读验证通过", "luac"),
    "perf": _gate("capture", "工作量一致，预定预算、分位耗时、噪声范围和副作用", "prof data perf", show_diagnostics=True),
    "memory": _gate("", "同检查点、同采样方式，区分驻留、峰值与未释放", "snap vram", show_diagnostics=True),
    "incident": _gate("", "校验事故构建和证据，区分直接原因与根因", "gpm dump adp", show_diagnostics=True),
    "delivery": _gate("mr batch ticket", "真实仓、源目标、提交、工单回读，写入单独授权"),
    "docs": _gate("", "核实结论、路径、命令和数字来源"),
    "skinning": _gate("gpu", "专项测试的入口、批次、渲染器数量和基准结果", "runtime rdc"),
}

# Structured precision rules: (regex, gates, repos_or_None)
# repos restricts file-path matching to specific repo namespaces; symbol matching still applies when relevant.
RULES = [
    (r"streaminglod|streaming_lod", "lod", None),
    (r"previewtexturemanager|vtpreview|inspectorvt|gameobjectinspector", "preview", None),
    (r"astc|bc7|asyncuploadtexture|copytexture", "binding", None),
    (r"(?:^|[/_-])vkimage", "binding", ("engine", "packages")),
    (r"vulkan|/(?:vk|d3d1[12])[a-z0-9_.-]*|gfxdevice|render[.-]?pipeline|rendergraph|/rdg(?:/|$)|renderpass", "backend render", ("engine", "packages")),
    (r"\.(?:shader|compute|hlsl|cginc|shadergraph)$", "shader backend render", None),
    (r"parallelsubmit|parallelrecord|parallelpass|rendergraph|/rdg/|executerenderpass", "parallel backend render", ("engine", "packages")),
    (r"jnfs|jnfilesystem|persistentmanager|asyncunload|assetbundle|materialloadscheduling", "lifetime stream", None),
    (r"winplayer|winmain\.cpp|wm_close|playercleanup|doquit", "player lifetime", ("engine",)),
    (r"gpuskinn", "skinning backend render", ("engine", "packages")),
    (r"/(?:android|androidplayer)/|libunity\.so", "device", None),
    (r"export[_-]?scene|\.prefab$|\.unity$|/silk/|blockv2~", "assets", None),
    (r"\.lua$", "lua feature", None),
    (r"timeline|cutscene|script[_-]?anim", "timeline", ("project",)),
    (r"level[_-]?assembly|拼接关卡", "level_assembly", ("project",)),
    (r"skill_frame|combat_skill|skill_group|skill_plugin|influence_action|buff_handler", "combat", ("project",)),
    (r"influence_data|influence_test|/influence/", "influence", ("project",)),
    (r"monster_affix|monster_ai|monster_data|monster4d|/monster/", "monster", ("project",)),
    (r"/mecha/|mecha_data|tiangongyi", "mecha", ("project",)),
    (r"weapon_model|weapon_data|item_model_behave", "weapon", ("project",)),
    (r"baymax|/flowchart/", "baymax", ("project",)),
    (r"chain_task|task_chain|fuben_auto_test", "task_chain", ("project",)),
    (r"hotfix|runscript", "hotfix", ("project",)),
]

KNOWN_RULE_EXTS = (".lua", ".shader", ".hlsl", ".cginc", ".compute", ".shadergraph", ".prefab", ".unity")
EDITOR_CS = re.compile(r"/(?:game)?editor/|/editor[_-]?tools?/|editor\.cs$")
EDITMODE_TEST_CS = re.compile(r"/editmode[^/]*/|editmodetest")
PLAYMODE_TEST_CS = re.compile(r"/playmode[^/]*/|playmodetest")
GENERIC_TEST_CS = re.compile(r"/tests?/")

CLAIMS = {
    "tai": "tai",
    "tai-camera": "tai tai_camera",
    "fix": "redgreen",
    "bug": "bug_repro",
    "performance": "perf",
    "memory": "memory",
    "crash": "incident",
    "graphics": "backend render",
    "flicker": "flicker",
    "ue-compare": "ue_compare",
    "timeline": "timeline",
    "level-assembly": "level_assembly",
    "combat": "combat",
    "influence": "influence",
    "monster": "monster",
    "mecha": "mecha",
    "weapon": "weapon",
    "baymax": "baymax",
    "task": "task_chain",
    "hotfix": "hotfix",
    "android-device": "device",
    "winplayer": "player",
    "delivery": "delivery",
    "runtime": "feature",
    "parallel": "parallel backend render",
}

# Match TAI components and C# prefixes without matching Detail, Terrain or Tail.
TAI = re.compile(r"(?<![a-zA-Z0-9])[Tt][Aa][Ii](?![a-z])|(?<=[a-z0-9])(?:TAI|Tai)(?![a-z])")
TAI_VIEW = re.compile(r"scene[_-]?view[_-]?camera|scene[_-]?camera[_-]?info|bookmark|视点|书签|多视角", re.I)


def load_tools():
    catalog = Path(__file__).resolve().with_name("tools.json")
    roots = {"skills": catalog.parents[2], "workspace": Path.cwd()}
    tools = load(catalog)
    for tool in tools.values():
        root, relative = tool["entry"].split("/", 1)
        tool["entry"] = (roots[root] / relative).as_posix()
    return tools


TOOLS = load_tools()


def gate_diagnostics(gate_id):
    """Return resolved diagnostic tool hints for a gate (used on failure or explicit diagnostic claims)."""
    meta = GATES.get(gate_id)
    if not meta:
        return []
    return [dict(id=tid, name=TOOLS[tid]["name"], entry=TOOLS[tid]["entry"])
            for tid in meta["diagnostics"] if tid in TOOLS]


def selected_tools(plan_obj):
    """Return resolved entries ONLY for tools/diagnostics actually referenced by this plan."""
    ids = []
    for gate in plan_obj.get("gates", []):
        for tid in (*gate.get("tools", ()), *gate.get("diagnostics", ())):
            if tid in TOOLS and tid not in ids:
                ids.append(tid)
    return {tid: dict(name=TOOLS[tid]["name"], role=TOOLS[tid]["role"], entry=TOOLS[tid]["entry"]) for tid in ids}


def format_plan(plan_obj, *, full=False, max_why=3):
    """Prepare plan output for stdout: attach scoped tool_entries and cap repeated why lists."""
    out = dict(plan_obj)
    if not full:
        gates = []
        for gate in plan_obj.get("gates", []):
            row = dict(gate)
            why = row.get("why", [])
            if len(why) > max_why:
                row["why"] = [*why[:max_why], f"+{len(why) - max_why} more"]
            gates.append(row)
        out["gates"] = gates
    out["tool_entries"] = selected_tools(plan_obj)
    return out


def load_catalog():
    return load(CATALOG_PATH) if CATALOG_PATH.is_file() else []


def feature_map(spec, chosen):
    """Suggest user journeys from features/catalog.json without turning hints into acceptance."""
    if not CATALOG_PATH.is_file():
        from adapters.offline_queries import selected as offline_selected
        require(not offline_selected(spec) and "tai" not in chosen,
                "install full verification-harness with features/")
        return []
    signals = [*spec["files"], *spec.get("symbols", [])]
    features_dir = CATALOG_PATH.parent
    result = []
    for row in load_catalog():
        keys = set(row.get("gates", ()))
        pattern = row.get("match")
        matched = bool(pattern) and any(re.search(pattern, signal, re.I) for signal in signals)
        if matched:
            keys.update(row.get("match_gates", ()))
        active = keys.intersection(chosen)
        if not active and matched and row.get("fallback"):
            active = {"classify" if "classify" in chosen else "scope"}
        if active:
            result.append(dict(id=row["id"], gates=sorted(active),
                               recipe=(features_dir / (row["id"] + ".md")).as_posix()))
    return result


def plan(spec):
    chosen = {}

    def add(keys, reason):
        for key in keys.split():
            chosen.setdefault(key, [])
            if reason not in chosen[key]:
                chosen[key].append(reason)

    add("scope", "每次核对")
    if spec.get("cli"):
        add("identity", "T3 Unity CLI")
    paths = spec["files"]
    require(isinstance(paths, list) and paths and all(isinstance(p, str) and p for p in paths), "need change paths")
    for raw in paths:
        p = raw.replace("\\", "/").casefold()
        repo, _, rel = p.partition("/")
        if repo not in {"engine", "packages", "project"} or not rel or ".." in p.split("/"):
            add("classify", raw)
            continue
        if p.endswith((".md", ".rst")):
            add("docs", raw)
            continue
        known = False
        if repo == "engine" and p.endswith((".cpp", ".h", ".hpp", ".c", ".inl", ".mm", ".cc")):
            add("compile native", raw)
            known = True
        if repo == "packages":
            add("package", raw)
        if p.endswith(("manifest.json", "packages-lock.json")):
            add("package", raw)
            known = True
        if p.endswith((".cs.meta", ".asmdef.meta", ".asmref.meta")):
            add("managed", raw)
            known = True
        elif p.endswith((".cs", ".asmdef", ".asmref")):
            add("managed", raw)
            if repo == "engine":
                add("compile", raw)
            if PLAYMODE_TEST_CS.search(p):
                add("playmode", raw)
            elif EDITOR_CS.search(p) or EDITMODE_TEST_CS.search(p) or GENERIC_TEST_CS.search(p):
                add("editmode", raw)
            else:
                add("editmode playmode", raw)
            known = True
        for pattern, gates, repos in RULES:
            if repos is not None and repo not in repos:
                continue
            if re.search(pattern, p):
                add(gates, raw)
                if p.endswith(KNOWN_RULE_EXTS) or "blockv2~" in p:
                    known = True
        if not known:
            add("classify", raw)
    for symbol in spec.get("symbols", []):
        for pattern, gates, _ in RULES:
            if re.search(pattern, symbol, re.I):
                add(gates, "symbol=" + symbol)
    for cue in spec.get("claims", []):
        add(CLAIMS.get(cue, "classify"), "claim=" + cue)
    for gate in spec.get("required", []):
        add(gate if gate in GATES else "classify", "explicit=" + gate)
    allowed = spec.get("mode", "plan")
    require(allowed in ("plan", "review", "verify", "replay"), "unknown mode")
    if allowed != "replay":
        signals = [p for p in paths if not p.casefold().endswith((".md", ".rst"))] + list(spec.get("symbols", []))
        tai_hits = [s for s in signals if TAI.search(s)]
        for s in tai_hits:
            add("tai", s)
            if re.search(r"camera|相机", s, re.I):
                add("tai_camera", s)
        if tai_hits or "tai" in chosen:
            for s in signals:
                if TAI_VIEW.search(s):
                    add("tai_camera", s)
        if "tai_camera" in chosen:
            add("tai", "tai_camera prerequisite")
    require("p0" not in spec and "t3" not in spec, "use top-level keys instead of legacy p0/t3")
    gates = []
    from adapters.offline_queries import OPTIONS as OFFLINE_OPTIONS, selected as offline_selected, validate as validate_offline
    offline_keys = offline_selected(spec)
    if offline_keys:
        validate_offline(spec)
        for key in offline_keys:
            opt = OFFLINE_OPTIONS[key]
            gates.append(dict(id=key, tools=[opt["tool"]], why=[key], criterion=opt["criterion"]))
    for key, why in chosen.items():
        meta = GATES[key]
        ids = meta["tools"]
        require(all(t in TOOLS for t in ids), "unregistered tool")
        expected_role = "delivery" if key == "delivery" else "test"
        require(all(TOOLS[t]["role"] == expected_role for t in ids), f"non-{expected_role} tool in gate {key}")
        row = dict(id=key, tools=ids, why=why, criterion=meta["criterion"])
        if meta["show_diagnostics"] and meta["diagnostics"]:
            row["diagnostics"] = meta["diagnostics"]
        gates.append(row)
    body = dict(mode=allowed, inputs=fingerprint(spec), gates=gates, schema=1,
                scope_delta=spec.get("scope_delta", {}))
    if allowed != "replay":
        body["features"] = feature_map(spec, {gate["id"] for gate in gates})
    return dict(body, plan_id=fingerprint(body))


def git_spec(repo, root, base=None):
    """Return tracked delta, both rename paths and nonignored untracked files."""
    require(repo in ("engine", "packages"), "use project paths for P4")
    root = Path(root).resolve(strict=True)

    def git(*args):
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=60)
        require(p.returncode == 0, "git failed: " + p.stderr.decode(errors="replace")[:500])
        return p.stdout

    require(not git("rev-parse", "--show-prefix").strip(), "use repository root")
    head = git("rev-parse", "HEAD").decode().strip()
    if base:
        require(not base.startswith("-"), "invalid base")
    start = git("merge-base", base, "HEAD").decode().strip() if base else head
    paths = set()
    for raw in (git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z", start, "--"),
                git("ls-files", "--others", "--exclude-standard", "-z")):
        paths.update(x.decode("utf-8") for x in raw.split(b"\0") if x)
    removed = git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--diff-filter=D", "--name-only", "-z", start, "--")
    deleted = [repo + "/" + x.decode("utf-8") for x in removed.split(b"\0") if x and not (root / x.decode("utf-8")).exists()]
    return dict(files=[repo + "/" + x for x in sorted(paths)], deleted=deleted, head=head, base=start)


def p4_spec(root, change):
    """Read one changelist from the existing client. Never sync or open files."""
    root = Path(root).resolve(strict=True)
    require(re.fullmatch(r"default|[1-9]\d*", str(change)), "use an explicit P4 changelist")

    def query(*args):
        p = subprocess.run(["p4", "-d", str(root), "-ztag", "-Mj", *args], capture_output=True, timeout=35)
        rows = [json.loads(line) for line in p.stdout.splitlines() if line.strip()]
        require(p.returncode == 0 and rows and all("depotFile" in r for r in rows),
                "cannot resolve P4 changelist or no files open")
        return rows

    entries = {}
    opened = query("opened", "-c", str(change))
    for start in range(0, len(opened), 32):
        group = opened[start:start + 32]
        paths = {r["depotFile"]: r["path"] for r in query("where", *[r["depotFile"] for r in group])}
        for item in group:
            actual = Path(paths[item["depotFile"]]).resolve()
            key = "project/" + actual.relative_to(root).as_posix()
            entries[key] = [item["action"], item.get("haveRev"), item.get("rev"), item["depotFile"]]
    return entries


def expand(config):
    spec = dict(config)
    paths = set(spec.get("files", []))
    spec["versions"] = {}
    if "p4" in spec:
        p4 = spec["p4"]
        opened = p4_spec(p4.get("root", "Project-T3"), p4["change"])
        paths.update(opened)
        spec["versions"]["p4"] = opened
        spec["deleted"] = sorted(set(spec.get("deleted", []))
                                 | {f for f, v in opened.items() if v[0] in ("delete", "move/delete")})
    for name, entry in spec.get("git", {}).items():
        found = git_spec(name, entry["root"], entry.get("base"))
        paths.update(found.pop("files"))
        spec["deleted"] = sorted(set(spec.get("deleted", [])) | set(found.pop("deleted")))
        spec["versions"][name] = found
    for name, entry in spec.get("patches", {}).items():
        found = patch_spec(entry["file"], name, [], entry.get("manifest"))
        paths.update(found["files"])
        spec["versions"][name + "-patch"] = found["patch"]
        if found.get("scope_delta"):
            spec.setdefault("scope_delta", {})[name] = found["scope_delta"]
            spec["required"] = [*spec.get("required", []), "classify"]
    spec["files"] = sorted(paths)
    return spec


if __name__ == "__main__":
    import sys
    print(json.dumps(format_plan(plan(expand(load(sys.argv[1])))), ensure_ascii=False, indent=2))
