"""Windows junction lifecycle and client configuration tests. Uses temporary homes only."""

import os
from pathlib import Path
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
    def test_claude_reviewer_is_read_only_and_client_specific(self):
        roles = gen.read_roles()
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            outputs = dict(gen.outputs(roles, True))
        reviewer = gen.ROOT / ".claude/agents/unity_reviewer.md"
        matches = {p for p in outputs if p.stem == "unity_reviewer"}
        self.assertEqual(matches, {reviewer, Path(tmp) / ".claude/agents/unity_reviewer.md"})
        self.assertEqual(reviewer.read_text(encoding="utf-8"), outputs[reviewer])
        meta, _ = gen.document(reviewer)
        self.assertEqual(meta["tools"], ["Read", "Grep", "Glob"])
        self.assertNotIn("permissionMode", meta)
        self.assertIn(gen.MARKER + "claude/unity_reviewer.md", outputs[reviewer])

    def test_unity_squad_is_explicit_and_project_scoped(self):
        import yaml

        source = gen.SKILLS / "unity-squad"
        for entry in (source / "SKILL.md", gen.ROOT / ".claude/commands/unity-squad.md"):
            meta, body = gen.document(entry)
            self.assertIs(meta["disable-model-invocation"], True)
            self.assertIn("$ARGUMENTS", body)
        policy = yaml.safe_load((source / "agents/openai.yaml").read_text(encoding="utf-8"))
        self.assertIs(policy["policy"]["allow_implicit_invocation"], False)
        self.assertNotIn("unity-squad", links.USER_SKILLS)

    def test_minimal_role_routes(self):
        roles = gen.read_roles()
        for name, (meta, body) in roles.items():
            self.assertFalse(meta.get("skills") or meta.get("optional_skills"))
            path = gen.ROOT / "bots" / (name + ".md")
            self.assertEqual(path.read_text(encoding="utf8").split("\n\n", 1)[1].strip(), body)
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
    def test_six_skills_and_legacy_migration(self):
        from _winapi import CreateJunction
        expected = {"bytedance-auth", "bytedance-codebase", "unity-bugfix-squad",
                    "unity-crash-squad", "unity-engine-squad", "unity-performance-squad"}
        pairs = list(links.layout(self.home))
        roots = links.skill_dirs(self.home)
        aliases = self.home / ".codex/skills"
        for folder in (*roots, aliases):
            self.assertEqual({dst.name for dst, _ in pairs if dst.parent == folder},
                             set() if folder == aliases else expected | {"unity-squad-core"})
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
