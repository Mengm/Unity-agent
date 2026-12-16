"""Windows junction lifecycle and client configuration tests. Uses temporary homes only."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import generate_agents as gen
import install_links as links


class Clients(unittest.TestCase):
    def test_role_sets_and_policies(self):
        roles = gen.read_roles()
        outputs = dict(gen.outputs(roles, False))
        for client in (".gemini", "antigravity"):
            agents = gen.ROOT / client / "agents"
            names = {p.stem for p in outputs if p.parent == agents}
            self.assertEqual(names, set(roles) | (set(gen.client_agents.SPECIALISTS)
                                                  if client == "antigravity" else set()))
            for name in names:
                path = agents / (name + ".md")
                meta, body = gen.document(path)
                self.assertEqual(meta["name"], name)
                self.assertEqual(meta["model"], "inherit")
                self.assertEqual(path.read_text(encoding="utf-8"), outputs[path])
                if name in roles:
                    for skill in roles[name][0].get("skills", {}):
                        self.assertIn("- " + skill + "：", body)
                elif client == "antigravity":
                    self.assertEqual(meta["commandExecutionPolicy"], "off")
                    self.assertNotIn("run_command", meta["tools"])
                    self.assertNotIn("skills", meta)
                    for skill in gen.client_agents.SPECIALISTS[name]:
                        self.assertIn(skill, body)
                if name not in roles or roles[name][0].get("skills"):
                    self.assertIn(".agents/skills/<技能名>/", body)

    @patch.dict(os.environ, CODEX_HOME="", CLAUDE_CONFIG_DIR="")
    def test_claude_read_only_roles_are_client_specific(self):
        roles = gen.read_roles()
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            outputs = dict(gen.outputs(roles, True))
        for name in ('unity_reviewer', 'unity_goal_setter'):
            with self.subTest(role=name):
                relative = Path('.claude/agents') / f'{name}.md'
                role = gen.ROOT / relative
                self.assertEqual({p for p in outputs if p.stem == name}, {role, Path(tmp) / relative})
                self.assertEqual(role.read_text(encoding='utf-8'), outputs[role])
                self.assertEqual(outputs[role], outputs[Path(tmp) / relative])
                meta, _ = gen.document(role)
                self.assertEqual(meta['tools'], ['Read', 'Grep', 'Glob'])
                self.assertNotIn('permissionMode', meta)
                self.assertIn(gen.MARKER + f'claude/{name}.md', outputs[role])

    def test_goal_setter_embeds_daily_skill_only_in_the_readonly_setter(self):
        skill, method = gen.document(gen.SKILLS / 'goal-setter/SKILL.md')
        self.assertEqual(skill['name'], 'goal-setter')
        self.assertNotIn('model', skill)
        meta, body = gen.document(gen.ROOT / '.claude/agents/unity_goal_setter.md')
        self.assertEqual(meta['model'].split('/')[-1], 'gpt-6.3-astra')
        self.assertEqual(meta['effort'], 'high')
        self.assertEqual(body.count(method), 1)
        self.assertNotIn(method, gen.claude_readonly('unity_reviewer')[1])

    def test_skill_entrypoints_are_independent(self):
        self.assertEqual(set(links.USER_SKILLS), {'bytedance-auth', 'bytedance-codebase', 'find-local-skill', 'goal-setter'})
        self.assertFalse((gen.ROOT / ".claude/commands/unity-squad.md").exists())
        for name in links.RETIRED:
            self.assertFalse((gen.SKILLS / name / "SKILL.md").exists())

    def test_minimal_role_routes(self):
        roles = gen.read_roles()
        outputs = dict(gen.outputs(roles, False))
        self.assertEqual({path.parent.relative_to(gen.ROOT).as_posix() for path in outputs},
                         {'.codex/agents', '.claude/agents', '.gemini/agents', 'antigravity/agents'})
        for meta, body in roles.values():
            self.assertFalse(meta.get("skills") or meta.get("optional_skills"))
            for client in ("codex", "claude", "gemini", "antigravity"):
                self.assertEqual(gen.instructions(meta, body, client, False), body)


@unittest.skipUnless(os.name == "nt", "NTFS junctions")
class Junctions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.a = self.home / "skills/codebase-design"
        self.b = self.home / "skills/rdc-cli"
        self.pairs = [(p, links.SKILLS / p.name) for p in (self.a, self.b)]
        self.a.mkdir(parents=True)
        (self.a / "local.txt").write_text("keep")
        self.addCleanup(self.detach)

    def detach(self):
        for dst, src in self.pairs:
            if links.matches(dst, src):
                dst.rmdir()

    @patch.dict(os.environ, CODEX_HOME="", CLAUDE_CONFIG_DIR="")
    def test_discovery_and_legacy_migration(self):
        from _winapi import CreateJunction
        expected = set(links.USER_SKILLS)
        pairs = list(links.layout(self.home))
        roots = links.skill_dirs(self.home)
        aliases = self.home / ".codex/skills"
        for folder in (*roots, aliases):
            self.assertEqual({dst.name for dst, _ in pairs if dst.parent == folder},
                             set() if folder == aliases else expected)
            folder.mkdir(parents=True)
            CreateJunction(str(links.SKILLS / "rdc-cli"), str(folder / "rdc-cli"))
        (aliases / ".system").mkdir()
        CreateJunction(str(self.a), str(aliases / "personal"))
        retire = list(links.obsolete(self.home, pairs))
        self.assertEqual(len(retire), 4)
        links.install(self.home, [], retire)
        self.assertEqual(list(links.obsolete(self.home, pairs)), [])
        self.assertTrue((aliases / ".system").is_dir())
        self.assertTrue(links.matches(aliases / "personal", self.a))
        self.assertEqual(len(list(self.home.glob("Unity-agent-links-*/**/rdc-cli"))), 4)

    @patch.dict(os.environ, CODEX_HOME="", CLAUDE_CONFIG_DIR="")
    def test_retire_only_our_dangling_junctions(self):
        from _winapi import CreateJunction
        folder = links.skill_dirs(self.home)[0]
        folder.mkdir(parents=True)
        local = folder / "unity-engine-squad"
        local.mkdir()
        foreign = folder / "unity-performance-squad"
        CreateJunction(str(self.a), str(foreign))
        old = folder / "unity-squad-core"
        with patch.object(links, "SKILLS", self.home / "checkout"):
            target = links.SKILLS / old.name
            target.mkdir(parents=True)
            CreateJunction(str(target), str(old))
            target.rmdir()
            self.assertFalse(old.exists())
            self.assertEqual(list(links.obsolete(self.home, [])), [(old, target)])
            links.install(self.home, [], [(old, target)])
            self.assertFalse(os.path.lexists(old))
        self.assertTrue(local.is_dir())
        self.assertTrue(links.matches(foreign, self.a))
        self.assertEqual((self.a / "local.txt").read_text(), "keep")
        foreign.rmdir()

    def test_setup_without_bot_only_installs_claude_agents(self):
        config = self.home / "Claude profile"
        agents = config / "agents"
        source = links.ROOT / ".claude/agents"
        personal = config / "skills/personal/SKILL.md"
        personal.parent.mkdir(parents=True)
        personal.write_text("keep")
        env = dict(os.environ, USERPROFILE=str(self.home), CLAUDE_CONFIG_DIR=str(config), JNPM_ORCA_BOT="")

        def setup(*args, expected=0):
            result = subprocess.run([env['COMSPEC'], '/d', '/c', str(links.ROOT / 'setup.bat'), *args],
                                    cwd=self.home, env=env, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, expected, (result.stdout, result.stderr))

        try:
            setup()
            setup('--check', '--skip-cli', expected=1)
            setup('--apply', '--adopt', expected=2)
            self.assertFalse(os.path.lexists(agents))
            setup('--apply', '--skip-cli')
            setup('--check', '--skip-cli')
            setup('--apply', '--skip-cli')
            self.assertTrue(links.matches(agents, source))
            self.assertEqual({p.stem for p in agents.glob('*.md')}, gen.ROLES | {'unity_reviewer', 'unity_goal_setter'})
            self.assertEqual(personal.read_text(), 'keep')
            self.assertFalse((self.home / '.codex').exists())
            self.assertFalse((self.home / '.gemini').exists())
        finally:
            if links.matches(agents, source):
                agents.rmdir()

    @patch.dict(os.environ, CLAUDE_CONFIG_DIR='')
    def test_claude_only_never_adopts_or_archives(self):
        agents = self.home / '.claude/agents'
        agents.mkdir(parents=True)
        existing = agents / 'unity_architect.md'
        existing.write_text('custom')
        with patch.object(Path, 'home', return_value=self.home), patch.object(links, 'obsolete', side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, 'left unchanged'):
                links.main(['--claude-agents', '--install'])
        self.assertEqual(existing.read_text(), 'custom')
        self.assertFalse(links.linked(agents))

    def test_claude_only_rejects_incomplete_roster(self):
        source = self.home / 'checkout/.claude/agents'
        source.mkdir(parents=True)
        with patch.object(links, 'ROOT', self.home / 'checkout'), self.assertRaisesRegex(ValueError, 'outdated role'):
            links.claude_agents(self.home)

    def test_adopt_repair_repeat(self):
        plan = list(links.inspect(self.home, self.pairs))
        self.assertEqual([p[2] for p in plan], [True, False])
        links.install(self.home, plan)
        self.assertEqual(list(links.inspect(self.home, self.pairs)), [])
        self.b.rmdir()
        links.install(self.home, list(links.inspect(self.home, self.pairs)))
        self.assertTrue(links.matches(*self.pairs[1]))
        self.assertEqual(next(self.home.glob("Unity-agent-links-*/skills/*/local.txt")).read_text(), "keep")

    def test_rollback(self):
        from _winapi import CreateJunction
        def fail_second(src, dst):
            if Path(dst) == self.b:
                raise OSError("injected failure")
            CreateJunction(src, dst)
        old = self.home / "old"
        CreateJunction(str(links.SKILLS / "rdc-cli"), str(old))
        with patch("_winapi.CreateJunction", fail_second), self.assertRaisesRegex(OSError, "injected"):
            links.install(self.home, list(links.inspect(self.home, self.pairs)), [(old, links.SKILLS / "rdc-cli")])
        self.assertTrue(links.matches(old, links.SKILLS / "rdc-cli"))
        self.assertEqual((self.a / "local.txt").read_text(), "keep")
        self.assertFalse(self.b.exists())

    def test_preserve_unrelated_agents(self):
        dst = self.home / "agents"
        dst.mkdir()
        (dst / "personal.md").touch()
        with self.assertRaisesRegex(ValueError, "unrelated agents"):
            list(links.inspect(self.home, [(dst, links.ROOT / ".gemini/agents")]))


if __name__ == "__main__":
    unittest.main()
