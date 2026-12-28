"""Run just the standalone skill, without a sibling auto-goal installation."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers


class Standalone(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.work = self.home / "工作目录"
        self.work.mkdir()
        skills = self.home / "skills"
        vh_dir = helpers.copy_skill_tree(skills, "verification-harness", include=("scripts",))
        helpers.copy_skill_tree(skills, "t3-proof-replay", include=("scripts",))
        self.script = vh_dir / "scripts/harness.py"
        self.source = self.work / "note.md"
        self.source.write_bytes(b"one")
        self.proof = self.work / "proof.txt"
        self.proof.write_bytes(b"inspected")
        self.spec = self.work / "input.json"
        self.config = dict(mode="verify", files=["project/note.md"], candidate="one",
                           environment="offline", roots={"project": str(self.work)})

    def start(self):
        self.spec.write_text(json.dumps(self.config), encoding="utf-8")
        result = self.invoke("start", self.spec)
        self.ident = result["id"]
        self.assertEqual(Path(result["folder"]), self.home / "verification-harness/runs" / self.ident)
        self.assertFalse((self.home / "auto-goal").exists())
        return result

    def invoke(self, *args, code=0):
        return helpers.run_cli(self, self.script, *args, cwd=self.work,
                               env={"CODEX_HOME": str(self.home)}, code=code)

    def cmd(self, name, *args, **options):
        return self.invoke(name, self.ident, *args, **options)

    def test_isolated_manual_and_drift(self):
        self.config["independent"] = ["docs"]
        self.start()
        self.assertEqual(self.invoke("plan", self.spec)["adapters"], {})
        for key in ("VH.scope", "VH.docs"):
            self.cmd("verify", key, "fixture", "--author", "A", "--file", self.proof)
            if key == "VH.docs":
                self.cmd("review", key, "fixture", "--reviewer", "self", code=2)
            self.cmd("review", key, "fixture", "--reviewer", "B")
        self.assertTrue(self.cmd("audit")["audit"]["ready"])
        self.proof.write_bytes(b"changed proof")
        self.assertEqual(self.cmd("audit", code=1)["audit"]["checks"]["VH.docs"]["state"], "stale")
        self.source.write_bytes(b"two")
        self.assertTrue(self.cmd("audit", code=1)["audit"]["harness"]["hold"])
        refreshed = self.cmd("harness", self.spec)
        self.assertEqual(len(refreshed["audit"]["pending"]), 2)

    def test_recovery_and_machine_check(self):
        # Requires the real local t3-proof-replay NUnit reader.
        self.config.update(mode="replay", inputs=[str(self.source)], files=["project/Editor/N.cs"],
                           nunit={"editmode": dict(xml="test.xml", receipt="receipt.json", expected=["N.Case"])})
        self.start()
        self.cmd("run", code=1)
        self.assertEqual(self.cmd("run", code=1)["audit"]["checks"]["VH.editmode"]["state"], "replan")
        self.cmd("run", code=2)
        self.cmd("pivot", "VH.editmode", "collect original report and receipt")
        self.cmd("verify", "VH.editmode", "bypass", "--author", "self", "--file", self.proof, code=2)
        xml = self.work / "test.xml"
        xml.write_bytes(b'<test-run result="Passed" total="1" passed="1" failed="0" skipped="0" inconclusive="0"><test-case fullname="N.Case" result="Passed"/></test-run>')
        (self.work / "receipt.json").write_text(json.dumps(dict(candidate="one", platform="editmode",
            environment="offline", exit_code=0, xml_sha256=hashlib.sha256(xml.read_bytes()).hexdigest())))
        result = self.cmd("run")
        self.assertTrue(result["harness"]["last"]["ok"])
        self.assertFalse(self.cmd("audit", code=1)["audit"]["ready"])
        self.cmd("review", "VH.editmode", "fixture only", "--reviewer", "self")
        self.assertTrue(self.cmd("audit")["audit"]["ready"])
        xml.write_bytes(b"<test-run/>")
        self.assertFalse(self.cmd("audit", code=1)["audit"]["ready"])

    def test_replay_cannot_replace_product_verification(self):
        self.start()
        self.config.update(mode="replay", inputs=[str(self.source)], required=["render"],
                           scene=dict(before="before", after="after", total=1, scene=1))
        self.spec.write_text(json.dumps(self.config), encoding="utf-8")
        self.assertIn("cannot change", self.cmd("harness", self.spec, code=2))
        self.assertFalse(self.cmd("audit", code=1)["audit"]["ready"])


if __name__ == "__main__":
    unittest.main()
