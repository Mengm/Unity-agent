"""Single Editor waypoint run, using the project's selected-scene Lua and QA differ."""
import importlib.util
import json
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from adapters import t3_cli
from adapters.native_gate import digest, save
from adapters.executors import invoke, project, tool
from selector import load, require


def lua(path, marker):
    blocks=re.findall(r"^\x60{3}lua\n(.*?)^\x60{3}",path.read_text(encoding="utf8"),re.M|re.S)
    found=[s for s in blocks if marker in s]
    require(len(found)==1,"QA skill changed: "+marker)
    return found[0]


def snippets():
    doc=tool("qa")
    gates=doc.parent/"references/runtime-capture-gates.md"
    gate=lua(gates,"local captureQuality")
    # Preserve the project's per-frame gate, comparing the internal tier pinned by verify.
    old="bd.csGameQualityManager.GetCurrentInternalLevel() ~= captureQuality"
    require(gate.count(old)==1,"QA capture quality gate changed")
    gate=gate.replace(old,"bd.csGameQualityManager.GetCurrentInternalLevel() ~= vhLevel"
                          " or bd.qualityManager:_uiLevelToInternalLevel(captureQuality) ~= vhLevel")
    start=lua(doc,"local existingRunner")+gate
    poll=lua(doc,'print("UI_CLEANUP"')+lua(doc,'print("QA_RENDER_QUALITY_READY"')
    stop=lua(gates,"local captureRuntime = bd.sceneTestRuntime")+lua(doc,"runner._qaRenderOriginalWaitForSceneReady = nil")
    return start,poll+'\nprint("VH_RUNNING", state.running)\n',stop


def pending_scene(status):
    # SceneTest keeps the last route's index until this runner starts SceneTest.
    # A running scene, an observed cleanup or a final result always requires UI checks.
    return ("finished=false" in status and re.search(r"VH_RUNNING\s+false\b",status)
            and re.search(r"UI_CLEANUP\s+nil\s+nil\s+nil\b",status))


def gm(out,*args):
    code,text,err=invoke([sys.executable,"-B","-X","utf8",tool("gmcli"),
                          "--server","http://127.0.0.1:9004",*args],50,project())
    require(code==0,"GM console unavailable: "+err[:180])
    response=json.loads(text)
    require(response.get("errorCode")==0,"GM wrapper failed")
    value=response.get("payload",response.get("data"))
    require(isinstance(value,str) and value.strip(),"missing GM response")
    return value


