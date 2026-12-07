import base64
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ENTRY = Path(__file__).resolve().parents[1] / "scripts" / "jnpm.py"


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
class Transfer(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / "source", root / "destination"
            first.mkdir()
            second.mkdir()

            def run(home, *args, success=True):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", str(ENTRY), *args],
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
