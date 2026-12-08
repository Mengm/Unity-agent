"""Isolated tests for deployment on a new Orca host. No live calls."""
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import setup_orca as setup


class LocalDeployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.plan = self.home/"local.json"
        self.bots = [dict(name="方案架构师", id="remote", agent="antigravity", server=dict(on="server"))]
        self.sent = []
        for stub in (patch.dict(os.environ, {"CODEX_HOME":str(self.home)}),
                     patch.object(setup.bridge, "workspace",return_value=dict(id="wt",path=str(self.home))),
                     patch.object(setup.orca,"cli",side_effect=self.cli)):
            stub.start()
            self.addCleanup(stub.stop)
        self.live = setup.bridge.profile_path()
        setup.orca.save(self.live,dict(target="server"))
        self.roles = setup.orca.load(setup.ROOT/"docs/research/orca-bot-groups.json")["roles"]

    def cli(self,*args):
        if args[:2]==("bot","list"):
            out=dict(bots=self.bots,unreachable=["offline-remote"])
        elif args[:2]==("terminal","create"):
            out=dict(terminal=dict(handle="own"))
        elif args[:2]==("orchestration","send"):
            self.assertNotIn("--on", args)
            self.sent.append(args)
            out=dict(message=dict(id="msg"+str(len(self.sent))))
        else:
            self.fail(args)
        return dict(ok=True,result=out)

    def cmd(self,action,*extra):
        with patch.object(sys,"argv",["setup_orca.py",action,"--plan",str(self.plan),*extra]), \
             contextlib.redirect_stdout(io.StringIO()):
            setup.main()

    def plan_local(self):
        self.cmd("plan","--workspace",str(self.home),"--bot-agent","codex")

    def add(self,role,agent="codex"):
        self.bots.append(dict(name=self.roles[role]["name"],id=role,agent=agent))

    def test_empty_local_retains_remote(self):
        self.plan_local()
        self.assertEqual(len(setup.orca.load(self.plan)["missing"]),8)
        self.cmd("verify")
        for action in ("offer","apply"):
            with self.assertRaises(ValueError):
                self.cmd(action)
        self.assertEqual(setup.orca.load(self.live),dict(target="server"))

    def test_one_local_architect_offers_seven_without_switching(self):
        self.add("unity_architect")
        self.plan_local()
        self.cmd("offer")
        self.cmd("offer")
        self.assertEqual(len(self.sent),1)
        args=self.sent[0]
        message=Path(args[args.index("--body-file")+1]).read_text(encoding="utf8")
        self.assertIn("--agent codex",message)
        for role,entry in self.roles.items():
            if role!="unity_architect":
                self.assertIn(entry["name"],message)
        self.assertEqual(setup.orca.load(self.live),dict(target="server"))

    def test_reject_wrong_backend_and_partial_switch(self):
        self.add("unity_architect","antigravity")
        with self.assertRaisesRegex(ValueError,"expected codex"):
            self.plan_local()
        self.bots[-1]["agent"]="codex"
        self.add("unity-reviewer")
        self.plan_local()
        with self.assertRaisesRegex(ValueError,"inventory"):
            self.cmd("apply")
        self.assertEqual(setup.orca.load(self.live),dict(target="server"))

    def test_probe_reuses_receipts_validates_role_and_preserves_profile(self):
        for role in self.roles:
            self.add(role)
        self.plan_local()
        def reply(cfg,role,req):
            return dict(chat=role),dict(status="ready",role=role)
        with patch.object(setup.bridge,"response",side_effect=reply):
            self.cmd("probe","--check-id","one")
            self.cmd("probe","--check-id","one")
        self.assertEqual(len(self.sent),8)
        with patch.object(setup.bridge,"response",return_value=(dict(chat="chat"),dict(status="ready",role="wrong"))):
            with self.assertRaises(SystemExit):
                self.cmd("probe","--check-id","two")
        self.assertEqual(setup.orca.load(self.live),dict(target="server"))
        self.cmd("apply")
        self.assertEqual(len(setup.orca.load(self.live)["roles"]),8)
        self.assertEqual(setup.orca.load(self.live.with_name("orca-bots.previous.json")),dict(target="server"))
