"""Offline tests for the Orca finder. No Orca process or real Bot is used."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import install_bot_skill as finder
import install_links as links


class BotProtocol(unittest.TestCase):
    def test_goal_protocol_and_receipt(self):
        root = Path(__file__).resolve().parents[1]
        protocol = (root / "tools/jnpm-adapter/protocol/orca-host.md").read_text(encoding="utf-8")
        self.assertIn("/goal", protocol)
        self.assertIn("AskUserQuestion", protocol)
        self.assertNotIn("needs_approval", protocol)
        example = protocol.split("<原标记> ", 1)[1].splitlines()[0]
        self.assertEqual({"status", "result", "summary"}, set(json.loads(example)))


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

        self.assertIn("shared first", body)
        self.assertEqual(Path(lookup("t3", "--name", "jnpm-cli")[0]["path"]),
                         finder.ROOT / ".agents/skills/jnpm-cli/SKILL.md")
        self.assertEqual(lookup("t3", "--keywords", "only-by-name"), [])
        self.assertEqual(lookup("t3", "--name", "only-by-name")[0]["name"], "only-by-name")
        self.workspace.rename(self.home / "moved")
        self.assertEqual(Path(lookup("shared", "--name", "jnpm-cli")[0]["path"]),
                         finder.ROOT / ".agents/skills/jnpm-cli/SKILL.md")
        settings = self.home / ".agents/find-local-skill.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps(dict(repository=str(finder.ROOT), excluded_names=["jnpm-cli"])))
        self.assertEqual(lookup("shared", "--name", "jnpm-cli"), [])

    def test_business_terms(self):
        def names(*words):
            result = subprocess.check_output([*finder.command(self.workspace), "t3", "--keywords", *words],
                                             env=self.env, encoding="utf-8", timeout=30)
            return [item["name"] for item in json.loads(result)]

        for words in [("内网包体链接",), ("内网", "包体", "链接"), ("内网、包体、链接",)]:
            with self.subTest(words=words):
                self.assertTrue({"download-run-pc-zip", "adp-issue-analysis"} <= set(names(*words)))
        self.assertIn("download-run-pc-zip", names("包体下载"))
        for term in ("ADP 独立文件".split(), ["BuildSVT.log"], ["ADP", "资源清单"], ["ADP", "Manifest"]):
            with self.subTest(term=term):
                self.assertEqual("adp-issue-analysis", names(*term)[0])
        self.assertIn("alfred-issue-analysis", names("打包流程"))
        self.assertIn("jnfs-package-inspect", names("资源入包"))
        for words in [("异步读取失败",), ("文件读取失败", "请求长度")]:
            with self.subTest(words=words):
                self.assertTrue({"jnfs-package-inspect", "jnfs-unpack"}.isdisjoint(names(*words)))
        for words in [("TextureStack", "BuildSVT.log"), ("Virtual Texturing",), ("Granite", "GTP"),
                      ("SVT",), (".gtp",), (".gts",)]:
            with self.subTest(words=words):
                self.assertEqual(names(*words)[:1], ["jnfs-package-inspect"])

    def test_engine_queries(self):
        queries = {
            "红绿验证": "unity-engine-test",
            "回归测试": "unity-engine-test",
            "Unity NativeTests": "unity-engine-test",
            "修复 竞态 红绿验证": "unity-engine-test",
            "方案评审": "unity-plan-review",
            "Unity 方案评审": "unity-plan-review",
            "并发 死锁": "unity-plan-review",
            "代码评审": "unity-code-review",
            "Unity 代码评审": "unity-code-review",
            "性能对比": "analysis-profiler-data",
            "并行提交": "unity-parallel-submit-pass",
            "GPU 挂起": "unity-gpu-hang-diagnosis",
            "设备丢失": "unity-gpu-hang-diagnosis",
            "Device Lost": "unity-gpu-hang-diagnosis",
        }
        for words, expected in queries.items():
            with self.subTest(words=words):
                raw = subprocess.check_output(
                    [*finder.command(self.workspace), "shared", "--keywords", *words.split()],
                    env=self.env, encoding="utf-8", timeout=30)
                self.assertEqual([hit["name"] for hit in json.loads(raw)][:1], [expected])

    def test_finder_without_site_packages(self):
        # Exercise the real standalone entry point without installing dependencies.
        import yaml
        script = finder.ROOT / ".agents/skills/find-local-skill/scripts/find_local_skill.py"
        command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(script),
                   "--keywords", "红绿验证"]
        missing = subprocess.run(command, env=self.env, capture_output=True, timeout=30)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn(b"requires PyYAML", missing.stderr)
        deps = self.home / ".agents/find-local-skill-deps/yaml"
        shutil.copytree(Path(yaml.__file__).parent, deps, ignore=shutil.ignore_patterns("__pycache__"))
        hits = json.loads(subprocess.check_output(command, env=self.env, timeout=30))
        self.assertEqual(hits[0]["name"], "unity-engine-test")

    def test_shadowing_policy_and_scope(self):
        shared = self.home / ".agents/skills"
        for rel in ["tools/orca/find_skill.py", ".agents/skills/find-local-skill/scripts/find_local_skill.py"]:
            (self.home / rel).parent.mkdir(parents=True)
            shutil.copyfile(finder.ROOT / rel, self.home / rel)

        def add(root, name, text, extra=""):
            entry = root / name / "SKILL.md"
            entry.parent.mkdir()
            entry.write_text(f"---\nname: {name}\ndescription: {text}\n{extra}\n---\n", encoding="utf-8")
            return entry

        def query(*terms, scope="t3", warning=False):
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", self.home / "tools/orca/find_skill.py",
                                     "--workspace", self.workspace, scope, *terms], env=self.env,
                                    capture_output=True, encoding="utf-8", check=True, timeout=30)
            if warning:
                self.assertIn("incomplete", result.stderr)
            else:
                self.assertEqual(result.stderr, "")
            return [(hit["name"], Path(hit["path"])) for hit in json.loads(result.stdout)]

        package = add(self.project, "package", "切换 file: 本地依赖")
        self.assertEqual(query("--keywords", "本地依赖"), [("package", package)])
        add(self.project, "manual", "仅手动 file: 本地依赖", "disable-model-invocation: true")
        self.assertEqual(query("--keywords", "本地依赖"), [("package", package)])
        same = add(shared, "same", "topic")
        add(self.project, "same", "topic shadow")
        fallback = add(self.project, "fallback", "topic other")
        only = add(shared, "only", "topic")
        add(self.project, "aaa", "topic")
        self.assertEqual(query("--name", "SAME"), [("same", same)])
        self.assertEqual(query("--keywords", "shadow"), [])
        self.assertEqual(query("--keywords", "topic", "other"),
                         [("fallback", fallback), ("only", only), ("same", same)])
        self.assertEqual(query("--name", "fallback", scope="shared"), [])
        embedded = add(shared, "archive", "CompileXYZ.log")
        standalone = add(shared, "diagnose", "分析XYZ调用栈")
        project = add(self.project, "analysis", "XYZ")
        self.assertEqual(query("--keywords", "xyz"),
                         [("diagnose", standalone), ("archive", embedded), ("analysis", project)])
        for name in ["claude-only", "codex-only"]:
            path = add(shared, name, "private", "disable-model-invocation: true" if name == "claude-only" else "")
            if name == "codex-only":
                (path.parent / "agents").mkdir()
                (path.parent / "agents/openai.yaml").write_text("policy:\n  allow_implicit_invocation: false")
            add(self.project, name, "private")
            self.assertEqual(query("--name", name), [(name, path)])
        self.assertEqual(query("--keywords", "private"), [])
        rules = self.project.parents[1] / ".codex/config.toml"
        rules.parent.mkdir()
        rules.write_text(f"[[skills.config]]\npath = '{same.as_posix()}'\nenabled = false\n"
                         "[[skills.config]]\nname = 'fallback'\nenabled = false\n", encoding="utf-8")
        self.assertEqual(query("--name", "same"), [])
        self.assertEqual(query("--name", "fallback"), [])
        self.assertEqual(query("--keywords", "shadow"), [])
        settings = self.home / ".agents/find-local-skill.json"
        settings.write_text(json.dumps(dict(repository=str(self.home), excluded_names=["only"])))
        add(self.project, "only", "shadow")
        self.assertEqual(query("--name", "only"), [])
        self.assertEqual(query("--keywords", "shadow"), [])
        add(shared, "broken", "[")
        add(self.project, "broken", "shadow")
        self.assertEqual(query("--name", "broken", warning=True), [])
        (shared / "broken/SKILL.md").write_text("---\nname: broken\ndescription: repaired\n---\n")
        add(self.project, "bad", "[")
        self.assertEqual(query("--name", "missing", warning=True), [])
        self.assertEqual(query("--name", "same", scope="shared"), [("same", same)])

    @unittest.skipUnless(os.name == "nt", "Windows setup")
    def test_setup_preview_apply_check_and_stale_entry(self):
        agents = self.home / ".claude/agents"
        # Keep the batch entry point under test without touching real logins.
        tools = self.home / "mock tools"
        tools.mkdir()
        self.env["PATH"] = str(tools) + os.pathsep + self.env["PATH"]
        (tools / "bytedcli.cmd").write_text(
            '@echo off\nif not "%*"=="--no-auto-upgrade --site cn --json auth status" exit /b 2\n'
            'echo {"status":"success","data":{"authenticated":true}}\n')
        lark = tools / "lark-cli.cmd"
        lark.write_text('@echo off\nif not "%*"=="auth status --json --verify" exit /b 2\n'
                        'echo {"identity":"user","verified":true,"identities":{"user":'
                        '{"status":"ready","tokenStatus":"valid","scope":"docx:document:readonly"}}}\n')

        def setup(*args, expected=0):
            result = subprocess.run([self.env["COMSPEC"], "/d", "/c", str(finder.ROOT / "setup.bat"), *args],
                                    env=self.env, cwd=self.home, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, expected, (result.stdout, result.stderr))
            return result.stdout

        try:
            self.assertIn(b"bytedcli", setup())
            self.assertFalse(self.skill.target.exists())
            self.assertIn(b"Verified Feishu user", setup("--apply"))
            setup("--check")
            self.assertEqual(self.skill.state(), "Current")
            (self.skill.target / "SKILL.md").write_text("old")
            setup("--check", expected=1)
            setup("--apply")
            self.assertEqual(self.skill.state(), "Current")
            lark.write_text('@echo off\necho {"error":{"type":"config","subtype":"not_configured"}} 1>&2\nexit /b 3\n')
            setup("--check", expected=1)
            setup("--check", "--skip-cli")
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
