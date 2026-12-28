"""Bridge the shared verify skill and T3 tools. Live actions require explicit options."""
from contextlib import contextmanager
import json
import shutil
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from adapters import t3_cli
from adapters.native_gate import digest, save
from selector import TOOLS, load, require


def tool(name):
    return Path(TOOLS[name]["entry"]).resolve(strict=True)


EXEC_KEYS = ("snapshot", "build", "packages", "launch", "allow_temp_launcher", "managed", "qa_render", "logs")


def has_executors(cfg):
    return any(cfg.get(k) for k in EXEC_KEYS)


def configure(cfg, spec, plan, jobs):
    require("p0" not in cfg and "t3" not in cfg, "use top-level keys instead of legacy p0/t3")
    for key in ("snapshot", "build", "launch", "allow_temp_launcher"):
        require(key not in cfg or type(cfg[key]) is bool, "boolean option required: " + key)
    live = cfg["mode"] == "verify"
    require(live or not any(cfg.get(k) for k in ("snapshot", "build", "launch", "packages", "managed")),
            "live operation in replay")
    selected = {g["id"] for g in plan["gates"]}

    def add(key, kind, criterion=None, tools=None):
        if criterion:
            plan["gates"].append(dict(id=key, criterion=criterion, tools=tools, why=[key]))
        else:
            require(key in selected, "unselected gate " + key)
        require(key not in jobs, "duplicate executor " + key)
        jobs[key] = kind

    if cfg.get("snapshot"):
        add("scope", "snapshot")
    if cfg.get("build"):
        add("compile", "build")
    if cfg.get("launch"):
        require(cfg.get("cli") and not cfg["cli"].get("pid") and not cfg["cli"].get("port"),
                "launch requires unbound cli.editor")
    if cfg.get("packages"):
        require(isinstance(cfg["packages"], dict), "packages must map name to folder")
        root = cfg.get("git", {}).get("packages", {}).get("root", cfg.get("roots", {}).get("packages", "jnunity-packages"))
        require(Path(root).resolve() == Path("jnunity-packages").resolve(), "wrong package root")
        for path in spec["files"]:
            if path.startswith("packages/"):
                require(any(path[9:].startswith(rel.strip("/") + "/") for rel in cfg["packages"].values()),
                        "package missing from overrides: " + path)
        add("package", "packages")
    if cfg.get("managed"):
        add("managed", "managed")
    if cfg.get("logs"):
        add("logs", "logs", "按预定日志正反断言检查本轮输出", ["verify"])
    if cfg.get("qa_render"):
        require("render" in selected and "scene" not in cfg, "qa_render requires render and unique input")
        r = cfg["qa_render"]
        require(type(r["scene"]) is int and r["scene"] > 0 and type(r["total"]) is int
                and r["total"] > 0 and type(r["quality"]) is int and r["quality"] in (1, 4), "invalid qa_render")
        if live:
            require(cfg.get("cli") and not cfg.get("launch") and r.get("capture") is True and "folder" not in r,
                    "live qa_render requires CLI and fresh QA capture")
        else:
            require(r.get("folder") and not r.get("capture"), "replay reads a qa_render folder only")
        add("render", "qa_render")
    pairs = []
    if cfg.get("native", {}).get("red"):
        pairs.append("native")
    for key, n in cfg.get("nunit", {}).items():
        if n.get("run"):
            require(live and n["filter"] and n["editor"] and n["expected"], "live NUnit config required")
            jobs[key] = "unitytest"
        elif n.get("archive"):
            require(not live and n["expected"], "archive is replay-only")
            jobs[key] = "archivexml"
        if n.get("red"):
            pairs.append(key)
    if pairs and "redgreen" in selected:
        add("redgreen", "pair")
    order = ["scope", "compile", "native", "editmode", "playmode", "redgreen", "identity", "package",
             "managed_probe", "managed", "lod", "assets_probe", "backend_probe", "render", "logs"]
    return {k: jobs[k] for k in dict.fromkeys([*order, *jobs]) if k in jobs}


