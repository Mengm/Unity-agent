"""Offline tests for the Orca finder. No Orca process or real Bot is used."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import install_bot_skill as finder
import install_links as links


class BotFinder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.bot = self.home / ".orca/bots/custom-folder"
        self.bot.mkdir(parents=True)
        self.config = self.bot / "bot.json"
        self.config.write_text(json.dumps(dict(name="测试 Bot", id="local", agent="claude")))
        self.workspace = self.home / "T3 测试's project"
        self.project = self.workspace / "Project-T3/.claude/skills"
        for name in ["issue-detail", "jnpm-cli", "only-by-name"]:
            folder = self.project / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: sample\ndisable-model-invocation: true\n---\n")
        (self.project / "jnpm-cli/scripts").mkdir()
        (self.project / "jnpm-cli/scripts/jnpm_cli.py").touch()
        (self.workspace / "AGENTS.md").touch()
        self.env = dict(os.environ, USERPROFILE=str(self.home), HOME=str(self.home),
                        CODEX_HOME=str(self.home / ".codex"), CLAUDE_CONFIG_DIR="",
                        JNPM_LOOP_WORKSPACE=str(self.workspace), JNPM_ORCA_BOT="测试 Bot")
        self.skill = finder.BotSkill(self.bot, finder.render(self.workspace))

    def test_bot_identity_and_duplicates(self):
        self.assertIsNone(finder.bot_home(self.home, "other"))
        self.assertEqual(finder.bot_home(self.home, "测试 Bot", "local"), self.bot)
        with self.assertRaisesRegex(ValueError, "matching local"):
            finder.bot_home(self.home, "测试 Bot", "other")
        other = self.bot.parent / "other"
        other.mkdir()
        (other / "bot.json").write_bytes(self.config.read_bytes())
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            finder.bot_home(self.home, "测试 Bot")

    def test_upgrade_backup_and_preserve_unrelated_files(self):
        self.skill.install()
        self.skill.install()
        self.assertFalse(list(self.bot.glob("*backup-*")))
        old = self.skill.target / "SKILL.md"
        old.write_text("previous")
        self.skill.install()
        self.assertEqual(next(self.bot.glob("*backup-*/SKILL.md")).read_text(), "previous")
        (self.skill.target / "personal.txt").touch()
        with self.assertRaisesRegex(ValueError, "unexpected files"):
            self.skill.install()

    def test_rollback(self):
        self.skill.target.mkdir(parents=True)
        old = self.skill.target / "SKILL.md"
        old.write_text("previous")
        rename = Path.rename

        def fail_publish(src, dst):
            if src.parent.name.startswith(".finder-"):
                raise OSError("publish failed")
            return rename(src, dst)

        with patch.object(Path, "rename", fail_publish), self.assertRaisesRegex(OSError, "publish failed"):
            self.skill.install()
        self.assertEqual(old.read_text(), "previous")

    def test_generated_command_scopes_and_exclusions(self):
        body = self.skill.files["SKILL.md"]
        line = next(line for line in body.splitlines() if " --workspace " in line)
        command = shlex.split(line.split(" t3 --keywords")[0])
        self.assertEqual(command, finder.command(self.workspace))

        def lookup(*args):
            return json.loads(subprocess.check_output([*command, *args], env=self.env, cwd=self.home,
                                                       encoding="utf-8", timeout=30))

        self.assertEqual(Path(lookup("t3", "--name", "jnpm-cli")[0]["path"]), self.project / "jnpm-cli/SKILL.md")
        self.assertEqual(lookup("t3", "--keywords", "only-by-name"), [])
        self.assertEqual(lookup("t3", "--name", "only-by-name")[0]["name"], "only-by-name")
        self.workspace.rename(self.home / "moved")
        self.assertEqual(Path(lookup("shared", "--name", "jnpm-cli")[0]["path"]),
                         finder.ROOT / ".agents/skills/jnpm-cli/SKILL.md")
        settings = self.home / ".agents/find-local-skill.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps(dict(repository=str(finder.ROOT), excluded_names=["jnpm-cli"])))
        self.assertEqual(lookup("shared", "--name", "jnpm-cli"), [])

    @unittest.skipUnless(os.name == "nt", "Windows setup")
    def test_setup_preview_apply_check_and_stale_entry(self):
        agents = self.home / ".claude/agents"

        def setup(*args, expected=0):
            result = subprocess.run([self.env["COMSPEC"], "/d", "/c", str(finder.ROOT / "setup.bat"), *args],
                                    env=self.env, cwd=self.home, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, expected, (result.stdout, result.stderr))

        try:
            setup()
            self.assertFalse(self.skill.target.exists())
            setup("--apply")
            setup("--check")
            self.assertEqual(self.skill.state(), "Current")
            (self.skill.target / "SKILL.md").write_text("old")
            setup("--check", expected=1)
            setup("--apply")
            self.assertEqual(self.skill.state(), "Current")
        finally:
            if links.matches(agents, finder.ROOT / ".claude/agents"):
                agents.rmdir()

    @unittest.skipUnless(os.name == "nt", "NTFS junctions")
    def test_live_check_requires_installed_skill_and_orca_link(self):
        from _winapi import CreateJunction
        status = dict(name="测试 Bot", bot="local", workspace=str(self.workspace), status="ready")
        host = SimpleNamespace(main=lambda argv: status)
        with (patch.dict(sys.modules, orca_host=host), patch.object(Path, "home", return_value=self.home),
              patch.object(finder, "probe") as probe):
            with self.assertRaisesRegex(ValueError, "Missing or outdated"):
                links.main(["--check-bot"])
            self.assertFalse(self.skill.target.exists())
            self.skill.install()
            with self.assertRaisesRegex(ValueError, "Orca-managed"):
                links.main(["--check-bot"])
            probe.assert_not_called()
            alias = self.bot / ".claude/skills"
            alias.parent.mkdir()
            CreateJunction(str(self.bot / "skills"), str(alias))
            try:
                self.assertEqual(links.main(["--check-bot"]), 0)
                probe.assert_called_once_with(self.workspace)
            finally:
                alias.rmdir()

    @unittest.skipUnless(os.name == "nt", "NTFS junctions")
    def test_refuse_redirected_skills(self):
        from _winapi import CreateJunction
        parent = self.bot / "skills"
        CreateJunction(str(self.project), str(parent))
        try:
            with self.assertRaisesRegex(ValueError, "redirected"):
                self.skill.install()
        finally:
            parent.rmdir()
