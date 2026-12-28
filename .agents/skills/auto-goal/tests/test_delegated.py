"""One owner, one isolated tester, one live verification record."""
import unittest
import test_harness


class DelegatedTest(unittest.TestCase):
    cli = test_harness.HarnessTest.cli
    action = test_harness.HarnessTest.action
    setUp = test_harness.HarnessTest.setUp
    save = test_harness.HarnessTest.save
    results = test_harness.HarnessTest.results

    def assign(self, code=0):
        return self.action("assign", "QA", "isolated run", "--tester", "child", code=code)

    def test_brief_assignment_and_gate_lookup(self):
        self.action("harness", self.spec)
        note = "Windows Editor · use existing NUnit adapter"
        self.action("assign", "QA", note, "--tester", "child")
        self.assertNotIn("assignment", self.cli("--brief", "show", self.task))
        self.thread = "child"
        brief = self.cli("--brief", "show", self.task)
        self.assertEqual(brief["assignment"], note)
        self.assertNotIn("task", brief)
        machine = self.action("show", "--gate", "VH.editmode")
        self.assertEqual(machine["adapter"], "nunit")
        self.assertEqual(machine["tool_entries"], {})
        self.assertNotIn("audit", machine)
        manual = self.action("show", "--gate", "managed")
        self.assertTrue(manual["tool_entries"]["cli"]["capability"])
        self.assertNotIn("proof", manual["tool_entries"])
        self.assertTrue(all(t["role"] == "test" for t in manual["tool_entries"].values()))
        self.thread = "first"
        self.action("wait", "external", "paused")
        self.thread = "child"
        self.assertNotIn("assignment", self.cli("--brief", "show", self.task))
        self.thread = "first"
        self.action("unwait", "ready")
        self.action("collect", "QA", "done")
        self.thread = "child"
        self.assertNotIn("assignment", self.cli("--brief", "show", self.task))

    def test_isolated_run(self):
        self.assign(code=2)
        self.action("harness", self.spec)
        self.action("assign", "QA", "self", "--tester", self.thread, code=2)
        self.assign()
        self.action("assign", "QA2", "duplicate", "--tester", "other", code=2)
        self.action("run", code=2)
        self.action("harness", self.spec, code=2)
        self.thread = "other"
        self.action("run", code=2)
        self.thread = "child"
        self.action("collect", "QA", "ignore", code=2)
        self.action("takeover", "ignore", "--previous", "first", code=2)
        self.action("check", "new", "ignore", code=2)
        self.action("harness", self.spec, code=2)
        self.action("verify", "VH.scope", "ignore", "--author", "other", "--file", self.log, code=2)
        self.results("N.Case")
        for key in self.action("run")["audit"]["checks"]:
            if key != "VH.editmode":
                self.action("verify", key, "fixture", "--author", "child", "--file", self.log)
            self.action("review", key, "invalid", "--reviewer", "other", code=2)
            self.action("review", key, "fixture", "--reviewer", "child")
        self.assertFalse(self.action("audit", code=1)["audit"]["ready"])
        self.thread = "first"
        self.action("collect", "QA", "returned")
        result = self.cli("--brief", "audit", self.task)
        self.assertTrue(result["ready"])
        self.assertTrue(result["attempt"])
        self.assertNotIn("harness", result)
        self.assertNotIn("task", self.cli("--brief", "show", self.task))
        self.thread = "child"
        self.action("run", code=2)
        self.thread = "first"
        self.assign()
        self.action("collect", "QA", "cancelled")
        self.assertFalse(self.action("audit", code=1)["audit"]["ready"])

    def test_failure_and_refresh(self):
        self.cfg["independent"] = ["scope"]
        self.save()
        self.action("harness", self.spec)
        self.assign()
        self.action("wait", "human_test", "paused")
        self.thread = "child"
        self.action("run", code=2)
        self.thread = "first"
        self.action("unwait", "ready")
        self.thread = "child"
        self.action("verify", "VH.scope", "fixture", "--author", "child", "--file", self.log)
        self.action("review", "VH.scope", "self", "--reviewer", "child", code=2)
        self.results("N.Other")
        self.action("run", code=1)
        self.thread = "first"
        self.action("collect", "QA", "failed")
        self.cs.write_bytes(b"v2")
        self.assign(code=2)
        self.action("harness", self.spec)
        self.assign()
        self.thread = "child"
        self.results("N.Case")
        self.assertEqual(self.action("run")["audit"]["checks"]["VH.editmode"]["state"], "review")
        self.cs.write_bytes(b"v3")
        self.assertTrue(self.cli("--brief", "audit", self.task, code=1)["hold"])
        self.assertNotIn("assignment", self.cli("--brief", "show", self.task))
        self.action("show", "--gate", "scope", code=2)
        self.action("review", "VH.editmode", "stale", "--reviewer", "child", code=2)