def dependencies(cfg):
    yield Path(__file__)
    if cfg.get("snapshot") or cfg.get("logs"):
        yield tool("verify")
    if cfg.get("build"):
        yield tool("build")
    if cfg.get("packages"):
        yield tool("env")
        yield project() / "client/Packages/manifest.json"
        for folder in cfg["packages"].values():
            yield Path("jnunity-packages") / folder / "package.json"
    if cfg.get("launch"):
        yield project() / "UnityStart_win.bat"
        yield tool("runner")
    for n in cfg.get("nunit", {}).values():
        if n.get("run"):
            yield tool("runner")
            yield project() / "UnityStart_win.bat"
            if not cfg.get("build"):
                yield Path(n["editor"])
        for x in [n, n.get("red", {})]:
            if x.get("archive"):
                yield Path(x["xml"])
                yield Path(x["log"])
        if n.get("red") and cfg["mode"] == "verify":
            yield Path(n["red"]["xml"])
            yield Path(n["red"]["receipt"])
    if cfg.get("qa_render"):
        yield tool("report")
        if cfg["qa_render"].get("baseline"):
            yield from route_inputs(Path(cfg["qa_render"]["baseline"]))
        yield Path(__file__).with_name("qa_render.py")
        if cfg["mode"] == "verify":
            yield tool("qa_scope")
            yield tool("gmcli")
            yield tool("qa")
            yield tool("qa").parent / "references/runtime-capture-gates.md"
            yield Path(cfg["qa_render"]["scope"])
            yield Path(cfg["qa_render"]["environment"])
    if cfg.get("scene"):
        for k in ("before", "after"):
            yield from route_inputs(Path(cfg["scene"][k]))
    if cfg.get("qa_render") and cfg["mode"] == "replay":
        yield from route_inputs(Path(cfg["qa_render"]["folder"]))


def route_inputs(root):
    yield root/"run_environment.json"
    yield from (root/"scene_artifacts").glob("*.png")
    yield from (root/"navigation_failures").glob("*.png")
    for p in [root/"pixels.csv",root/"file_map.json",root/"last-status.log",root/"final-status.json"]:
        if p.exists():
            yield p


def project():
    return Path("Project-T3").resolve(strict=True)


def invoke(cmd, limit, work=None):
    p=subprocess.run(list(map(str,cmd)), cwd=work, capture_output=True,
                     encoding="utf-8", errors="replace", timeout=limit)
    return p.returncode,p.stdout,p.stderr


def verify(out,*args):
    code,text,err=invoke([sys.executable,"-B","-X","utf8",tool("verify"),"--root",out,*args,"--task","vh"],300)
    require(code==0,"verify failed: "+(err or text)[-680:])
    return json.loads(text)


def snapshot(cfg,out):
    args=[]
    for repo,info in cfg.get("git",{}).items():
        args.extend(["--repo","git:"+str(Path(info["root"]).resolve(strict=True))])
    if cfg.get("p4"):
        args.extend(["--repo","p4:"+str(Path(cfg["p4"].get("root","Project-T3")).resolve(strict=True))])
    require(args,"snapshot requires explicit git/p4 selection")
    record=verify(out,"candidate","create",*args)
    check_snapshot(out)
    return dict(snapshot=record,candidate=cfg["candidate"],environment=cfg["environment"]),[out/"vh/candidate.json"]


def check_snapshot(out):
    require(verify(out,"candidate","check").get("ok") is True,"candidate drift")


