"""Offline policy and compatibility tests. All runs use disposable locations."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"unity-engine-squad/tests"))
import test_squad as fixtures
import squad
import workflow


class Workflow(unittest.TestCase):
    setUp = fixtures.Checkpoints.setUp
    call = fixtures.Checkpoints.call
    step = fixtures.Checkpoints.step
    fake = fixtures.Checkpoints.fake
    report = fixtures.Checkpoints.report
    accept = fixtures.Checkpoints.accept

    def new(self, team, goal, *args):
        result = self.call("new", "--team", team, "--goal", goal, "--base", self.root, *args)
        self.run = result["run"]
        self.lead = result["suggested_lead"]
        return result["orchestration"]

    def evidence(self, *kinds):
        return self.step("investigate", "--lead", self.lead, "--agent-id", "specialist",
                         "--report", self.plan, *[v for k in kinds for v in ("--evidence", k)])

    def explain(self, action):
        return self.step("explain", "--action", action)

    def finish(self):
        return self.step("finish", "--summary", "verified fixture")

    def test_four_change_paths_and_both_review_loops(self):
        for team, goal in (("bugfix", "fix"), ("performance", "optimize"),
                           ("crash", "fix"), ("engine", "implement")):
            with self.subTest(team=team):
                info = self.new(team, goal, "--case", "regression")
                self.assertFalse(self.explain("test-result")["allowed"])
                self.evidence(*info["missing_evidence"])
                self.assertFalse(self.explain("finish")["allowed"])
                with self.assertRaises(ValueError):
                    self.finish()
                self.fake("research")
                self.fake("plan-review", position="discuss")
                with self.assertRaises(ValueError):
                    self.step("develop")
                self.fake("plan-review", verdict="revise")
                self.assertFalse(self.explain("approve")["allowed"])
                plan = self.fake("plan-review")
                with self.assertRaises(ValueError):
                    self.step("approve", "--plan-sha", "old", "--reply", "yes")
                self.step("approve", "--plan-sha", plan["plan_sha"], "--reply", "fixture approval")
                self.step("develop")
                self.fake("code-review", position="discuss")
                with self.assertRaises(ValueError):
                    self.step("test", "--changes", self.diff)
                self.fake("code-review", verdict="revise")
                self.assertFalse(self.explain("test")["allowed"])
                self.fake("code-review")
                job = self.step("test", "--changes", self.diff)["dispatch"]
                self.report(job, regression="fail")
                retry = self.explain("accept")
                self.assertFalse(retry["allowed"])
                self.assertEqual(retry["next_action"], workflow.source(team)[0]["on_failure"]["fail"])
                job = self.step("test", "--changes", self.diff)["dispatch"]
                self.report(job, regression="pass")
                self.accept()
                self.assertEqual(self.finish()["phase"], "completed")

    def test_all_analysis_goals_and_evidence_digest(self):
        for team in workflow.TEAMS:
            for goal, cfg in workflow.source(team)[0]["goals"].items():
                if cfg["delivery"] != "analysis":
                    continue
                with self.subTest(team=team, goal=goal):
                    self.new(team, goal)
                    self.evidence()
                    self.assertFalse(self.explain("finish")["allowed"])
                    st = self.evidence(*cfg["requires"])
                    self.assertFalse(self.explain("develop")["allowed"])
                    path = Path(st["evidence"][0]["snapshot"])
                    path.write_bytes(b"corrupt")
                    self.assertFalse(self.explain("finish")["allowed"])
                    path.write_bytes(self.plan.read_bytes())
                    self.assertEqual(self.finish()["phase"], "completed")

    def test_only_design_stops_at_consensus(self):
        self.evidence(*self.new("engine", "design")["missing_evidence"])
        self.fake("research")
        with self.assertRaises(ValueError):
            self.fake("plan-review")
        self.fake("plan-review", extra=("--case", "compatibility"))
        self.assertFalse(self.explain("approve")["allowed"])
        self.assertEqual(self.finish()["delivery"]["from_phase"], "awaiting_user")

    def test_preparation_requires_matching_actual_observation(self):
        for goal, outcome in (("observe", "not_reproduced"), ("setup_only", "ready"), ("environment", "pass")):
            self.new("bugfix", goal)
            with self.assertRaises(ValueError):
                self.finish()
            mode = ("environment",) if goal == "environment" else ("reproduction", "--goal", goal)
            job = self.step("prepare-test", "--scope", "fixture", "--mode", *mode)["dispatch"]
            self.report(job, **{goal: outcome})
            self.assertEqual(self.finish()["phase"], "completed")

    def test_goal_history_and_pinned_snapshot(self):
        self.new("performance", "analyze")
        self.evidence("samples", "hotspots")
        st = self.step("change-goal", "--goal", "optimize", "--reason", "user requested optimization")
        self.assertEqual(len(st["goal_history"]), 2)
        self.assertNotIn("samples", st["orchestration"]["missing_evidence"])
        with patch.object(workflow, "ROOT", self.root):
            self.assertFalse(self.explain("finish")["allowed"])
        (Path(self.run)/"workflow.json").write_bytes(b"{}")
        self.assertEqual(self.step("handoff")["orchestration"]["mode"], "read_only")
        with self.assertRaises(ValueError):
            self.step("block", "--reason", "x", "--until", "y", "--owner", "z")

    def test_invalid_route_or_policy_cannot_skip_review(self):
        with self.assertRaises(ValueError):
            self.new("engine", "fix")
        for action in ("approve", "plan-review", "code-review", "accept"):
            cfg = workflow.source("performance")[0]
            cfg["goals"]["optimize"]["path"].remove(action)
            with self.assertRaises(ValueError):
                workflow.validate(cfg, "performance")

    def test_team_local_evidence_change_and_rollback(self):
        # Simulate deploying an extra team-local requirement, then reverting its source.
        policy, original = workflow.source("performance")
        folder = self.root / "unity-performance-squad"
        folder.mkdir()
        live = folder / "workflow.json"
        policy["goals"]["analyze"]["requires"].append("load_context")
        live.write_text(json.dumps(policy))
        with patch.object(workflow, "ROOT", self.root):
            info = self.new("performance", "analyze")
            self.assertIn("load_context", info["missing_evidence"])
            live.write_bytes(original)
            self.evidence("samples", "hotspots")
            self.assertEqual(self.explain("finish")["missing_evidence"], ["load_context"])
            self.evidence("load_context")
            self.finish()
            self.assertNotIn("load_context", self.new("performance", "analyze")["missing_evidence"])

    def test_scope_drift_blocks_analysis_finish_and_review(self):
        repo = self.root / "git"
        repo.mkdir()
        def git(*args):
            subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", *args], cwd=repo, check=True, capture_output=True)
        git("init")
        code = repo / "file.txt"
        code.write_text("initial")
        git("add", ".")
        git("commit", "-m", "fixture")
        self.workspace.write_text(json.dumps({"git": [{"root": str(repo), "paths": ["file.txt"]}]}))
        for goal, action in (("diagnose", "finish"), ("fix", "plan-review")):
            code.write_text("initial")
            self.evidence(*self.new("bugfix", goal, "--workspace", self.workspace)["missing_evidence"])
            if goal == "fix":
                self.fake("research")
            self.assertTrue(self.explain(action)["allowed"])
            code.write_text("changed")
            self.assertFalse(self.explain(action)["allowed"])
            with self.assertRaisesRegex(ValueError, "Candidate changed"):
                if goal == "fix":
                    self.fake("plan-review", extra=("--case", "fixture"))
                else:
                    self.finish()

    def test_cli_equivalence_and_performance_reuse(self):
        scripts = [ROOT/name/"scripts/squad.py" for name in ("unity-engine-squad", "unity-squad-core")]
        for script in scripts:
            output = subprocess.check_output([sys.executable, "-B", str(script), "new", "--team",
                "performance", "--goal", "analyze", "--base", str(self.root)], cwd=self.root)
            self.run = json.loads(output)["run"]
            self.lead = "unity_performance_engineer"
            self.evidence("samples", "hotspots")
            for cli in scripts:
                status = json.loads(subprocess.check_output([sys.executable, "-B", str(cli),
                    "handoff", "--run", self.run], cwd=self.root))
                self.assertEqual(status["orchestration"]["next_action"], "finish")
                self.assertFalse(status.get("assignments"))
            self.finish()


if __name__ == "__main__":
    unittest.main()
