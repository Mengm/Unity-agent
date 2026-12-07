"""Minimal synchronous ACP v1 stdio client for the official agy binary."""
import json
from queue import Queue, Empty
import subprocess
import tempfile
from threading import Thread
from time import monotonic

from runtime import child_env, executable


class Client:
    def __init__(self, agent, roots, timeout):
        cmd = [executable(), "acp", "--stdio", "--agent", agent]
        for root in roots[1:]:
            cmd.extend(["--add-dir", str(root)])
        self.deadline = monotonic() + timeout
        self.stderr = tempfile.TemporaryFile()
        try:
            self.p = subprocess.Popen(cmd, cwd=roots[0], env=child_env(), stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=self.stderr)
        except BaseException:
            self.stderr.close()
            raise
        self.queue = Queue()
        self.seq = 0
        self.reader = Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.p.stdout:
                self.queue.put(json.loads(line))
        except Exception as exc:
            self.queue.put(str(exc))
        finally:
            self.queue.put(None)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        try:
            try:
                self.p.stdin.close()
            except OSError:
                pass
            try:
                self.p.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        finally:
            self.reader.join(timeout=2)
            self.p.stdout.close()
            self.stderr.close()

    def send(self, msg):
        self.p.stdin.write((json.dumps(dict(jsonrpc="2.0", **msg), ensure_ascii=False)+"\n").encode())
        self.p.stdin.flush()

    def rpc(self, method, params, on_update=None):
        self.seq += 1
        self.send(dict(id=self.seq, method=method, params=params))
        while True:
            try:
                left = self.deadline-monotonic()
                if left <= 0:
                    raise Empty()
                obj = self.queue.get(timeout=left)
            except Empty:
                raise RuntimeError("ACP timed out during "+method) from None
            if not isinstance(obj, dict):
                self.stderr.seek(0)
                raise RuntimeError(f"ACP closed during {method}: {obj or ''} "+self.stderr.read()[-900:].decode(errors="replace"))
            if "method" in obj:
                if "id" in obj:
                    if obj["method"] == "session/request_permission":
                        self.send(dict(id=obj["id"], result={"outcome":{"outcome":"cancelled"}}))
                    else:
                        self.send(dict(id=obj["id"], error={"code":-32601, "message":"Client capability unavailable"}))
                elif on_update and obj["method"] == "session/update":
                    on_update(obj.get("params", {}))
            elif obj.get("id") == self.seq:
                if "error" in obj:
                    raise RuntimeError(method+": "+json.dumps(obj["error"], ensure_ascii=False)[:2500])
                return obj["result"]

    def start(self):
        value = self.rpc("initialize", {"protocolVersion":1, "clientCapabilities":{},
                         "clientInfo":{"name":"unity-engine-squad","version":"2"}})
        if value.get("protocolVersion") != 1 or not value.get("agentCapabilities",{}).get("loadSession"):
            raise RuntimeError("The installed agy must support ACP v1 session/load.")
        return value.get("agentInfo", {})

    def session(self, cwd, sid=None):
        args = {"cwd":str(cwd), "mcpServers":[]}
        if sid:
            return self.rpc("session/load", dict(args,sessionId=sid))
        return self.rpc("session/new", args)

    def prompt(self, sid, message):
        chunks = []
        def update(params):
            u = params.get("update",{})
            c = u.get("content",{})
            if (params.get("sessionId") == sid and u.get("sessionUpdate") == "agent_message_chunk"
                    and c.get("type") == "text"):
                chunks.append(c["text"])
        result = self.rpc("session/prompt", {"sessionId":sid, "prompt":[{"type":"text","text":message}]}, update)
        if result.get("stopReason") != "end_turn":
            raise RuntimeError("Incomplete ACP turn: "+str(result))
        return "".join(chunks).strip()