def logs(cfg,out):
    entries=cfg["logs"]
    results=[]
    files=[]
    for i,n in enumerate(entries):
        f=Path(n["file"]).resolve(strict=True)
        require(f.stat().st_size>0 and n.get("pattern"),"missing positive log assertion")
        args=[]
        for kind in ("pattern","forbid"):
            items=n.get(kind,[])
            require(isinstance(items,list) and all(isinstance(x,str) and x.strip() for x in items),"invalid log assertion")
            for pattern in items:
                args.extend(["--"+kind,pattern])
        sha=digest(f)
        result=verify(out,"assert","log","--file",f,"--check",str(i),*args)
        require(result["status"]=="PASS" and result["exit_code"]==0 and digest(f)==sha,"log drift")
        results.append(result["assertions"])
        files.append(f)
    return results,files


def powershell(key,out,params,minutes=120,work=None,expected_exit=0):
    cmd=["pwsh","-NoProfile","-NonInteractive","-File",tool(key),*params]
    code,text,err=invoke(cmd,minutes*60+60,work)
    (out/"console.log").write_text(text+"\n"+err,encoding="utf8")
    require(code==expected_exit, key+" unexpected exit "+str(code)+": "+(err or text)[-620:])
    return text


def built_editor():
    return Path("jnunity/build/WindowsEditor/x64/Release/Unity.exe").resolve()


def build(cfg,out):
    engine=Path("jnunity").resolve(strict=True)
    root=cfg.get("git",{}).get("engine",{}).get("root",cfg.get("roots",{}).get("engine","jnunity"))
    require(Path(root).resolve(strict=True)==engine and "engine" not in cfg.get("patches",{}),
            "build requires workspace engine sources")
    exe=built_editor()
    log=out/"build.log"
    text=powershell("build",out,["-Target","editor","-Workspace",out,"-EngineRepo",engine,
                                 "-Log",log,"-TimeoutMinutes","180"],180)
    require(re.search(r"(?m)^Build exit:\s*0\s*$",text) and log.stat().st_size and exe.stat().st_size,
            "missing successful build or output")
    return dict(editor=str(exe),sha256=digest(exe),candidate=cfg["candidate"]),[exe,log,Path(str(log)+".err")]


def batch(cfg,key,out,control=False):
    n=cfg["nunit"][key]
    exe=Path(n["editor"]).resolve(strict=True)
    require(exe==built_editor() and exe.is_file(),"wrong Editor for T3")
    if cfg.get("packages"):
        check_manifest(cfg)
    xml,log=out/"results.xml",out/"run.log"
    require(not any(re.search(r"\s",str(p)) for p in (xml,log,project(),n["filter"])),
            "run-test.ps1 does not quote whitespace in arguments")
    require(not n["filter"].startswith("-"),"bad test filter")
    expected_exit=2 if control else 0
    exe_st=exe.stat()
    exe_sig=(exe_st.st_size,exe_st.st_mtime_ns)
    sha=digest(exe)
    require(re.fullmatch(r"[\w.\[\],:+;()=/\\-]+",n["filter"]),"unsupported batch filter")
    require(not re.search(r'[&|<>"%^^!]',str(xml)),"unsupported batch output path")
    # The shared wrapper handles locking, process exit and timeout. The local T3
    # launcher owns all project arguments; do not forward duplicate wrapper args.
    args=f'-batchmode -runTests -testPlatform {key} -testFilter "{n["filter"]}" -testResults "{xml}"'
    with launcher(cfg,out,exe,args) as local:
        text=powershell("runner",out,["-Mode",key,"-Filter",n["filter"],"-Workspace",Path.cwd(),
            "-ProjectRoot",project(),"-Engine",local,"-Log",log,"-Results",xml],expected_exit=expected_exit)
    require(re.findall(r"Test run completed\. Exiting with code (\d+)",log.read_text(encoding="utf8",errors="replace"))==[str(expected_exit)],
            "missing Unity completion")
    after_st=exe.stat()
    same_exe=(exe_sig[0]>1024*1024 and (after_st.st_size,after_st.st_mtime_ns)==exe_sig) or digest(exe)==sha
    require(re.search(rf"(?m)^Exit:\s*{expected_exit}\s*$",text) and log.stat().st_size and same_exe,
            "incomplete batch execution")
    receipt=out/"receipt.json"
    if control:
        root,cases=xml_cases(xml)
        require(set(n["expected"])<=cases.keys(),"missing red cases")
        negative(root,cases,n["red"]["failures"])
    save(receipt,dict(candidate=cfg["candidate"],environment=cfg["environment"],platform=key,
                      xml_sha256=digest(xml),exit_code=expected_exit,editor_sha256=sha))
    return dict(n,xml=str(xml),receipt=str(receipt)),[log,exe,out/"launch.bat"]


