import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ENTRY = Path(__file__).resolve().parents[1] / "scripts" / "jnpm.py"


class SharedCredentials(unittest.TestCase):
    def test_shared_rotation_and_invalid_bundle(self):
        from cryptography.fernet import Fernet
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            key = Fernet.generate_key()
            cipher = Fernet(key)
            values = {"jnpm": "fixture-secret", "adp": "fixture-secret-adp",
                      "alfred": base64.b64encode(b"user:fixture-secret").decode()}
            first, second = root / "first", root / "second"
            for machine in (first, second):
                scripts = machine / "repo/scripts"
                scripts.mkdir(parents=True)
                for filename in ("jnpm.py", "workflow_tokens.py", "workflow-token.ps1"):
                    shutil.copyfile(ENTRY.parent / filename, scripts / filename)
                credentials = machine / "repo/.local"
                credentials.mkdir(parents=True)
                (credentials / "unity-workflow.key").write_bytes(key)

            def invoke(machine, *args, success=True):
                result = subprocess.run(
                    [sys.executable, "-B", str(machine / "repo/scripts/jnpm.py"), "credentials", *args],
                    cwd=root, env=dict(os.environ, HOME=str(machine), USERPROFILE=str(machine)),
                    capture_output=True, text=True, timeout=30)
                self.assertNotIn("fixture-secret", result.stdout + result.stderr)
                self.assertEqual(result.returncode == 0, success, result.stderr)
                return result.stdout

            bundle = first / "repo/unity-workflow.enc"
            replica = second / "repo/unity-workflow.enc"
            bundle.write_bytes(cipher.encrypt(json.dumps(values).encode()))
            shutil.copyfile(bundle, replica)
            self.assertIn("source git", invoke(second, "status"))
            new = first / "new.txt"
            new.write_text("fixture-secret-new", encoding="utf-8")
            edit = ("set", "adp", "--from-file", str(new))
            invoke(first, *edit, success=False)
            invoke(first, *edit, "--shared", success=False)
            invoke(first, *edit, "--shared", "--replace")
            self.assertNotIn(b"fixture-secret", bundle.read_bytes())
            self.assertNotIn(key, bundle.read_bytes())
            self.assertNotEqual(bundle.read_bytes(), replica.read_bytes())
            shutil.copyfile(bundle, replica)
            values["adp"] = "fixture-secret-new"
            self.assertEqual(json.loads(cipher.decrypt(replica.read_bytes())), values)
            self.assertEqual(invoke(second, "status").count("configured"), 3)
            self.assertFalse((second / ".agents/credentials/unity-workflow.json").exists())
            if sys.platform == "win32":
                for shell in ("powershell.exe", "pwsh.exe"):
                    if not shutil.which(shell):
                        continue
                    result = subprocess.run([shell, "-NoProfile", "-NonInteractive",
                        "-ExecutionPolicy", "RemoteSigned", "-Command",
                        "$ErrorActionPreference='Stop'; . ./repo/scripts/workflow-token.ps1; "
                        "if ((Get-WorkflowToken adp) -cne 'fixture-secret-new') {exit 1}; "
                        "if ((Get-WorkflowToken alfred) -cne '" + values["alfred"] + "') {exit 1}"],
                        cwd=second, capture_output=True, timeout=30,
                        env=dict(os.environ, USERPROFILE=str(second), HOME=str(second),
                                 PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]))
                    self.assertEqual(result.returncode, 0, shell)
                    self.assertEqual(result.stdout.strip(), b"")
            local = second / ".agents/credentials"
            local.mkdir(parents=True)
            (local / "unity-workflow.json").write_text('{"version":1,"protected":{}}')
            (local / "unity-workflow.key").write_bytes(key)
            repo_key = second / "repo/.local/unity-workflow.key"
            repo_key.unlink()
            self.assertIn("Shared key missing", invoke(second, "status"))
            repo_key.write_bytes(Fernet.generate_key())
            invoke(second, "status", success=False)
            repo_key.write_bytes(key)
            replica.write_bytes(replica.read_bytes()[:-8])
            invoke(second, "status", success=False)


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
class Transfer(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / "source", root / "destination"
            first.mkdir()
            second.mkdir()
            # Isolate this local-only test from the checkout's real bundle and key.
            shutil.copytree(ENTRY.parent, root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copyfile(ENTRY.parents[1] / "config.json", root / "config.json")

            def run(home, *args, success=True):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", str(root / "scripts/jnpm.py"), *args],
                    cwd=root, capture_output=True, encoding="utf-8", timeout=30,
                    env=dict(os.environ, USERPROFILE=str(home), HOME=str(home), JNPM_TOKEN="ignored"),
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)
                self.assertNotIn("fixture-secret", result.stdout + result.stderr)
                return result.stdout

            self.assertIn("jnpm missing", run(first, "credentials", "status"))
            self.assertIn("AUTH_OR_CONFIG_ERROR", run(first, "call", "getCurrentUser", "--args-json", "{}", success=False))
            for service in ("jnpm", "alfred", "adp"):
                path = first / (service + ".txt")
                value = "fixture-secret-" + service
                if service == "alfred":
                    value = base64.b64encode(("fixture:" + value).encode()).decode()
                path.write_text(value, encoding="utf-8")
                run(first, "credentials", "set", service, "--from-file", str(path))
            bundle, key = root / "bundle.enc", first / "restore.key"
            flags = ("--bundle", str(bundle), "--key", str(key))
            run(first, "credentials", "export", *flags)
            run(first, "credentials", "export", *flags, success=False)
            self.assertNotIn(b"fixture-secret", bundle.read_bytes())
            run(second, "credentials", "import", *flags)
            self.assertEqual(run(second, "credentials", "status").count("configured"), 3)
            self.assertNotIn(b"fixture-secret", (second / ".agents/credentials/unity-workflow.json").read_bytes())
            bundle.write_bytes(bundle.read_bytes()[:-5])
            run(second, "credentials", "import", *flags, success=False)
