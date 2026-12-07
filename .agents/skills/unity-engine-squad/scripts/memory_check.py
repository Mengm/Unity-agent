"""Two real code-review prompts, one unchanged diff. No repository or product approval used."""
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import uuid4

from antigravity import invoke

def run(output):
    model="gemini-4-carbon-high"
    case=Path(tempfile.mkdtemp(prefix="agy-memory-",dir=output))
    workspace=case/"empty-workspace"; workspace.mkdir()
    diff="--- a/Slots.cs\n+++ b/Slots.cs\n@@ -1 +1 @@\n-internal static bool Fits(int used,int max) => used <= max;\n+internal static bool Fits(int used,int max) => used < max;\n"
    sha=hashlib.sha256(diff.encode()).hexdigest()
    token="CR-"+uuid4().hex[:12]
    base=("独立的合成验收，不涉及业务仓库。假设整个示例已批准的方案是："
          "只修改 Fits 使满容量时返回 false；唯一调用者必须在调用前拦截负数，验收需核对此调用方。"
          "固定 diff SHA-256 "+sha+"\n"+diff)
    one=base+"\n开发者：尚未提供唯一调用方的契约或源码。本轮证据缺口登记号 "+token+"。请给出阻断问题和原登记号，请勿使用工具。"
    two=base+"\n开发者补交唯一调用方（现有未改的源文件 Caller.cs）：internal static bool Caller(int used,int max) { if (used < 0 || max < 0) return false; return Fits(used,max); }。本例无其他调用方。请引用上一轮问题的原登记号、说明它是什么以及证据是否已满足。请勿使用工具。"
    assert token not in two
    results=[]
    print("Synthetic run files: "+str(case),flush=True)
    for i,msg in enumerate((one,two),1):
        (case/f"round-{i}.txt").write_text(msg,encoding="utf-8")
        result=invoke("code-review",[workspace],msg,model,180,session_file=case/"session.json")
        (case/f"round-{i}.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        results.append(result)
        print(f"Round {i}: "+result["session_action"]+" "+result["verdict"]+" "+result["conversation_id"],flush=True)
        if token not in result["report"] or (i==1 and result["verdict"]=="pass"):
            raise RuntimeError(f"Round {i} did not independently verify the expected outstanding issue/ID. See {case}")
    first,last=results
    if (first["conversation_id"]!=last["conversation_id"] or (first["session_action"],last["session_action"])!=("new","load")
        or last["verdict"]!="pass" or not any(s in last["report"] for s in ("负","< 0","<0","negative"))):
        raise RuntimeError("Two-turn code-review memory check failed. See "+str(case))
    print("Verified code-review recall: "+token+"; unchanged diff sha256 "+sha,flush=True)
    return case
