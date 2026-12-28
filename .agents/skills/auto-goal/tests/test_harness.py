"""Offline ledger integration. Uses temporary files and the installed proof reader."""
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest
import test_task

sys.path.insert(0, str(test_task.SCRIPT.parents[2] / "verification-harness" / "scripts"))
from adapters import t3_cli
from selector import plan


class HarnessTest(unittest.TestCase):
    cli = test_task.TaskTest.cli
    action = test_task.TaskTest.action

    def setUp(self):
        test_task.TaskTest.setUp(self)
        self.spec = self.cwd / "plan.json"
        self.xml = self.cwd / "test.xml"
        self.receipt = self.cwd / "receipt.json"
        self.cs = self.cwd / "Test.cs"
        self.cs.write_bytes(b"v1")
        self.cfg = dict(mode="verify", candidate="a", environment="win", roots={"project": str(self.cwd)},
                        files=["project/Test.cs"], nunit={"editmode":dict(xml=str(self.xml),
                        receipt=str(self.receipt), expected=["N.Case"])})
        self.save()

    def save(self):
        self.spec.write_text(json.dumps(self.cfg), encoding="utf-8")

    def results(self, name):
        self.xml.write_text(f'<test-run result="Passed" total="1" passed="1" failed="0" skipped="0" inconclusive="0"><test-case fullname="{name}" result="Passed"/></test-run>')
        self.receipt.write_text(json.dumps(dict(candidate="a",environment="win",platform="editmode",
            xml_sha256=hashlib.sha256(self.xml.read_bytes()).hexdigest(),exit_code=0)))

    def test_repair_coverage_and_invalidate(self):
        self.action("harness", str(self.spec))
        self.results("N.Unrelated")
        self.action("verify","VH.editmode","bypass","--author","self","--file",str(self.xml),code=2)
        for state in ("failed","replan"):
            self.assertEqual(self.action("run",code=1)["audit"]["checks"]["VH.editmode"]["state"],state)
        self.action("run", code=2)
        self.action("pivot","VH.editmode","correct the test filter")
        self.results("N.Case")
        checks=self.action("run")["audit"]["checks"]
        self.assertEqual(set(checks),{"VH.scope","VH.managed","VH.editmode","VH.playmode"})
        for k in checks:
            if k!="VH.editmode":
                self.action("verify",k,"test fixture","--author","self","--file",str(self.log))
            self.action("review",k,"fixture only","--reviewer","self")
        self.assertTrue(self.action("audit")["audit"]["ready"])
        self.action("wait","human_approve","pending approval")
        self.assertFalse(self.action("audit",code=1)["audit"]["ready"])
        self.action("unwait","approval received")
        self.cs.write_bytes(b"v2")
        self.assertIn("changed",self.action("audit",code=1)["audit"]["harness"]["hold"])
        self.action("run",code=2)
        self.assertEqual(len(self.action("harness",str(self.spec))["audit"]["pending"]),4)
        self.cfg.pop("nunit")
        self.save()
        self.action("harness",str(self.spec),code=2)

    def test_three_cross_failures_stop(self):
        self.cfg["cross_repo"]=True
        self.save()
        self.task=self.cli("new","sample","--scope","cross","--verification",str(self.spec))["id"]
        self.action("run",code=1)
        self.action("run",code=1)
        self.action("pivot","VH.editmode","try new collection")
        self.assertTrue(self.action("run",code=1)["harness"]["stopped"])
        self.action("run",code=2)
        self.action("harness",str(self.spec),code=2)

    def test_cli_identity_and_business_error(self):
        reply=dict(command="whoami",returnCode=0,port=13200,stdout=f"DataPath {self.cwd}\nProcessId 102")
        self.assertEqual(t3_cli.identity(reply,self.cwd)["pid"],102)
        with self.assertRaises(ValueError):
            t3_cli.identity(reply,self.cwd/"other")
        with self.assertRaises(ValueError):
            t3_cli.unpack(dict(reply,returnCode=233),"whoami")
        with self.assertRaises(ValueError):
            t3_cli.snapshot(dict(command="gametest",returnCode=0,stdout=json.dumps(
                dict(requestId="id",ok=False,status="error"))),"id",["pipeline"])

    def test_unknown_and_shader(self):
        got={g["id"] for g in plan(dict(files=["project/A.shader","project/unknown.bin"]))["gates"]}
        self.assertTrue({"scope","classify","shader","backend","render"}<=got)
