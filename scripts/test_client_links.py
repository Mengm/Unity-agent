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
            self.assertEqual(names, set(roles) | (set(gen.squad_release.SPECIALISTS)
                                                  if client == "antigravity" else set()))
            for name in names:
                path = agents / (name + ".md")
                meta, body = gen.document(path)
                self.assertEqual(meta["name"], name)
                self.assertEqual(meta["model"], "inherit")
                self.assertEqual(path.read_text(encoding="utf-8"), outputs[path])
                if name in roles:
                    for skill in roles[name][0]["skills"]:
                        self.assertIn("- " + skill + "：", body)
                elif client == "antigravity":
                    self.assertEqual(meta["commandExecutionPolicy"], "off")
                    self.assertNotIn("run_command", meta["tools"])
                    self.assertNotIn("skills", meta)
                    for skill in gen.squad_release.SPECIALISTS[name]:
                        self.assertIn(skill, body)
                self.assertIn(".agents/skills/<技能名>/", body)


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

    def test_acp_repository_and_portable_paths(self):
        import sys
        from _winapi import CreateJunction
        with patch.object(sys, "path", [str(links.SKILLS / "unity-squad-core/scripts"), *sys.path]):
            from runtime import acp_skills
        self.assertEqual(acp_skills(self.home), self.home / "skills")
        CreateJunction(str(links.ROOT / "antigravity/agents"), str(self.home / "agents"))
        self.assertEqual(acp_skills(self.home), links.SKILLS)
        for skill in gen.squad_release.ACP_FILES:
            self.assertTrue((acp_skills(self.home) / skill / "SKILL.md").is_file())

    def test_adopt_repair_repeat(self):
        plan = list(links.inspect(self.home, self.pairs))
        self.assertEqual([p[2] for p in plan], [True, False])
        links.install(self.home, plan)
        self.assertEqual(list(links.inspect(self.home, self.pairs)), [])
        self.b.rmdir()
        links.install(self.home, list(links.inspect(self.home, self.pairs)))
        self.assertTrue(links.matches(*self.pairs[1]))
        self.assertEqual(next(self.home.glob("Unity-agent-links-*/skills/*/local.txt")).read_text(), "keep")

    def test_acp_line_endings_only(self):
        import sys
        sys.path.insert(0, str(links.SKILLS / "unity-engine-squad/scripts"))
        try:
            from setup import installed_file_matches
        finally:
            sys.path.pop(0)
        links.install(self.home, list(links.inspect(self.home, self.pairs)))
        name = "skills/codebase-design/SKILL.md"
        raw = (self.home / name).read_bytes().replace(b"\r\n", b"\n")
        self.assertTrue(installed_file_matches("agy", self.home, name, raw))
        self.assertTrue(installed_file_matches("agy", self.home, name, raw.replace(b"\n", b"\r\n")))
        self.assertFalse(installed_file_matches("agy", self.home, name, raw + b"changed"))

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
