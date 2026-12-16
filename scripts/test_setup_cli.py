"""Offline tests for Windows CLI setup. Never use the developer's auth stores."""
import io
import json
import subprocess
import unittest
from unittest.mock import patch

import setup_cli as cli


def status(data, code=0):
    payload = json.dumps(data).encode()
    return subprocess.CompletedProcess([], code, b"" if code else payload, payload if code else b"")


BYTE = ["bytedcli", "--no-auto-upgrade", "--site", "cn"]
BYTE_CHECK = [*BYTE, "--json", "auth", "status"]
LARK_CHECK = ["lark-cli", "auth", "status", "--json", "--verify"]
LOG_IN = ["lark-cli", "auth", "login", "--scope", "docx:document:readonly"]
OK = subprocess.CompletedProcess([], 0)
BYTE_READY = status(dict(status="success", data=dict(authenticated=True)))
BYTE_MISSING = status(dict(status="success", data=dict(authenticated=False, bytecloud_auth=dict(status="need_login"))))
NO_APP = status(dict(error=dict(type="config", subtype="not_configured")), 3)
BOT_ONLY = status(dict(identity="bot", verified=True, identities=dict(user=dict(status="missing"))))


def user(scope="offline_access docx:document:readonly"):
    identity = dict(status="ready", tokenStatus="valid", scope=scope)
    return status(dict(identity="user", verified=True, identities=dict(user=identity)))


class CLISetup(unittest.TestCase):
    def setUp(self):
        self.which = self.enterContext(patch.object(cli.shutil, "which", side_effect=lambda name: name))
        self.process = self.enterContext(patch.object(cli.subprocess, "run"))
        self.out = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.err = self.enterContext(patch("sys.stderr", new_callable=io.StringIO))

    def commands(self):
        return [call.args[0] for call in self.process.call_args_list]

    def test_preview_and_missing_check_never_start_install_or_login(self):
        self.which.side_effect = lambda name: None
        self.assertEqual(cli.main("--dry-run"), 0)
        self.assertIn("@bytedance-dev/bytedcli", self.out.getvalue())
        self.assertEqual(cli.main("--check"), 1)
        self.assertEqual(cli.main("--install"), 1)
        self.process.assert_not_called()

    def test_install_both_then_verify_each_interactive_step(self):
        self.which.side_effect = [None, "npm", "bytedcli", None, "npm", "lark-cli"]
        self.process.side_effect = [OK, BYTE_MISSING, OK, BYTE_READY, OK, NO_APP, OK, BOT_ONLY, OK, user()]
        self.assertEqual(cli.main("--install"), 0)
        self.assertEqual(self.commands(), [
            ["npm", "install", "-g", "@bytedance-dev/bytedcli", "--registry=https://bnpm.byted.org", "--ignore-scripts"],
            BYTE_CHECK, [*BYTE, "auth", "login"], BYTE_CHECK,
            ["npm", "install", "-g", "@larksuite/cli", "--registry=https://registry.npmjs.org"],
            LARK_CHECK, ["lark-cli", "config", "init", "--new", "--brand", "feishu"],
            LARK_CHECK, LOG_IN, LARK_CHECK,
        ])

    def test_existing_user_is_reused_and_check_never_prompts(self):
        self.process.side_effect = [BYTE_READY, user(), BYTE_MISSING, BOT_ONLY]
        self.assertEqual(cli.main("--install"), 0)
        self.assertEqual(cli.main("--check"), 1)
        self.assertEqual(self.commands(), [BYTE_CHECK, LARK_CHECK] * 2)

    def test_scope_is_incremental_and_failed_verification_does_not_loop(self):
        self.process.side_effect = [BYTE_READY, user("offline_access"), OK, user("offline_access")]
        self.assertEqual(cli.main("--install"), 1)
        self.assertEqual(self.commands(), [BYTE_CHECK, LARK_CHECK, LOG_IN, LARK_CHECK])

    def test_probe_failure_does_not_expose_output_or_replace_configuration(self):
        self.process.side_effect = [subprocess.CompletedProcess([], 1, b"", b"sensitive"),
                                    status(dict(error=dict(type="network", message="sensitive")), 1)]
        self.assertEqual(cli.main("--install"), 1)
        self.assertEqual(self.commands(), [BYTE_CHECK, LARK_CHECK])
        self.assertNotIn("sensitive", self.err.getvalue() + self.out.getvalue())

    def test_interrupted_login_still_checks_other_tool(self):
        self.process.side_effect = [BYTE_MISSING, subprocess.CompletedProcess([], 1), user()]
        self.assertEqual(cli.main("--install"), 1)
        self.assertEqual(self.commands(), [BYTE_CHECK, [*BYTE, "auth", "login"], LARK_CHECK])

    def test_network_failure_takes_precedence_over_cached_identity(self):
        self.process.side_effect = [
            status(dict(status="error", data=dict(authenticated=False, bytecloud_auth=dict(status="need_login"))), 1),
            status(dict(error=dict(type="network"), identities=dict(user=dict(status="missing"))), 1),
        ]
        self.assertEqual(cli.main("--install"), 1)
        self.assertEqual(self.commands(), [BYTE_CHECK, LARK_CHECK])