def xml_cases(path):
    try:
        root=ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ValueError("invalid NUnit XML") from exc
    cases=list(root.iter("test-case"))
    names=[case.get("fullname") for case in cases]
    require(root.tag=="test-run" and all(names) and len(set(names))==len(cases)==int(root.attrib["total"])>0,
            "duplicate or incomplete case set")
    return root,dict(zip(names,cases))


def _archive_parsed(n,key,code):
    xml,log=Path(n["xml"]),Path(n["log"])
    root,cases=xml_cases(xml)
    require({p.get("value","").lower() for p in root.iter("property") if p.get("name")=="platform"}=={key},
            "wrong platform in archive")
    text=log.read_text(encoding="utf8",errors="replace")
    require(re.findall(r"Test run completed\. Exiting with code (\d+)",text)==[str(code)]
            and xml.name in text,"missing matching archived Unity exit")
    return root,cases,[xml,log]


def archive(n,key,code):
    return _archive_parsed(n,key,code)[2]


def negative(root,cases,signals):
    errors={name:c for name,c in cases.items() if c.get("result")=="Failed"}
    require(root.get("result","").startswith("Failed") and len(errors)==int(root.attrib["failed"])>0
            and errors.keys()==signals.keys() and all(c.get("result") in ("Passed","Failed") for c in cases.values()),
            "unexpected NUnit failures")
    for name,case in errors.items():
        signal=signals[name]
        require(isinstance(signal,str) and signal.strip() and signal in (case.findtext("failure/message") or ""),
                "wrong failure: "+name)
    return list(errors)


def pair(cfg,out):
    pairs={}
    files=[]
    for key,n in {"native":cfg.get("native",{}),**cfg.get("nunit",{})}.items():
        if not n.get("red"):
            continue
        prior=out.parent/key/"reading.json"
        record=load(prior)
        files.append(prior)
        red=n["red"]
        if key=="native":
            require(record["red"]["status"]=="FAIL" and record["candidate"]["status"]=="PASS","bad Native pair")
            pairs[key]=red["red_case"]
            continue
        green=out.parent/key/"results.xml" if n.get("run") else Path(n["xml"])
        if cfg["mode"]=="replay":
            require(red.get("archive"),"red archive required")
            r,cases,archived=_archive_parsed(red,key,2)
            files.extend(archived)
        else:
            receipt=load(red["receipt"])
            require(receipt["environment"]==cfg["environment"] and receipt["platform"].lower()==key
                    and receipt["candidate"] and receipt["candidate"]!=cfg["candidate"]
                    and receipt["xml_sha256"]==digest(red["xml"]) and receipt["exit_code"]==2,
                    "red receipt mismatch")
            files.append(Path(red["receipt"]))
            r,cases=xml_cases(red["xml"])
        _,passed=xml_cases(green)
        require(record["status"]=="REPLAY_OK" and cases.keys()<=passed.keys()
                and all(passed[k].get("result")=="Passed" for k in cases),"unpaired NUnit failures")
        pairs[key]=negative(r,cases,red["failures"])
        files.extend([green,Path(red["xml"])])
    require(pairs,"missing red control")
    return pairs,files



