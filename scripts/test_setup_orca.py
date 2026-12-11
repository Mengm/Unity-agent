"""Offline setup tests. No real Bot, chat, or window is changed."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import setup_orca as setup


class Local(setup.Orca):
    def __init__(self):
        self.bots = {}
        self.rooms = {}
        self.calls = []

    def query(self, command, *args):
        if command == "list":
            return {"bots": list(self.bots.values())}
        return {"chats": self.rooms.get(args[1], [])}

    def create_bot(self, name, body):
        self.calls.append(name)
        self.bots[name] = dict(name=name, id=name, paused=False, specialty=body)

    def create_group(self, bots):
        assert set(setup.MEMBERS) <= set(bots)
        self.calls.append(setup.GROUP)
        for n in setup.MEMBERS:
            self.rooms[n] = [dict(title=setup.GROUP, id="bot-group-member-" + n, closed=False)]

    def ensure_host(self):
        self.calls.append("verify")


class Setup(unittest.TestCase):
    def setUp(self):
        self.app = Local()
        self.roles = setup.templates(setup.DEFAULT_WORKSPACE, all_bots=False)

    def apply(self):
        return setup.provision(self.app, self.roles, True, lambda: self.app)

    def test_fresh_then_reuse(self):
        self.assertEqual(set(self.roles), set(setup.MEMBERS))
        self.assertEqual(len(setup.templates(setup.DEFAULT_WORKSPACE, all_bots=True)), 10)
        self.assertIn("T3-FullStack", self.roles[setup.HOST])
        self.assertNotIn("<T3-FullStack>", self.roles[setup.HOST])
        self.assertTrue(self.apply())
        self.assertEqual(self.app.calls, [*self.roles, setup.GROUP, "verify"])
        self.app.calls.clear()
        self.assertTrue(self.apply())
        self.assertEqual(self.app.calls, ["verify"])

    def test_check_never_opens_desktop(self):
        factory = Mock()
        self.assertFalse(setup.provision(self.app, self.roles, desktop=factory))
        factory.assert_not_called()
        self.assertFalse(self.app.calls)

    def test_cli_checks_full_roster_and_renders_workspace(self):
        workspace = Path("custom workspace").resolve()
        with patch.object(setup, "missing_workspace_entries", return_value=[]), \
                patch.object(setup, "Orca", return_value=self.app), \
                patch.object(setup, "provision", return_value=True) as provision:
            self.assertEqual(setup.main(["--check", "--workspace", str(workspace)]), 0)
            _, roles, apply = provision.call_args.args
            self.assertFalse(apply)
            self.assertEqual(len(roles), 10)
            coordinator = roles[setup.COORDINATOR]
            self.assertIn(workspace.as_posix(), coordinator)
            self.assertIn(setup.ROOT.as_posix(), coordinator)
            self.assertNotIn("<Unity-agent>", coordinator)

    def test_incomplete_workspace_reports_gaps_before_apply(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "AGENTS.md").touch()
            self.assertIn("jnunity/.git", setup.missing_workspace_entries(workspace))
            with patch.object(setup, "Orca") as orca:
                self.assertEqual(setup.main(["--apply", "--workspace", folder]), 2)
                orca.assert_not_called()
            with patch.object(setup, "Orca", return_value=self.app), \
                    patch.object(setup, "provision", return_value=True):
                self.assertEqual(setup.main(["--check", "--workspace", folder]), 1)

    def test_resume_and_preserve_existing_soul(self):
        self.app.create_bot(setup.HOST, "personal")
        self.app.rooms[setup.HOST] = [dict(title=setup.GROUP, id="ordinary", closed=False)]
        self.app.calls.clear()
        self.apply()
        self.assertNotIn(setup.HOST, self.app.calls)
        self.assertEqual(self.app.bots[setup.HOST]["specialty"], "personal")
        self.assertIn(setup.GROUP, self.app.calls)

    def test_conflicts_stop_without_new_group(self):
        self.apply()
        self.app.calls.clear()
        entry = self.app.rooms[setup.HOST][0]
        for wrong in ([], [entry, entry], [dict(entry, closed=True)]):
            self.app.rooms[setup.HOST] = wrong
            with self.assertRaises(RuntimeError):
                self.apply()
        self.assertFalse(self.app.calls)

    def test_duplicate_and_remote(self):
        local = dict(name=setup.HOST, id="local")
        remote = dict(local, id="remote", server={"on": "other"})
        self.assertEqual(setup.local_inventory([remote, local]), {setup.HOST: local})
        with self.assertRaises(ValueError):
            setup.local_inventory([local, local])

    def test_submission_failure_is_not_retried(self):
        self.app.create_group = Mock(side_effect=RuntimeError("timeout"))
        with self.assertRaisesRegex(RuntimeError, "timeout"):
            self.apply()
        self.app.create_group.assert_called_once()

    def test_single_host_hidden_label_and_unexpected_remote(self):
        ui = setup.DesktopOrca.__new__(setup.DesktopOrca)
        dlg, rows = Mock(), Mock()
        boxes = []
        for name in setup.MEMBERS:
            box = Mock()
            box.element_info.name = name + " 本机职责"
            box.get_toggle_state.side_effect = [0, 1]
            boxes.append(box)
        rows.descendants.return_value = boxes
        ui.dialog = Mock(return_value=dlg)
        ui.find = Mock(return_value=None)
        ui.fill, ui.submit = Mock(), Mock()
        ui.one = Mock(side_effect=[Mock(), rows, *boxes, Mock()])
        ui.create_group(self.roles)
        ui.submit.assert_called_once_with(dlg)
        for box in boxes:
            box.toggle.assert_called_once()
        rows.descendants.return_value = boxes + [boxes[0]]
        ui.one = Mock(side_effect=[Mock(), rows])
        with self.assertRaisesRegex(RuntimeError, "本机 Bot"):
            ui.create_group(self.roles)
        ui.submit.assert_called_once()

    def test_multi_host_uses_local_container_only(self):
        ui = setup.DesktopOrca.__new__(setup.DesktopOrca)
        local = Mock()
        ui.dialog, ui.fill, ui.submit = Mock(), Mock(), Mock()
        ui.find = Mock(side_effect=[None, local])
        box = Mock()
        box.get_toggle_state.side_effect = [0, 1] * 3
        ui.one = Mock(side_effect=[Mock(), Mock(), box, box, box, Mock()])
        ui.create_group(self.roles)
        calls = [c for c in ui.one.call_args_list if c.args[0] == "CheckBox"]
        self.assertEqual([c.kwargs["parent"] for c in calls], [local] * 3)

    def test_replier_is_changed_only_in_matching_room(self):
        ui = setup.DesktopOrca.__new__(setup.DesktopOrca)
        ui.find = Mock(return_value=True)
        members, current, host = Mock(), Mock(), Mock()
        members.element_info.name = "成员：" + ", ".join(setup.MEMBERS)
        current.element_info.name = "回复：方案架构师"
        ui.one = Mock(side_effect=[members, current, Mock(), host, Mock()])
        ui.ensure_host()
        host.invoke.assert_called_once()
        current.element_info.name = "回复：" + setup.HOST
        current.reset_mock()
        ui.one = Mock(side_effect=[members, current, Mock()])
        ui.ensure_host()
        current.invoke.assert_not_called()
        members.element_info.name = "成员：其他成员"
        ui.one = Mock(return_value=members)
        with self.assertRaises(RuntimeError):
            ui.ensure_host()


if __name__ == "__main__":
    unittest.main()
