import json
import os
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import claude
from test_preview import issue


class ClaudeLoopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "本地 T3"
        (self.root / "Project-T3").mkdir(parents=True)
        self.owner = 77
        self.rows = [issue(30101, 2), issue(30102, 3), issue(30103, 3), issue(30104, None)]
        self.directory = self.home / ".unity-agent/jnpm-loop"
        self.loop = claude.Loop(self.directory, self.root, self.call)

    def call(self, args, **kwargs):
        self.assertEqual(args[0], "call")
        if args[1] == "getCurrentUser":
            data = {"id": self.owner}
        elif args[1] == "getIssuePriorities":
            data = [{"id": 2, "fullName": "普通"}, {"id": 3, "fullName": "高"}]
        else:
            self.assertEqual("searchIssues", args[1])
            data = {"total": len(self.rows), "entities": self.rows}
        return {"ok": True, "data": data}

    def test_scan_accepts_equivalent_state_directory(self):
        # preview returns a resolved path, including expanded Windows 8.3 names.
        alias = self.root / ".." / ".unity-agent" / "jnpm-loop"
        loop = claude.Loop(alias, self.root, self.call)
        scan = loop.scan()
        self.assertEqual(4, scan["pendingCount"])
        self.assertTrue(loop.path.samefile(scan["database"]))
        self.assertEqual(0, self.loop.scan()["added"])

    def test_offline_subprocess_uses_repo_cli_from_other_directory(self):
        (self.root / "AGENTS.md").touch()
        self.assertFalse((self.root / "Project-T3/.claude").exists())
        repo = self.home / "Unity agent"
        adapter = repo / "tools/jnpm-adapter"
        adapter.mkdir(parents=True)
        for source in Path(claude.__file__).parent.glob("*.py"):
            shutil.copyfile(source, adapter / source.name)
        cli = repo / ".agents/skills/jnpm-cli/scripts/jnpm.py"
        cli.parent.mkdir(parents=True)
        cli.write_text('''import json, os, sys
from pathlib import Path
assert Path.cwd() == Path(os.environ["JNPM_LOOP_WORKSPACE"]) / "Project-T3"
assert sys.argv[1] == "call"
responses = {"getCurrentUser": {"id": 77},
             "getIssuePriorities": [{"id": 3, "fullName": "高"}],
             "searchIssues": {"total": 1, "entities": [%r]}}
print(json.dumps({"ok": True, "data": responses[sys.argv[2]]}))
''' % issue(30222, 3), encoding="utf-8")
        env = dict(os.environ, USERPROFILE=str(self.home), HOME=str(self.home),
                   JNPM_LOOP_WORKSPACE=str(self.root))

        def run(*args):
            return json.loads(subprocess.check_output(
                [sys.executable, "-B", "-X", "utf8", str(adapter / "claude.py"), *args], env=env,
                cwd=self.home, encoding="utf-8", timeout=30))

        scan = run("scan")
        self.assertEqual([30222], [item["issue"] for item in scan["pending"]])
        self.assertTrue(Path(scan["database"]).is_relative_to(self.directory))
        self.assertEqual(0, run("scan")["added"])

    def test_scan_rejects_changed_account(self):
        self.owner = 88
        self.rows = []
        with self.assertRaisesRegex(ValueError, "account changed"):
            self.loop.scan()