def overrides(cfg):
    root=Path("jnunity-packages").resolve(strict=True)
    require(root==Path.cwd().parent/"jnunity-packages","wrong package junction")
    result={}
    for name,rel in cfg["packages"].items():
        folder=(root/rel).resolve(strict=True)
        require(folder.is_relative_to(root) and folder!=root and re.fullmatch(r"[\w.-]+",name)
                and not any(c in rel for c in ";=$") and load(folder/"package.json")["name"]==name,
                "invalid local package "+name)
        result[name]=folder
    require(result,"empty package list")
    return result


def free():
    require(not (project()/"client/Temp/UnityLockfile").exists(),"Project busy")


def manifest(cfg,folder,restore=False):
    """Use a per-operation backup, never overwrite a later user edit."""
    require(cfg["mode"]=="verify","cannot prepare replay")
    free()
    target=project()/"client/Packages/manifest.json"
    receipt=folder/"manifest.json"
    if restore:
        info=load(receipt)
        require(info["path"]==str(target) and info["after"]==digest(target)
                and info["before"]==digest(folder/"original.json"),"manifest or backup changed")
    else:
        folder.mkdir(parents=True,exist_ok=False)
        pkgs=overrides(cfg)
        expected=load(target)
        for name,d in pkgs.items():
            require(name in expected["dependencies"],"missing manifest dependency "+name)
            expected["dependencies"][name]="file:"+d.as_posix()
        (folder/"original.json").write_bytes(target.read_bytes())
        source=digest(target)
    code,_,err=invoke(["p4","-d",project(),"edit",target],60)
    require(code==0,"p4 edit failed "+err)
    if restore:
        target.write_bytes((folder/"original.json").read_bytes())
        require(digest(target)==info["before"],"restore failed")
        return dict(restored=str(target))
    require(source==digest(target),"manifest changed during preparation")
    params=["-Action","manifest","-Workspace",folder,"-ProjectRoot",project(),"-PackagesRepo",
            Path("jnunity-packages").resolve(),"-Overrides",
            ";".join(k+"="+d.relative_to(Path("jnunity-packages").resolve()).as_posix() for k,d in pkgs.items())]
    try:
        powershell("env",folder,params,3,project())
        require(load(target)==expected,"unexpected manifest edits")
    finally:
        save(receipt,dict(path=str(target),before=source,after=digest(target)))
    return load(receipt)


def check_manifest(cfg):
    deps=load(project()/"client/Packages/manifest.json")["dependencies"]
    require(all(deps[k]=="file:"+d.as_posix() for k,d in overrides(cfg).items()),"prepare manifest first")


def packages(cfg):
    base=project()/"client/Packages"
    paths=[base/"manifest.json",base/"packages-lock.json"]
    declared,resolved=[load(p)["dependencies"] for p in paths]
    checked={}
    for name,path in overrides(cfg).items():
        value="file:"+path.as_posix()
        dep=resolved[name]
        require(declared[name]==value and dep["source"]=="local" and dep["version"].startswith("file:")
                and (base/dep["version"][5:]).resolve(strict=True)==path,"wrong package resolution "+name)
        checked[name]=value
    return checked,paths