def capture(cfg,out):
    r=cfg["qa_render"]
    scene,q,total=r["scene"],r["quality"],r["total"]
    plan=load(r["scope"])
    code,raw,err=invoke([sys.executable,"-B","-X","utf8",tool("qa_scope"),
                         "--scene",str(scene)],60,project())
    require(code==0 and json.loads(raw)==plan and plan["scene_ids"]==[scene] and
            plan["waypoint_count"]==total,"QA scope changed "+err[:120])
    cli=cfg["cli"]
    info=t3_cli.handshake(cli)
    root=project()/"client/PersistentData"
    require(root.is_dir(),"missing Editor capture folder")
    entity=re.findall(r"<Entity\[Avatar\]:(\d+)\b",gm(out,"server-console","--code","p"))
    require(len(entity)==1,"ambiguous live player")
    env=load(r["environment"])
    require(env["unity_pid"]==info["pid"] and str(env["entity_id"])==entity[0] and env["quality_level"]==q,
            "QA player, editor or quality mismatch")
    start,poll,stop=snippets()
    token=uuid4().hex

    def client(code):
        src=out/"request.lua"
        src.write_text(code,encoding="utf8")
        return gm(out,"client-console","--entity-id",entity[0],"--code-file",src)

    # Phase 0-2 and quality selection belong to qa-render-test. Do not alter a user's quality.
    # The active profile may clamp UI Low (1) to its only internal tier (0).
    # Ask the production mapper and pin that result throughout this capture.
    verify=(f'local vhLevel = bd.qualityManager:_uiLevelToInternalLevel({q})\n'
            f'assert(bd.qaRenderQualitySwitchComplete and bd.qaRenderRequestedQuality=={q} '
            f'and bd.qualityManager:getGlobalQuality()=={q} and type(vhLevel)=="number" '
            'and bd.qualityManager:getGlobalInternalLevelQuality()==vhLevel '
            'and bd.csGameQualityManager.GetCurrentInternalLevel()==vhLevel)\n')
    probe=client(verify+'assert(bd.sceneManager.currentSceneId==100)\nprint("VH_READY",'
                 'bd.csGameRuntimeUtil.GetGraphicsDeviceType(),vhLevel)')
    api=re.search(r"VH_READY\s+(\d+)\s+(\d+)\b",probe)
    require(api and int(api[1])==env["graphics_device_type"],"QA preparation incomplete or wrong initial scene")
    internal=int(api[2])
    require(internal==env.get("internal_quality_level",internal),"QA internal quality changed")
    verify+=f'assert(vhLevel=={internal})\n'
    def frames():
        return {p:p.stat().st_mtime_ns for p in root.glob("*.png")
                if re.match(rf"^(?:online_)?{scene}_\d+_",p.name)}
    before=frames()
    before_mtime=root.stat().st_mtime_ns
    save(out/"baseline.json",{str(k):v for k,v in before.items()})
    save(out/"run_environment.json",dict(env,candidate=cfg["candidate"],pid=info["pid"],
         quality_level=q,internal_quality_level=internal,graphics_device_type=int(api[1]),test_time=datetime.now().astimezone().isoformat()))
    own=f'assert(bd.autoSceneWaypointRunner and bd.autoSceneWaypointRunner._vh=="{token}")\n'
    stop=own+stop+'\njn_require_ex("qa.test_mate.jobs.auto_scene_job").stopAll()\n'+\
        'jn_require_ex("qa.scene_test.scene_test").stopAutoTest()\nprint("VH_STOPPED")'
    # Tag the new instance before installing the wrappers, never stop a foreign runner.
    marker="job.startAll(true)"
    require(start.count(marker)==1,"QA start changed")
    start=start.replace(marker, marker+f'\nbd.autoSceneWaypointRunner._vh="{token}"')
    entered=False
    polls=0
    end=time.monotonic()+int(r.get("timeout",2400))
    try:
        reply=client(verify+f"bd.qaRenderSelectedSceneIds={{{scene}}}\n"+start+'\nprint("VH_STARTED")')
        (out/"startup.log").write_text(reply,encoding="utf8")
        require("VH_STARTED" in reply,"QA runner startup failed: "+reply[-320:])
        while time.monotonic()<end:
            time.sleep(3)
            if polls%10==0:
                t3_cli.handshake(cli)
            polls+=1
            status=client(own+verify+poll)
            with (out/"status.log").open("a",encoding="utf8") as log:
                log.write(status+"\n")
            require("stopped=false" in status and "finished=" in status,"runner stopped or invalid response")
            if not entered and pending_scene(status):
                cur_mtime=root.stat().st_mtime_ns
                if cur_mtime!=before_mtime:
                    require(frames()==before,"new screenshot before QA UI cleanup")
                    before_mtime=cur_mtime
                continue
            entered=True
            if re.search(rf"WAYPOINT\s+[1-9]\d*\s+{total}\b",status):
                require(re.search(rf"UI_CLEANUP\s+{scene}\s+[1-9]\d*\s+true",status),"QA UI not preserved")
            if "finished=true" in status:
                t3_cli.handshake(cli)
                require(re.search(r"SCENE\s+100\b",status) and re.search(r"SCENE_RESULT\s+true",status)
                        and re.search(rf"WAYPOINT\s+{total}\s+{total}\b",status)
                        and re.search(rf"UI_CLEANUP\s+{scene}\s+[1-9]\d*\s+true",status),"incomplete QA route")
                break
        else:
            raise ValueError("QA capture timeout")
    finally:
        cleanup=client(stop)
        (out/"cleanup.log").write_text(cleanup,encoding="utf8")
        require("VH_STOPPED" in cleanup,"check QA cleanup")
    dest=out/"scene_artifacts"
    dest.mkdir()
    mapping={}
    for p,stamp in frames().items():
        if stamp==before.get(p):
            continue
        name=p.name.removeprefix("online_")
        require(name not in mapping,"duplicate screenshot")
        shutil.copy2(p,dest/name)
        mapping[name]=str(p)
    save(out/"file_map.json",mapping)
    return out


