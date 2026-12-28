import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
SKILLS = SKILL.parent
FILES = {
    "alfred": ("alfred-issue-analysis", "alfred.credential.json"),
    "adp": ("download-install-apk", "adp.credential.json"),
    "jnpm": ("jnpm-cli", "jnpm.credential.json"),
}


def copy_skills(target):
    shutil.copytree(SKILL, target / "jnpm-cli",
                    ignore=shutil.ignore_patterns("__pycache__", ".local", "tests", "*.credential.json"))
    for service, (folder, _) in FILES.items():
        (target / folder).mkdir(parents=True, exist_ok=True)


class Credentials(unittest.TestCase):
    def test_plaintext_skill_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / "source", root / "destination"
            skills = first / "skills"
            copy_skills(skills)
            empty_home = root / "empty-home"
            empty_home.mkdir()

            def run(skills, *args, success=True):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", str(skills / "jnpm-cli/scripts/jnpm.py"), *args],
                    cwd=root, input="", capture_output=True, encoding="utf-8", timeout=30,
                    env=dict(os.environ, USERPROFILE=str(empty_home), HOME=str(empty_home), JNPM_TOKEN="ignored"),
                )
                self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
                self.assertNotIn("fixture-secret", result.stdout + result.stderr)
                return result.stdout + result.stderr

            self.assertIn("jnpm missing", run(skills, "credentials", "status"))
            self.assertIn("AUTH_OR_CONFIG_ERROR", run(skills, "call", "getCurrentUser", "--args-json", "{}", success=False))
            self.assertIn("Use an interactive terminal", run(skills, "credentials", "set", "jnpm", success=False))
            for service in ("jnpm", "alfred", "adp"):
                path = root / (service + ".txt")
                value = "fixture-secret-" + service
                if service == "alfred":
                    value = base64.b64encode(("fixture:" + value).encode()).decode()
                path.write_text(value, encoding="utf-8")
                run(skills, "credentials", "set", service, "--from-file", str(path))
            self.assertEqual(run(skills, "credentials", "status").count("configured"), 3)
            records = {
                "jnpm": {"token": "fixture-secret-jnpm"},
                "alfred": {"username": "fixture", "token": "fixture-secret-alfred"},
                "adp": {"token": "fixture-secret-adp"},
            }
            for service, (folder, name) in FILES.items():
                path = skills / folder / name
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), records[service])

            rotation = root / "rotation.txt"
            rotation.write_text("fixture-secret-rotated", encoding="utf-8")
            self.assertIn("already configured", run(skills, "credentials", "set", "jnpm", "--from-file",
                                                     str(rotation), success=False))
            run(skills, "credentials", "set", "jnpm", "--from-file", str(rotation), "--replace")
            self.assertEqual(json.loads((skills / "jnpm-cli/jnpm.credential.json").read_text(encoding="utf-8")),
                             {"token": "fixture-secret-rotated"})

            # A copied skill tree works under another profile with no migration step.
            copy_skills(second / "skills")
            for service, (folder, name) in FILES.items():
                shutil.copyfile(skills / folder / name, second / "skills" / folder / name)
            self.assertEqual(run(second / "skills", "credentials", "status").count("configured"), 3)

    def test_missing_or_malformed_files(self):
        with tempfile.TemporaryDirectory() as folder:
            skills = Path(folder) / "skills"
            copy_skills(skills)
            (skills / "download-install-apk/adp.credential.json").write_text("{}", encoding="utf-8")
            (skills / "alfred-issue-analysis/alfred.credential.json").write_text("{", encoding="utf-8")
            env = dict(os.environ, USERPROFILE=folder, HOME=folder)
            script = str(skills / "jnpm-cli/scripts/jnpm.py")
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", script, "credentials", "status"],
                                    input="", capture_output=True, encoding="utf-8", timeout=30, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Token unavailable", result.stderr)
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", script, "credentials", "set", "adp",
                                     "--from-file", str(Path(folder) / "missing.txt")],
                                    input="", capture_output=True, encoding="utf-8", timeout=30, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