@contextmanager
def launcher(cfg,out,exe,args=""):
    """Only use the project template. Preserve a local launcher across a temporary replacement."""
    free()
    template=project()/"UnityStart_win.bat"
    local=project()/"UnityStart_test_local.bat"
    content=template.read_bytes()
    token=br"start /b unity\WindowsEditor\Unity.exe"
    require(content.count(token)==1 and b"set PROJ_DIR=client" in content and b"cd /D %~dp0" in content,
            "unexpected T3 launcher")
    require(exe==built_editor() and exe.is_file() and not re.search(r'[&|<>"%!^]',str(exe)),
            "invalid T3 executable")
    invocation=b'start /b '+(b'/wait ' if args else b'')+b'"" "' + str(exe).encode("ascii")+b'"'
    expected=content.replace(token,invocation)
    if args:
        # Keep all flags, redirect only this batch run's log to its private directory.
        logarg=b"-logFile %PROJ_DIR%/logs/Editor.log"
        require(content.count(logarg)==1,"unknown log argument")
        expected=expected.replace(logarg,b'-logFile "' + str(out/"run.log").encode("ascii")+b'"')
        start=expected.index(invocation)
        end=expected.index(b"\n",start)
        expected=expected[:end].rstrip(b"\r")+b" "+args.encode("ascii")+b"\r\n    exit /b !ERRORLEVEL!"+expected[end:]
        expected=b"@setlocal EnableDelayedExpansion\r\n"+expected
    require(not local.is_symlink(),"unexpected launcher link")
    prior=local.read_bytes() if local.exists() else None
    if prior is not None and prior!=expected:
        require(cfg.get("allow_temp_launcher") is True,"existing local launcher differs; preserved")
        (out/"previous.bat").write_bytes(prior)
    (out/"launch.bat").write_bytes(expected)
    free()
    if prior is None:
        with local.open("xb") as f:
            f.write(expected)
    elif prior!=expected:
        require(local.read_bytes()==prior,"launcher changed")
        local.write_bytes(expected)
    try:
        require(local.read_bytes()==expected,"launcher drift")
        yield local
    finally:
        require(local.read_bytes()==expected,"launcher changed, restore needs review")
        if prior is not None and prior!=expected:
            local.write_bytes(prior)
        elif prior is None and args:
            local.unlink()


def launch(cfg,out):
    free()
    cli=cfg["cli"]
    exe=Path(cli["editor"]).resolve(strict=True)
    require(exe==built_editor() and exe.is_file() and '"' not in str(exe),"wrong launch artifact")
    if cfg.get("packages"):
        check_manifest(cfg)
    with launcher(cfg,out,exe):
        return launch_and_wait(cli,exe,out)


def launch_and_wait(cli,exe,out):
    powershell("runner",out,["-Mode","Editor","-Workspace",Path.cwd(),"-ProjectRoot",project(),"-Engine",exe],2)
    limit=time.monotonic()+600
    reason=""
    while time.monotonic()<limit:
        try:
            data=t3_cli.handshake(cli)
            return data,[out/"launch.bat",exe]
        except (ValueError,KeyError,OSError,subprocess.SubprocessError) as exc:
            reason=str(exc)
            time.sleep(4)
    raise ValueError("no Unity CLI after launch: "+reason)


def managed(cfg):
    n=cfg["managed"]
    base=project()/"client"
    log=Path(n["log"]).resolve(strict=True)
    text=log.read_text(encoding="utf8",errors="replace")
    require(n["success"].strip() and n["success"] in text and not re.search(
        r"(?i)\berror CS\d+|compilation failed|scripts have compiler errors",text),"managed compilation failed")
    outputs=[]
    for name in n["assemblies"]:
        require(Path(name).name==name and name.endswith(".dll"),"expected assembly filename")
        dll=base/"Library/ScriptAssemblies"/name
        require(dll.stat().st_size>0 and digest(dll)==n["assemblies"][name],"assembly mismatch")
        outputs.append(dll)
    require(outputs,"missing assemblies")
    return dict(assemblies=n["assemblies"],target=cfg["environment"]),[log,*outputs]


def run(cfg,kind,out):
    if kind=="snapshot":
        return snapshot(cfg,out)
    if kind=="build":
        return build(cfg,out)
    if kind=="launch":
        return launch(cfg,out)
    if kind=="packages":
        return packages(cfg)
    if kind=="managed":
        return managed(cfg)
    if kind=="logs":
        return logs(cfg,out)
    if kind=="pair":
        return pair(cfg,out)
    if kind=="qa_render":
        from adapters.qa_render import run as qa_render
        return qa_render(cfg,out)
    raise ValueError("unknown adapter "+kind)