def images(root,r):
    result={}
    failed=[]
    for f in (root/"scene_artifacts").glob("*.png"):
        match=re.fullmatch(r"(?:online_)?(\d+)_(\d+)_LOCAL_(-?\d+_-?\d+_-?\d+)_WORLD_-?\d+_-?\d+_-?\d+(_nav_failed)?\.png",f.name)
        require(match and int(match[1])==r["scene"] and 1<=int(match[2])<=r["total"],"unexpected PNG "+f.name)
        pt=int(match[2])
        if match[4]:
            failed.append(pt)
        else:
            require(pt not in result,"duplicate point")
            result[pt]=(f,match[3])
    failed.extend(f.name for f in (root/"navigation_failures").glob("*.png"))
    return result,failed


def run(cfg,out):
    import numpy as np
    from PIL import Image
    r=cfg["qa_render"]
    root=Path(r["folder"]).resolve(strict=True) if cfg["mode"]=="replay" else capture(cfg,out)
    env=load(root/"run_environment.json")
    require(env["quality_level"]==r["quality"],"unexpected quality")
    frames,nav=images(root,r)
    issues=[]
    if (root/"final-status.json").is_file() or (root/"last-status.log").is_file():
        status=load(root/"final-status.json") if (root/"final-status.json").is_file() else (root/"last-status.log").read_text(encoding="utf8")
        if not (isinstance(status,str) and "finished=true" in status and "stopped=false" in status
                and re.search(r"SCENE\s+100\b",status) and re.search(r"SCENE_RESULT\s+true",status)
                and re.search(rf"WAYPOINT\s+{r['total']}\s+{r['total']}\b",status)):
            issues.append(dict(runner="incomplete or scene result failed"))
    if nav:
        issues.append(dict(navigation_failures=nav))
    missing=sorted(set(range(1,r["total"]+1))-frames.keys())
    if missing:
        issues.append(dict(missing=missing))
    baseline={}
    if r.get("baseline"):
        other=Path(r["baseline"]).resolve(strict=True)
        require(not root.samefile(other) and load(other/"run_environment.json")["quality_level"]==r["quality"],
                "same run or wrong baseline quality")
        baseline,bad=images(other,r)
        require(not bad and len(baseline)==r["total"],"incomplete baseline")
        spec=importlib.util.spec_from_file_location("qa_render",tool("report"))
        qa=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(qa)
    rows={}
    for pt,(f,position) in sorted(frames.items()):
        with Image.open(f) as im:
            require(im.format=="PNG" and im.width>0 and im.height>0,"invalid screenshot")
            rgb=np.asarray(im.convert("RGB"))
        red,green,blue=rgb.transpose(2,0,1)
        row=rows[pt]=dict(sha256=digest(f),white=float(np.mean((red>=230)&(green>=230)&(blue>=230))),
                          purple=float(np.mean((red>220)&(green<40)&(blue>220))),std=float(rgb.std()))
        if row["white"]>=.9 or row["purple"]>=.05 or row["std"]<4:
            issues.append(dict(point=pt,abnormal=row))
        if baseline:
            old,pos=baseline[pt]
            require(pos==position,"waypoint changed")
            row["diff"]=qa.compare_image_case(baseline_path=old,current_path=f,case_output=out/"diff"/str(pt),
                case=dict(id=str(pt),thresholds=dict(pixel_delta=16,pass_changed_ratio=.001,fail_changed_ratio=.05)))
            if row["diff"]["status"]!="PASS":
                issues.append(dict(point=pt,diff=row["diff"]["status"]))
    summary=dict(scene=r["scene"],quality=r["quality"],total=r["total"],ordinary=len(rows),
                 issues=issues,compared=bool(baseline),points=rows)
    save(out/"metrics.json",summary)
    require(not issues,"route coverage or image anomaly: "+str(issues)[:480])
    return summary,[f for f in out.rglob("*") if f.is_file()]
