"""Isolated native UTP runs. Red controls must fail the named assertion, not just exit nonzero."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from selector import require, TOOLS

PREFIX=re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z\|0x[0-9a-fA-F]+\|", re.M)


def digest(f):
    with Path(f).open("rb") as stream:
        h=hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            h.update(chunk)
        return h.hexdigest()


def save(f,data):
    f.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")


def run_one(cfg,out,red=False):
    sys.path.insert(0,str(Path(TOOLS["utp"]["entry"]).parent))
    from parse_native_results import parse
    exe=Path(cfg["editor"]).resolve(strict=True)
    require(exe.name.lower().startswith("unity") and exe.suffix.lower()==".exe","expected Unity Editor")
    exe_st=exe.stat()
    exe_sig=(exe_st.st_size,exe_st.st_mtime_ns)
    require(digest(exe)==cfg["sha256"],"Editor hash mismatch")
    expected=cfg["expected"]
    suite=cfg["suite"]
    repeat=cfg.get("repeat",1)
    require(isinstance(expected,list) and expected and len(set(expected))==len(expected)
            and suite.strip() and not suite.startswith("-") and all(suite in x for x in expected)
            and type(repeat) is int and repeat>0,"invalid native plan")
    env=os.environ.copy()
    out.mkdir()
    for name in ("TEMP","TMP","APPDATA","LOCALAPPDATA","HOME","USERPROFILE","compiled","project"):
        (out/name).mkdir()
        if name.isupper():
            env[name]=str(out/name)
    cmd=[str(exe),"-runNativeTests",suite,"-nativeTestsCategory","Unit","-automated",
         "-batchmode","-nographics","-dontReportPerformanceData","-disable-assembly-updater",
         "-compiledScriptPath",str(out/"compiled"),"-projectPath",str(out/"project"),
         "-logFile",str(out/"native.log"),"-executioncount",str(repeat)]
    log=out/"console.log"
    with log.open("xb") as fd:
        with subprocess.Popen(cmd,stdout=fd,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
                              cwd=out/"project",env=env) as proc:
            try:
                code=proc.wait(timeout=300)
            except BaseException:
                proc.kill()
                proc.wait()
                raise
    after_st=exe.stat()
    same_exe=(exe_sig[0]>1024*1024 and (after_st.st_size,after_st.st_mtime_ns)==exe_sig) or digest(exe)==cfg["sha256"]
    require(same_exe,"Editor changed while testing")
    log_sha=digest(log)
    raw=parse(log,code,suite,repeat,expected,proc.pid)
    save(out/"original.json",dict(raw,command=cmd,sha256=log_sha))
    text,count=PREFIX.subn("",log.read_bytes().decode("utf-8-sig"))
    require(all("##utp:" not in line or line.strip().startswith("##utp:") for line in text.splitlines()),
            "unknown event prefix")
    replay=out/"normalized.log"
    replay.write_text(text,encoding="utf-8")
    result=dict(raw) if count==0 else parse(replay,code,suite,repeat,expected,proc.pid)
    result.update(raw_status=raw["status"],prefix_lines=count,sha256=log_sha,editor_sha256=cfg["sha256"])
    save(out/"result.json",result)
    require(set(expected)==set(result["counts"]) and all(n==repeat for n in result["counts"].values()),
            "native case coverage mismatch")
    if red:
        target=cfg["red_case"]
        require(code in (1,2) and result["status"]=="FAIL" and result["failures"]=={target:repeat}
                and set(result["issues"])<={"console reports failures",f"process exit {code}"},
                "negative control did not hit only the target failure")
    else:
        require(result["status"]=="PASS" and code==0 and not result["issues"],"native failure or incomplete events")
    return result


def run(cfg,out):
    if not cfg.get("red"):
        return run_one(cfg,out/"candidate")
    red=cfg["red"]
    require(red["suite"]==cfg["suite"] and set(red["expected"])<=set(cfg["expected"])
            and red["red_case"] in cfg["expected"] and red["sha256"]!=cfg["sha256"],"unpaired red control")
    before=run_one(red,out/"red",True)
    after=run_one(cfg,out/"candidate")
    return dict(red=before,candidate=after)
