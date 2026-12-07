"""Exercise ACP transport using a local fixture server. No web requests or real inferences."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"unity-squad-core/scripts"))
import acp
import antigravity as ag

SERVER = r'''
import sys,json
def get(): return json.loads(sys.stdin.readline())
def send(o): print(json.dumps(o),flush=True)
def chunk(s,t): send({"method":"session/update","params":{"sessionId":s,"update":{"sessionUpdate":"agent_message_chunk","content":{"type":"text","text":t}}}})
while True:
    line=sys.stdin.readline()
    if not line: break
    m=json.loads(line); fn=m["method"]; a=m["params"]
    options=[{"id":"model","currentValue":"gemini-4-carbon","options":[{"value":"gemini-4-carbon"}]},
             {"id":"thought_level","currentValue":"high","options":[{"value":"high"}]}]
    if fn=="initialize": result={"protocolVersion":1,"agentCapabilities":{"loadSession":True}}
    elif fn=="session/new": result={"sessionId":"id1","configOptions":options}
    elif fn=="session/load":
        assert a["sessionId"]=="id1"
        chunk("id1",'{"verdict":"pass","report":"must be ignored"}')
        result={"configOptions":options}
    elif fn=="session/prompt":
        send({"id":99,"method":"session/request_permission","params":{}})
        assert get()["result"]["outcome"]["outcome"]=="cancelled"
        send({"id":88,"method":"terminal/create","params":{}})
        assert get()["error"]["code"]==-32601
        chunk("wrong","unrelated")
        chunk("id1",'{"verdict":"revise",'); chunk("id1",'"report":"new reply"}')
        result={"stopReason":"end_turn"}
    else: raise RuntimeError(fn)
    send({"id":m["id"],"result":result})
'''
class Transport(unittest.TestCase):
    def test_real_pipes_reload_filters_and_permissions(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/"server.py").write_text(SERVER,encoding="utf-8")
            cfg=p/".gemini/config"; (cfg/"agents").mkdir(parents=True)
            (cfg/"agents/unity-reviewer.md").write_text("test")
            f=cfg/"skills/unity-plan-review/SKILL.md"; f.parent.mkdir(parents=True); f.write_text("test skill")
            real=subprocess.Popen
            def spawn(cmd,**kw):
                self.assertEqual(cmd[1:],["acp","--stdio","--agent","unity-reviewer"])
                self.assertEqual(kw["env"]["HTTPS_PROXY"],"http://sys-proxy-rd-relay.byted.org:8118")
                self.assertIn("existing.test",kw["env"]["NO_PROXY"])
                return real([sys.executable,"-X","utf8","-u",str(p/"server.py")],**kw)
            with patch.object(Path,"home",return_value=p), patch("runtime.data_root",return_value=p), \
                    patch.object(acp.subprocess,"Popen",side_effect=spawn), \
                    patch.dict(os.environ,{"HTTPS_PROXY":"unchanged","NO_PROXY":"existing.test"}):
                opts=dict(session_file=p/"session.json")
                a=ag.invoke("plan-review",[p],"first","gemini-4-carbon-high",**opts)
                b=ag.invoke("plan-review",[p],"second","gemini-4-carbon-high",**opts)
                self.assertEqual((a["session_action"],b["session_action"],b["conversation_id"],b["report"]),
                                 ("new","load","id1","new reply"))
                self.assertEqual(os.environ["HTTPS_PROXY"],"unchanged")
                with self.assertRaisesRegex(ValueError,"different stage"):
                    ag.invoke("plan-review",[p],"third","gemini-4-carbon-medium",**opts)

    def test_invalid_output_is_never_a_pass(self):
        for response in ('quota exceeded','{"verdict":"accept","report":"ok"}','{"verdict":"pass","report":"   "}'):
            with self.assertRaises(ValueError): ag.decode_review(response)
