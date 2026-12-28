"""T3 CLI adapter. No Editor startup or mode switch. Only the defined commands are allowed."""
import json
import subprocess
import sys
from pathlib import Path

ROOT=Path("Project-T3")


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def unpack(reply, command):
    check(reply["command"]==command and type(reply["returnCode"]) is int and reply["returnCode"]==0,
          "CLI command mismatch or nonzero returnCode")
    return reply["stdout"]


def identity(reply, assets):
    fields={}
    for line in unpack(reply,"whoami").splitlines():
        name,_,value=line.partition(" ")
        if name in ("DataPath","ProcessId"):
            check(name not in fields,"duplicate identity")
            fields[name]=value.strip()
    check(Path(fields["DataPath"]).resolve()==assets.resolve(),"wrong project")
    pid=int(fields["ProcessId"])
    check(pid>0 and type(reply["port"]) is int and 0<reply["port"]<65536,"bad process or port")
    return {"status":"IDENTIFIED","pid":pid,"port":reply["port"],"assets":fields["DataPath"]}


def snapshot(reply,request_id,sections):
    """Validate a captured GameTest response. Still requires case-specific assertion."""
    result=json.loads(unpack(reply,"gametest"))
    check(request_id and result["requestId"]==request_id,"wrong request")
    check(result["ok"] is True and result["status"]=="ok","business error")
    payload=json.loads(result["resultJson"])
    check(sections,"specify required sections")
    for key in sections:
        block=payload.get(key)
        if key=="pipeline":
            ok=isinstance(block,dict) and block.get("available") is True
        elif key=="screen":
            ok=isinstance(block,dict) and block.get("width",0)>0 and block.get("height",0)>0
        elif key=="cameras":
            ok=isinstance(block,list)
        elif key=="renderTextures":
            ok=(isinstance(block,dict) and isinstance(block.get("items"),list) and
                block.get("summary",{}).get("returnedCount")==len(block["items"]))
        else:
            ok=False
        check(ok,"missing or partial snapshot: "+key)
    return payload



def call(client,port,command,args=(),stdin=None,timeout=30):
    cli=ROOT.resolve(strict=True)/"tools/client_tools/unity-cli/unity_cli.py"
    cmd=[sys.executable,"-B","-X","utf8",str(cli),"--cwd",str(client),"--timeout",str(timeout),"--json"]
    if port is not None:
        check(type(port) is int and 13200<=port<=13209,"not a T3 local CLI port")
        cmd.extend(["--port",str(port)])
    if stdin:
        cmd.extend(["--stdin-file","-"])
    r=subprocess.run([*cmd,command,*args],input=stdin,capture_output=True,encoding="utf-8",timeout=timeout+15)
    check(r.stdout.strip(),r.stderr.strip() or "no CLI response")
    obj=json.loads(r.stdout)
    check(r.returncode==obj.get("returnCode"),"process and returnCode differ")
    return obj


def handshake(cfg):
    client=Path(cfg.get("client",ROOT/"client")).resolve(strict=True)
    data=identity(call(client,cfg.get("port"),"whoami",timeout=5), (client/"Assets").resolve(strict=True))
    check(data["port"]==cfg.get("port",data["port"]),"wrong CLI port")
    check(data["pid"]==cfg.get("pid",data["pid"]),"Editor process changed")
    import ctypes
    from ctypes import wintypes as w
    api=ctypes.WinDLL("kernel32",use_last_error=True)
    api.OpenProcess.restype=w.HANDLE
    handle=api.OpenProcess(0x1000,False,data["pid"])
    check(handle,"Editor process not found")
    try:
        buf=ctypes.create_unicode_buffer(32768)
        n=w.DWORD(len(buf))
        check(api.QueryFullProcessImageNameW(w.HANDLE(handle),0,buf,ctypes.byref(n)),"cannot verify image")
        exe=Path(buf.value).resolve(strict=True)
        check(exe==Path(cfg["editor"]).resolve(strict=True),"wrong Editor executable")
        data["editor"]=str(exe)
    finally:
        api.CloseHandle(w.HANDLE(handle))
    return data


def run(cfg,kind,out):
    data=handshake(cfg)
    if kind=="identity":
        return data
    client=Path(data["assets"]).parent
    def invoke(name,args=(),request=None):
        r=call(client,data["port"],name,args,request,timeout=300)
        (out/"response.json").write_text(json.dumps(r,ensure_ascii=False),encoding="utf-8")
        check(r.get("returnCode")!=233 or "Editor is busy" not in r["stdout"],"Editor is busy")
        return r
    if kind=="assets":
        import re
        check(re.fullmatch("[0-9a-fA-F]{32}",cfg["guid"]) and cfg["asset"].startswith("Assets/"),"bad asset assertion")
        value=unpack(invoke("guid2path",[cfg["guid"]]),"guid2path").strip()
        check(value==cfg["asset"],"unexpected asset path")
        data["asset"]=value
    elif kind=="managed":
        import re
        check(cfg.get("target")=="Windows64-PUBLISH_VERSION","unsupported managed target")
        name="local_compile_check"
        text=unpack(invoke(name),name)
        match=re.search(r"success=True, target=Windows64, defines=PUBLISH_VERSION, .*output=(.+)",text)
        check(match,"missing compile summary")
        dest=Path(match[1].strip()).resolve(strict=True)
        check(dest.is_relative_to(client/"Temp") and any(dest.rglob("*.dll")),"missing compile products")
        data["output"]=str(dest)
    elif kind=="lod":
        name="test_streaming_lod_scheduling"
        text=unpack(invoke(name),name)
        check(all(x in text for x in ("60 scheduled updates","pool reuse","independent 0.5 ms","600 steady scheduled updates allocated 0 B")),"LOD coverage incomplete")
        data["passes"]=text.count("PASS:")
    elif kind=="backend":
        from uuid import uuid4
        rid=uuid4().hex
        req=dict(apiVersion="1.0",requestId=rid,command="t3.rendering.snapshot",timeoutMs=10000,
                 payloadJson=json.dumps(dict(limit=8,includeRenderTextures=False)))
        shot=snapshot(invoke("gametest",request=json.dumps(req)),rid,["pipeline","screen"])
        check(cfg["pipeline"] and shot["pipeline"]["type"]==cfg["pipeline"],"wrong pipeline")
        data["pipeline"]=shot["pipeline"]["type"]
    else:
        raise ValueError("unknown CLI operation")
    check(data["pid"]==handshake(dict(cfg,port=data["port"]))["pid"],"Editor changed during test")
    return data
