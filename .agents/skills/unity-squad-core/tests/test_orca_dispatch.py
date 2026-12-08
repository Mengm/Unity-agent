import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bot_bridge as bots
import orca_dispatch as orca
import squad


class Dispatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {"CODEX_HOME": str(self.root / "config"), "CLAUDE_CONFIG_DIR": str(self.root / "claude")})
        env.start()
        self.addCleanup(env.stop)
        for key in ("ORCA_AGENT_SESSION_ID", "ORCA_TERMINAL_HANDLE", "ORCA_PANE_KEY"):
            os.environ.pop(key, None)
        roles = self.root / "config/agents"
        roles.mkdir(parents=True)
        role = "unity_rendering_investigator"
        (roles / (role + ".toml")).write_text('name="' + role + '"\nmodel="test-model"\ndeveloper_instructions="Inspect frames"\n')
        claude = self.root / "claude/agents"
        claude.mkdir(parents=True)
        (claude / (role + ".md")).write_text("---\nname: " + role + "\nmodel: opus\neffort: high\n---\nInspect passes.")
        self.brief = self.root / "brief.md"
        self.brief.write_text("Read only. Report the first bad pass.", encoding="utf-8")
        self.calls = []
        self.session = "session-A"
        self.agent = "codex"
        self.count = 0
        mock = patch.object(orca, "cli", side_effect=self.cli)
        mock.start()
        self.addCleanup(mock.stop)

    def main(self, *args):
        with patch.object(sys, "argv", ["squad.py", *map(str, args)]):
            return squad.main()

    def new(self):
        run = self.main("new", "--base", self.root, "--team", "bugfix", "--goal", "diagnose", "--task", "black screen")
        return Path(run["run"])

    def start(self, run, *extra):
        return self.main("orca-start", "--run", run, "--slot", "lead", "--root", self.root, "--brief", self.brief, *extra)

    def cli(self, *args):
        self.calls.append(args)
        verb = args[1]
        if verb == "create":
            data = {"terminal": {"handle": "dedicated"}}
        elif verb == "run-create":
            data = {"run": {"id": "run1"}}
        elif verb == "send" and "--on" in args:
            data = {"message": {"id": "msg"}}
        elif verb in ("worker-start", "send"):
            self.count += 1
            if "--agent" in args:
                self.agent = args[args.index("--agent")+1]
            data = {"taskId": "t" + str(self.count), "dispatchId": "d" + str(self.count), "runId": "run1", "state": "ready"}
            if verb == "send":
                data["delivery"] = "reopened"
        elif verb == "worker-show":
            if "--full" in args:
                data = {"worker": {"worktreeId":"wt", "agentTerminalHandle":"term"}, "dispatch":{"assigneePaneKey":"pane"}}
            else:
                data = {"state": "succeeded"}
        elif verb == "list":
            data = {"agents":[{"orcaSessionId":self.session,"paneKey":"pane","worktreeId":"wt","agent":self.agent}]}
        elif verb == "worker-read":
            data = {"lines":["fixture evidence"]}
        else:
            self.fail(args)
        return {"ok":True, "result":data}

    def deploy(self, run, placement="execution-host"):
        cfg = dict(target="remote", worker_host="exec", workspace=dict(path=str(self.root), id="wt"),
                   roles={"unity_rendering_investigator":dict(id="bot", name="Renderer", agent="claude")},
                   defaults=dict(workerPlacement=placement))
        bots.profile_path().parent.mkdir(parents=True, exist_ok=True)
        orca.save(bots.profile_path(),cfg)
        for mock in (patch.object(bots,"profile",return_value=cfg), patch.object(bots,"response",side_effect=self.reply)):
            mock.start()
            self.addCleanup(mock.stop)
        self.decision = "ready"
        self.run_path = run
        self.drift = False

    def reply(self, cfg, role, req):
        if self.drift:
            path = self.run_path/"state.json"
            orca.save(path,dict(orca.load(path),phase="blocked"))
        return dict(req, chat="verified"),dict(decision=self.decision, summary="remote advice",agent="claude")

    def test_execution_host_uses_local_frozen_spec_and_original_receipt(self):
        run = self.new()
        self.deploy(run)
        job = self.start(run,"--agent","codex")
        self.assertEqual((job["route"],job["consultation"]),("bot-local","ready"))
        self.assertEqual(job["agent_id"],"orca_session_id:session-A")
        self.start(run)
        launches = [a for a in self.calls if a[1] == "worker-start"]
        self.assertEqual(len(launches),1)
        args = launches[0]
        self.assertNotIn("--on",args)
        self.assertIn("codex",args)
        self.assertIn("path:"+str(self.root.resolve()),args)
        self.assertNotIn("remote advice",Path(args[args.index("--spec-file")+1]).read_text(encoding="utf8"))
        self.assertEqual(len([a for a in self.calls if "--on" in a]),1)

    def test_consultation_timeout_reuses_request_and_read_cannot_launch(self):
        run = self.new()
        self.deploy(run)
        with patch.object(bots,"response",return_value=None), patch.object(bots.time,"monotonic",side_effect=[1,300]):
            with self.assertRaisesRegex(ValueError,"pending"):
                self.start(run)
        old, = orca.saved_jobs(run)
        self.main("orca-read","--run",run,"--job",old["key"])
        self.assertFalse(any(a[1] == "worker-start" for a in self.calls))
        self.assertEqual(self.start(run)["bot_request"]["token"],old["bot_request"]["token"])
        self.assertEqual(len([a for a in self.calls if "--on" in a]),1)

    def test_consultation_cannot_override_stage_or_block(self):
        run = self.new()
        self.deploy(run)
        self.decision = "blocked"
        with self.assertRaisesRegex(ValueError,"Bot blocked"):
            self.start(run)
        self.decision = "ready"
        self.drift = True
        with self.assertRaisesRegex(ValueError,"Stage or task changed"):
            self.start(run)
        self.assertFalse(any(a[1] == "worker-start" for a in self.calls))

    def test_feedback_checks_worker_and_reuses_role_chat(self):
        run = self.new()
        self.deploy(run)
        job = self.start(run)
        args = ("orca-feedback","--run",run,"--job",job["key"],"--report",self.brief)
        with self.assertRaisesRegex(ValueError,"matching successful"):
            self.main(*args)
        shown = dict(state="succeeded",taskId=job["task_id"],runId=job["orca_run"],dispatchId=job["dispatch"])
        with patch.object(orca,"cli",side_effect=lambda *a: dict(ok=True,result=shown) if a[1]=="worker-show" else self.cli(*a)):
            self.main(*args)
            self.main(*args)
        self.assertEqual([a[a.index("--chat")+1] for a in self.calls if "--chat" in a],["new","verified"])
        self.assertEqual(self.count,1)

    def test_explicit_bot_direct_route_retained(self):
        run = self.new()
        self.deploy(run,"bot-direct")
        job = self.start(run)
        self.assertEqual(job["route"],"bot")
        self.assertFalse(any(a[1] == "worker-start" for a in self.calls))

    def test_readonly_preview_and_real_entrypoint(self):
        run = self.new()
        self.main("status", "--run", run)
        self.assertEqual(self.calls, [])
        first = self.start(run, "--agent", "claude")
        self.assertEqual(first["agent_id"], "orca_session_id:session-A")
        launch = next(c for c in self.calls if c[1] == "worker-start")
        self.assertIn("claude", launch)
        self.assertIn("opus", launch)
        spec = Path(launch[launch.index("--spec-file")+1]).read_text(encoding="utf-8")
        self.assertIn("Inspect passes.", spec)
        self.assertIn("Read only.", spec)
        self.assertEqual(self.main("orca-read", "--run", run, "--job", first["key"])["output"]["lines"], ["fixture evidence"])
        self.start(run, "--agent", "claude")
        self.assertEqual(self.count, 1)

    def test_no_unapproved_develop_or_independent_accept(self):
        run = self.new()
        for slot in ("develop", "accept", "plan"):
            with self.assertRaises(ValueError):
                self.main("orca-start", "--run", run, "--slot", slot, "--brief", self.brief, "--root", self.root)
        self.assertFalse(self.calls)

    def test_continuation_grants_only_same_session(self):
        run = self.new()
        first = self.start(run)
        next_job = self.start(run, "--round", "review")
        self.assertEqual(next_job["agent_id"], first["agent_id"])
        grant = run / "orca/jobs" / next_job["key"] / "authorized.json"
        self.assertEqual(json.loads(grant.read_text())["dispatch"], "d2")
        self.session = "someone-else"
        with self.assertRaisesRegex(ValueError, "author changed"):
            self.start(run, "--round", "review-again")
        self.assertEqual(len(list((run / "orca/jobs").glob("*/authorized.json"))), 1)

    def test_lost_response_is_not_relaunched(self):
        run = self.new()
        delegate = self.cli
        def lost(*args):
            if args[1] == "worker-start":
                self.count += 1
                raise TimeoutError("lost response")
            return delegate(*args)
        with patch.object(orca, "cli", side_effect=lost), self.assertRaises(TimeoutError):
            self.start(run)
        with self.assertRaisesRegex(ValueError, "unconfirmed"):
            self.start(run, "--recover")
        self.assertEqual(1, self.count)

    def test_routing_and_inactive_slots_for_all_four_teams(self):
        for team, goal, role in (("engine", "design", "unity_architect"), ("bugfix", "diagnose", "unity_architect"),
                                 ("crash", "diagnose", "unity_crash_engineer"),
                                 ("performance", "analyze", "unity_performance_engineer")):
            created = self.main("new", "--base", self.root, "--team", team, "--goal", goal, "--task", "fixture")
            run = Path(created["run"])
            state = orca.load(run / "state.json")
            self.assertEqual(orca.assignment(run, state, "lead")[0], role)
            with self.assertRaises(ValueError):
                orca.assignment(run, state, "develop")
        self.assertFalse(self.calls)

    def test_assignment_binds_and_a_failed_start_keeps_dispatch(self):
        run = self.new()
        assignment = self.main("assist", "--run", run, "--assign", "--role", "unity_tester", "--question", "Design a case")
        slot = assignment["dispatch"]["assignment_id"]
        roles = self.root / "config/agents"
        (roles / "unity_tester.toml").write_text('name="unity_tester"\ndeveloper_instructions="Design tests."\n')
        args = ("orca-start", "--run", run, "--slot", slot, "--root", self.root, "--brief", self.brief)
        job = self.main(*args)
        self.assertEqual(orca.load(run / "state.json")["assignments"][slot]["agent_id"], job["agent_id"])
        def failed(*args):
            if args[1] == "worker-start":
                return {"ok":False,"result":{"dispatchId":"failed1","taskId":"t2","runId":"run1","state":"failed"}}
            return self.cli(*args)
        with patch.object(orca, "cli", side_effect=failed):
            broken = self.start(run)
            self.assertEqual(broken["dispatch"], "failed1")
            self.assertEqual(broken["identity_status"], "launch_failed")
            self.assertEqual(self.start(run)["dispatch"], "failed1")

    def test_standalone_vcs_assignment(self):
        result = self.main("vcs", "--assign", "--operation", "inspect", "--task", "Check working tree")
        run = Path(result["run"])
        assignment = result["dispatch"]["assignment_id"]
        self.assertEqual(orca.assignment(run, orca.load(run / "state.json"), assignment)[0], "unity_vcs_engineer")
        self.assertFalse(self.calls)

    def test_role_default_wins_over_team(self):
        cfg = self.root / "config/unity-engine-squad/orca.json"
        cfg.parent.mkdir()
        cfg.write_text('{"teams":{"bugfix":"claude"},"roles":{"unity_architect":"codex"}}')
        self.assertEqual(orca.choose_agent(None,"bugfix","unity_architect"), "codex")
        self.assertEqual(orca.choose_agent(None,"bugfix","unity_tester"), "claude")
        self.assertEqual(orca.choose_agent("claude","bugfix","unity_architect"), "claude")


if __name__ == "__main__":
    unittest.main()
