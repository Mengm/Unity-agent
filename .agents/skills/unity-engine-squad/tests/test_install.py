"""Exercise setup with fake user homes. Does not contact Google or install binaries."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SETUP = Path(__file__).resolve().parents[1]/"scripts/setup.py"


class Deployment(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)/"Other User"
        self.home.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                        LOCALAPPDATA=str(self.home/"local"), CODEX_HOME=str(self.home/"custom-codex"),
                        CLAUDE_CONFIG_DIR=str(self.home/"custom-claude"), PYTHONDONTWRITEBYTECODE="1")
    def run_setup(self,*argv):
        return subprocess.run([sys.executable,"-B","-X","utf8",str(SETUP),*argv],env=self.env,capture_output=True)

    def test_preview_repeat_upgrade_restore_contents(self):
        self.assertEqual(self.run_setup("install","--dry-run","--components-only").returncode,0)
        self.assertEqual(list(self.home.iterdir()),[])
        self.assertEqual(self.run_setup("install","--components-only").returncode,0)
        agents = self.home/"custom-codex/agents"
        names = {"unity_architect", "unity_developer", "unity_tester", "unity_crash_engineer",
                 "unity_performance_engineer", "unity_rendering_investigator", "unity_vcs_engineer"}
        self.assertEqual({f.stem for f in agents.glob("*.toml")}, names)
        claude = self.home/"custom-claude/agents"
        self.assertEqual({f.stem for f in claude.glob("*.md")}, names)
        for name in names:
            self.assertIn("name: "+name, (claude/(name+".md")).read_text(encoding="utf-8").splitlines())
        sys.path.insert(0,str(SETUP.parent))
        try:
            from setup import native_roles
        finally:
            sys.path.pop(0)
        desc="Available roles:\n"+"\n".join(name+": {\n}" for name in names)
        schema={"name":"spawn_agent","parameters":{"properties":{"agent_type":{"description":desc}}}}
        self.assertEqual(native_roles([{"tools":[schema]}]),names)
        self.assertFalse(native_roles([{"role":"user","text":desc}]))
        for name in names:
            self.assertIn(f'name = "{name}"', (agents/(name+".toml")).read_text(encoding="utf-8"))
        role=self.home/"custom-codex/agents/unity_architect.toml"
        original=role.read_bytes()
        self.assertIn(b"0 changed file",self.run_setup("install","--components-only").stdout)
        self.assertTrue((self.home/".gemini/config/skills/unity-code-review/references/p4-review/csharp-checklist.md").is_file())
        self.assertTrue((self.home/".gemini/config/skills/rdc-cli/SKILL.md").is_file())
        skills = self.home/".agents/skills"
        for team in ("engine", "bugfix", "crash", "performance"):
            entry = skills/f"unity-{team}-squad"
            self.assertTrue((entry/"SKILL.md").is_file())
            self.assertTrue((entry/"agents/openai.yaml").is_file())
        self.assertTrue((skills/"unity-engine-squad/references/shared-workflow.md").is_file())
        self.assertEqual(len(list(skills.rglob("squad.py"))), 2)
        self.assertFalse((skills/"unity-squad-core/SKILL.md").exists())
        self.assertTrue((skills/"unity-squad-core/scripts/workflow.py").is_file())
        script = skills/"unity-engine-squad/scripts/squad.py"
        smoke = subprocess.run([sys.executable, "-B", str(script), "list"], cwd=self.home,
                               env=self.env, capture_output=True)
        self.assertEqual(smoke.returncode, 0, smoke.stderr)
        self.assertEqual(smoke.stdout.strip(), b"[]")
        self.assertEqual(len(list(skills.rglob("components.zip"))), 1)
        bugfix = skills/"unity-bugfix-squad/SKILL.md"
        original_bugfix = bugfix.read_bytes()
        bugfix.write_bytes(b"local bugfix edits")
        role.write_bytes(b"local edits")
        other=self.home/"custom-codex/config.toml"; other.write_bytes(b"custom settings")
        self.assertNotEqual(self.run_setup("install","--components-only").returncode,0)
        self.assertEqual(role.read_bytes(),b"local edits")
        self.assertEqual(bugfix.read_bytes(),b"local bugfix edits")
        upgrade = self.run_setup("install", "--components-only", "--replace")
        self.assertEqual(upgrade.returncode, 0, upgrade.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(bugfix.read_bytes(),original_bugfix)
        copies = (self.home/"custom-codex/unity-engine-squad/backups").glob("*/unity-bugfix-squad/SKILL.md")
        self.assertEqual([p.read_bytes() for p in copies], [b"local bugfix edits"])
        self.assertEqual(role.read_bytes(),original)
        self.assertEqual(other.read_bytes(),b"custom settings")
        backups=list((self.home/"custom-codex/unity-engine-squad/backups").rglob("unity_architect.toml"))
        self.assertEqual([p.read_bytes() for p in backups],[b"local edits"])

    def test_replace_preserves_repository_roles_and_upgrades_packaged_roles(self):
        args = ("install", "--components-only")
        self.assertEqual(self.run_setup(*args).returncode, 0)
        managed = {}
        packaged = {}
        for directory, suffix in (("custom-codex", ".toml"), ("custom-claude", ".md")):
            root = self.home/directory/"agents"
            role = root/("unity_architect"+suffix)
            current = role.read_bytes().replace(b"# Packaged by scripts/squad_release.py\n", b"")
            managed[role] = current + b"\n# newer repository version\n"
            role.write_bytes(managed[role])
            old = root/("unity_developer"+suffix)
            packaged[old] = old.read_bytes()
            old.write_bytes(packaged[old]+b"\n# previous release\n")
        result = self.run_setup(*args, "--replace")
        self.assertEqual(result.returncode, 0, result.stderr)
        for path, data in {**managed, **packaged}.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertIn(b"0 changed file", self.run_setup(*args).stdout)

    def test_reject_credentials_and_preserve_network_mode(self):
        self.assertNotEqual(self.run_setup("network","http://user:pass@invalid.test:1").returncode,0)
        self.assertEqual(self.run_setup("install","--components-only","--proxy","direct").returncode,0)
        self.assertIn(b"0 changed file",self.run_setup("install","--components-only").stdout)
        cfg=self.home/"custom-codex/unity-engine-squad/network.json"
        self.assertIn("direct",cfg.read_text(encoding="utf-8"))
        self.assertEqual(self.run_setup("network","inherit").returncode,0)
        self.assertIn("inherit",cfg.read_text(encoding="utf-8"))


if __name__=="__main__":
    unittest.main(verbosity=2)
