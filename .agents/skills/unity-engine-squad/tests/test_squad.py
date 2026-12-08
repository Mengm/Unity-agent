"""Offline acceptance cases. Synthetic actors, brief and diffs in a temporary directory."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"unity-squad-core/scripts"))
import antigravity as ag
import squad


class Checkpoints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.plan = self.root/"plan.md"
        self.plan.write_text("Test plan v1", encoding="utf-8")
        self.diff = self.root/"change.diff"
        self.diff.write_text("-return 0\n+return 1", encoding="utf-8")
        self.binary = self.root/"Editor.bin"
        self.binary.write_bytes(b"build-1")
        self.workspace = self.root/"workspace.json"
        self.workspace.write_text(json.dumps({"artifacts": [str(self.binary)]}))
        self.run = self.call("new", "--base", self.root)["run"]

    def call(self, *parts):
        with patch.object(sys, "argv", ["squad.py", *map(str,parts)]):
            return squad.main()

    def step(self, name, *extras):
        if name == "code-review" and "--workspace" not in extras:
            extras = (*extras, "--workspace", self.workspace)
        return self.call(name, "--run", self.run, *extras)

    def fake(self, phase, verdict="pass",position="agree",extra=()):
        args=("--author-id","codex-"+phase,"--author-note",self.plan,"--author-position",position,*extra)
        out = {"conversation_id": "fake-"+phase, "report": "synthetic fixture only"}
        if phase != "research":
            out["verdict"] = verdict
        with patch.object(squad, "invoke", return_value=out):
            if phase=="research":
                return self.step(phase, "--brief", self.plan, "--root", self.root)
            if phase=="plan-review":
                return self.step(phase, "--plan", self.plan, "--root", self.root,*args)
            return self.step(phase, "--changes", self.diff, "--root", self.root,*args)

    def approved(self):
        self.fake("research")
        s = self.fake("plan-review")
        self.step("approve", "--plan-sha", s["plan_sha"], "--reply", "合成测试中的用户明确批准此版")
        return s["plan_sha"]

    def test_feature_handoff_isolates_approval_and_candidate(self):
        self.approved()
        self.step("develop")
        self.fake("code-review")
        parent = self.step("test", "--changes", self.diff)
        self.assertEqual(parent.pop("dispatch")["agent_type"],squad.TESTER)
        self.assertEqual(parent["team"], "engine")
        for team, lead in (("bugfix", "unity_architect"), ("crash", squad.CRASH),
                           ("performance", "unity_performance_engineer")):
            child = self.call("new", "--base", self.root, "--team", team, "--parent-run", self.run,
                              "--independent", "separate fix and regression")
            self.assertEqual(child["parent"]["reason"],"separate fix and regression")
            self.assertEqual(child["suggested_lead"], lead)
            self.assertEqual(child["parent"]["changes_sha"], parent["changes_sha"])
            self.assertEqual(child["parent"]["plan_sha"], parent["plan_sha"])
            with self.assertRaises(ValueError):
                self.call("develop", "--run", child["run"])
            result = self.call("investigate", "--run", child["run"], "--lead", lead,
                               "--agent-id", "agent-"+team, "--report", self.plan)
            self.assertEqual(result["team"], team)
            self.assertNotIn("approval", result)
            self.assertNotIn("changes_sha", result)
        resumed = self.step("status")
        self.assertEqual([c["team"] for c in resumed.pop("children")], ["bugfix", "crash", "performance"])
        self.assertEqual(len(resumed.pop("acp_attempts")),3)
        self.assertEqual(resumed.pop("dispatch")["agent_type"],"unity_architect")
        self.assertEqual(resumed.pop("progress")["active_test"], parent["active_test"])
        self.assertEqual(resumed, parent)

    def test_routing_and_explicit_override(self):
        for task in ("SVT 异步首绘全黑","材质闪烁","导出 frame.rdc","black screen","RenderDoc 花屏"):
            result=self.call("new","--base",self.root,"--team","bugfix","--task",task)
            self.assertEqual(result["suggested_lead"],"unity_rendering_investigator")
            self.assertEqual(self.call("status","--run",result["run"])["dispatch"]["agent_type"],"unity_rendering_investigator")
        for task in ("Shader 编译失败","渲染模块打包失败","JNPM 依赖缺失",""):
            self.assertEqual(squad.routing("bugfix",task,None)[0],"unity_architect")
        for team in ("crash","engine","performance"):
            self.assertEqual(squad.routing(team,"先闪烁后 GPU Hang",None)[0],squad.workflow.source(team)[0]["lead"])
        override=self.call("new","--base",self.root,"--team","bugfix","--task","闪烁","--lead","unity_architect")
        self.assertEqual(override["suggested_lead"],"unity_architect")

    def test_live_rollup_and_isolation(self):
        children=[self.call("new","--base",self.root,"--parent-run",self.run,"--team",team,
                            "--independent","separate issue with its own fix and test")["run"]
                  for team in ("bugfix","performance")]
        def links(): return self.step("status")["children"]
        state=Path(self.run)/"state.json"
        before=state.read_bytes()
        self.assertEqual([c["handoff"] for c in links()],["pending","pending"])
        for child in children:
            self.call("investigate","--run",child,"--lead","unity_rendering_investigator","--agent-id","r","--report",self.plan)
        self.assertEqual(links()[0]["summary"],"Test plan v1")
        self.plan.write_text("second report")
        self.call("investigate","--run",children[0],"--lead","unity_rendering_investigator","--agent-id","r",
                  "--report",self.plan,"--summary","复核后仍需验证")
        latest=links()[0]
        self.assertEqual((latest["reports"],latest["summary"],latest["handoff"]),(2,"复核后仍需验证","ready"))
        self.assertEqual(state.read_bytes(),before)
        self.fake("research"); self.fake("plan-review")
        self.assertEqual(links()[0]["handoff"],"stale")
        Path(latest["snapshot"]).write_text("tampered")
        self.assertEqual([c["handoff"] for c in links()],["invalid","stale"])
        (Path(children[1])/"state.json").unlink()
        self.assertEqual(links()[1]["handoff"],"invalid")

    def test_retry_history_survives_supplements(self):
        with patch.object(squad,"invoke",side_effect=RuntimeError("timeout")), self.assertRaises(RuntimeError):
            self.step("research","--root",self.root,"--brief",self.plan,"--timeout","1")
        self.approved()
        with patch.object(squad,"invoke",side_effect=RuntimeError("offline")), self.assertRaises(RuntimeError):
            self.step("research","--root",self.root,"--brief",self.plan)
        self.fake("research")
        st=self.step("status")
        records=st["acp_attempts"]
        self.assertEqual([a["status"] for a in records],["failed","complete","complete","failed","complete"])
        self.assertEqual(records[0]["error"],"timeout")
        self.assertEqual(records[0]["timeout"],1)
        self.assertEqual(records[2]["verdict"],"pass")
        self.assertEqual(records[-1]["plan_sha"],st["approval"]["plan_sha"])
        self.assertEqual(st["phase"],"approved")

    def test_single_entry_legacy_run_resumes(self):
        state = Path(self.run)/"state.json"
        state.write_text('{"phase":"new"}', encoding="utf-8")
        self.approved()
        self.assertEqual(self.step("develop")["implementer"], "unity_developer")
        self.fake("code-review")
        self.assertEqual(self.step("test", "--changes", self.diff)["phase"], "testing")

    def test_default_shared_work_and_explicit_split(self):
        before=set(self.root.iterdir())
        for args in [("--parent-run",self.run),("--parent-run",self.run,"--independent"," "),
                     ("--independent","unlinked")]:
            with self.assertRaisesRegex(ValueError,"independent"):
                self.call("new","--base",self.root,"--team","crash",*args)
        state=Path(self.run)/"state.json"
        unmodified=state.read_bytes()
        for role in (squad.CRASH,"unity_rendering_investigator",squad.TESTER):
            args=("--role",role,"--question","Check the original reproduction")
            advice=self.step("assist",*args)
            self.assertEqual(advice["dispatch"]["agent_type"],role)
            if role==squad.TESTER:
                self.assertEqual(advice["dispatch"]["mode"],"test_design_only")
        self.assertEqual(state.read_bytes(),unmodified)
        for role in (squad.CRASH,"unity_rendering_investigator",squad.TESTER):
            args=("--role",role,"--question","Check the original reproduction")
            job = self.step("assist", *args, "--assign")["dispatch"]
            for _ in range(2):
                self.step("assist", *args, "--assignment-id", job["assignment_id"],
                          "--agent-id", role+"-1", "--report", self.plan)
            self.assertEqual(self.step("assist",*args)["dispatch"]["previous_agent_id"],role+"-1")
        st=self.step("status")
        self.assertEqual(len(st["assists"]),3)
        self.assertNotIn("children",st)
        self.assertEqual(set(self.root.iterdir()),before)
        self.assertEqual((st["team"],st["phase"],st["suggested_lead"]),("engine","new","unity_architect"))
        self.assertNotIn("approval",st)
        with self.assertRaises(ValueError): self.step("test","--changes",self.diff)
        self.assertEqual(st["assists"][0]["handoff"],"ready")
        self.approved()
        self.assertEqual(self.step("status")["assists"][0]["handoff"],"stale")
        Path(st["assists"][0]["snapshot"]).write_text("tampered")
        self.assertEqual(self.step("status")["assists"][0]["handoff"],"invalid")

    def test_vcs_is_shared_and_never_creates_a_squad(self):
        before=set(self.root.iterdir())
        standalone=self.call("vcs","--task","inspect worktree")
        self.assertIsNone(standalone["run"])
        self.assertEqual(standalone["dispatch"]["agent_type"],"unity_vcs_engineer")
        self.assertEqual(standalone["dispatch"]["mode"],"inspect")
        self.assertEqual(set(standalone["dispatch"]["skills"]),{"bytedance-auth","bytedance-codebase"})
        with self.assertRaisesRegex(ValueError,"--run"):
            self.call("vcs","--task","sync","--agent-id","op","--report",self.plan)
        self.assertEqual(set(self.root.iterdir()),before)
        for team in squad.TEAMS:
            self.run=self.call("new","--base",self.root,"--team",team)["run"]
            original=self.step("status")
            for op in squad.VCS_ACTIONS:
                result=self.step("vcs","--operation",op,"--task","scoped operation")
                self.assertEqual(result["dispatch"]["mode"],op)
            self.assertEqual(original,self.step("status"))
            self.step("vcs","--operation","mr-status","--task","check MR","--agent-id","op","--report",self.plan)
            advice=self.step("assist","--role",squad.VCS,"--question","check branch")
            self.assertEqual(advice["dispatch"]["previous_agent_id"],"op")
            current=self.step("status")
            self.assertEqual(current.pop("assists")[0]["mode"],"mr-status")
            self.assertEqual(current,original)

    def test_assist_cannot_replace_author_or_grant_test(self):
        with self.assertRaisesRegex(ValueError,"current lead"):
            self.step("assist","--role","unity_architect","--question","same lead")
        with self.assertRaisesRegex(ValueError,"both"):
            self.step("assist","--role",squad.TESTER,"--question","cases","--agent-id","t")
        self.step("assist","--role",squad.CRASH,"--question","stack","--agent-id","c","--report",self.plan)
        self.approved()
        with self.assertRaisesRegex(ValueError,"crash lead"): self.step("develop","--crash-author-id","c")
        self.step("develop")
        with self.assertRaises(ValueError): self.step("test","--changes",self.diff)

    def test_same_tester_for_every_team_only_after_exact_review(self):
        for team in squad.TEAMS:
            self.run=self.call("new","--base",self.root,"--team",team)["run"]
            self.assertNotEqual(self.step("status")["dispatch"]["agent_type"],squad.TESTER)
            self.approved()
            self.step("develop")
            reviewed=self.fake("code-review")
            result=self.step("test","--changes",self.diff)
            self.assertEqual(result["dispatch"]["agent_type"],squad.TESTER)
            self.assertEqual(result["dispatch"]["changes_sha"],reviewed["changes_sha"])
            self.assertNotIn("children",result)
            with self.assertRaises(ValueError): self.step("test","--changes",self.plan)

    def test_investigation_is_not_approval(self):
        for lead in squad.SPECIALISTS:
            args = ("--lead", lead, "--agent-id", lead, "--report", self.plan)
            with self.assertRaisesRegex(ValueError, "different supporting"):
                self.step("investigate", *args, "--assist", lead)
            self.step("investigate", *args)
            st = self.step("investigate", *args)
        self.assertEqual(len(st["investigations"]), 3)
        self.assertEqual(st["phase"], "investigated")
        with self.assertRaises(ValueError):
            self.step("develop", "--crash-author-id", squad.CRASH)
        with self.assertRaisesRegex(ValueError, "research first"):
            self.fake("plan-review")
        self.approved()
        with self.assertRaisesRegex(ValueError, "crash lead"):
            self.step("develop", "--crash-author-id", "unity_performance_engineer")
        self.assertEqual(self.step("develop")["implementer"], "unity_developer")

    def test_crash_lead_repairs_and_replies_as_original_author(self):
        author = "codex-code-review"
        self.step("investigate", "--lead", squad.CRASH, "--agent-id", author,
                  "--assist", "unity_rendering_investigator", "--report", self.plan)
        sha = self.approved()
        st = self.step("develop", "--crash-author-id", author)
        self.assertEqual(st["implementer"], squad.CRASH)
        with self.assertRaisesRegex(ValueError, "original crash"):
            self.fake("code-review", extra=("--author-id", "another"))
        self.fake("code-review", "revise")
        self.assertEqual(self.step("develop")["crash_author_id"], author)
        self.fake("code-review")
        ident = Path(self.run)/"dialogue"/("code-"+sha)/"author.json"
        self.assertEqual(json.loads(ident.read_text()), dict(role=squad.CRASH, agent_id=author))
        self.assertEqual(self.step("test", "--changes", self.diff)["phase"], "testing")

    def test_supplement_preserves_tested_candidate(self):
        self.approved()
        self.step("develop")
        self.fake("code-review")
        original = self.step("test", "--changes", self.diff)
        original.pop("dispatch")
        self.step("investigate", "--lead", "unity_performance_engineer", "--agent-id", "perf",
                  "--report", self.plan)
        self.fake("research")
        st = self.step("status")
        for key, value in original.items():
            self.assertEqual(st[key], value)
        record = st["investigations"][0]
        self.assertEqual(record["changes_sha"], original["changes_sha"])
        self.assertEqual(Path(record["snapshot"]).read_bytes(), self.plan.read_bytes())
        self.assertTrue(Path(st["supplemental_research"][0]).is_file())

    def test_order_and_changed_diff(self):
        with self.assertRaises(ValueError):
            self.step("develop")
        self.fake("research")
        s = self.fake("plan-review")
        self.assertEqual(s["phase"], "awaiting_user")
        with self.assertRaises(ValueError):
            self.step("develop")
        with self.assertRaises(ValueError):
            self.step("test", "--changes", self.diff)
        with self.assertRaises(ValueError):
            self.step("approve","--plan-sha","wrong","--reply","批准")
        self.step("approve","--plan-sha",s["plan_sha"],"--reply","合成测试：批准这一版")
        with self.assertRaises(ValueError):
            self.step("test", "--changes", self.diff)
        self.step("develop")
        with self.assertRaises(ValueError):
            self.step("test", "--changes", self.diff)
        self.fake("code-review","revise")
        with self.assertRaises(ValueError):
            self.step("test", "--changes", self.diff)
        self.step("develop")
        self.fake("code-review")
        self.assertEqual(self.step("test","--changes",self.diff)["phase"], "testing")
        self.diff.write_text("different diff", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.step("test", "--changes", self.diff)

    def test_new_review_revokes_earlier_approval(self):
        old = self.approved()
        self.plan.write_text("Test plan v2", encoding="utf-8")
        s = self.fake("plan-review","insufficient_evidence")
        self.assertEqual(s["phase"],"revise_plan")
        for sha in [old,s["plan_sha"]]:
            with self.assertRaises(ValueError):
                self.step("approve","--plan-sha",sha,"--reply","批准")
        with self.assertRaises(ValueError):
            self.step("develop")

    def test_snapshot_changed_blocks_dispatch(self):
        sha = self.approved()
        (Path(self.run)/f"plan-{sha}.md").write_text("modified",encoding="utf-8")
        with self.assertRaises(ValueError):
            self.step("develop")

    def test_provider_failure_closes_gate_and_is_visible(self):
        self.approved()
        with patch.object(squad,"invoke",side_effect=RuntimeError("no credits")), self.assertRaises(RuntimeError):
            self.step("plan-review","--root",self.root,"--plan",self.plan,"--author-note",self.plan,"--author-id","codex-plan-review","--author-position","agree")
        s = self.step("status")
        self.assertEqual((s["phase"],s["last_error"]),("plan_review_failed","no credits"))
        self.assertEqual(s["acp_attempts"][-1]["error"],"no credits")
        with self.assertRaises(ValueError):
            self.step("develop")



    def test_two_authors_separate_logs_and_exact_revision(self):
        self.fake("research")
        first=self.fake("plan-review",position="discuss")
        self.assertEqual(first["phase"],"revise_plan")
        second=self.fake("plan-review")
        self.step("approve","--plan-sha",second["plan_sha"],"--reply","批准此版")
        self.step("develop"); self.fake("code-review","insufficient_evidence")
        s=self.fake("code-review")
        dirs=Path(self.run)/"dialogue"
        for sub in ["plan","code-"+s["plan_sha"]]:
            logs=list((dirs/sub).glob("0*.json")); self.assertEqual(len(logs),2)
            self.assertEqual(len({json.loads(p.read_text(encoding="utf-8"))["artifact_sha"] for p in logs}),1)
        sha=s["changes_sha"]; self.diff.write_text("new bytes",encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"--replaces"): self.fake("code-review")
        self.assertFalse(self.step("status")["acp_code_pass"])
        self.fake("code-review",position="discuss",extra=("--replaces",sha))
        with self.assertRaises(ValueError): self.step("test","--changes",self.diff)
        self.fake("code-review"); self.step("test","--changes",self.diff)

    def test_refuse_author_switch(self):
        self.fake("research"); self.fake("plan-review",position="discuss")
        with self.assertRaisesRegex(ValueError,"original author"):
            self.step("plan-review","--root", self.root,"--plan",self.plan,"--author-id","different",
                      "--author-note",self.plan,"--author-position","agree")

    def reviewed(self):
        self.approved()
        self.step("develop")
        return self.fake("code-review")

    def report(self, job, agent="qa", resolved=None, **statuses):
        path = self.root/"results.json"
        cases = {key: dict(status=status, evidence="log: " + key) for key, status in statuses.items()}
        paths = {"com.demo": str(self.package)} if hasattr(self, "package") else {}
        path.write_text(json.dumps(dict(cases=cases, resolved_packages=paths if resolved is None else resolved,
                                        environment="fixture", command="synthetic",
                                        exit_code=0, uncovered=[])), encoding="utf-8")
        return self.step("test-result", "--assignment-id", job["assignment_id"],
                         "--agent-id", agent, "--report", path)

    def accept(self, reviewer="owner"):
        return self.step("accept", "--agent-id", reviewer, "--summary", "Checked per-case evidence")

    def test_partial_result_retest_and_independent_acceptance(self):
        self.fake("research")
        plan = self.fake("plan-review", extra=("--case", "Editor", "--case", "GPU", "--case", "Player"))
        self.step("approve", "--plan-sha", plan["plan_sha"], "--reply", "approve fixture")
        self.step("develop")
        self.fake("code-review")
        args = ("test", "--changes", self.diff, "--agent-id", "qa")
        with self.assertRaisesRegex(ValueError, "independent"):
            self.step("test", "--changes", self.diff, "--agent-id", "codex-code-review")
        job = self.step(*args)["dispatch"]
        self.assertEqual(self.step(*args)["dispatch"], job)
        with self.assertRaisesRegex(ValueError, "Wrong tester"):
            self.report(job, "other", GPU="pass")
        with self.assertRaisesRegex(ValueError, "undeclared"):
            self.report(job, extra="pass")
        first = self.report(job, Editor="pass", GPU="fail", Player="not_run")
        self.assertEqual(first, self.report(job, Editor="pass", GPU="fail", Player="not_run"))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.report(job, GPU="pass")
        self.assertEqual(self.step("status")["progress"]["remaining"], ["GPU", "Player"])
        with self.assertRaisesRegex(ValueError, "Unpassed"):
            self.accept()
        with self.assertRaisesRegex(ValueError, "acceptance"):
            self.step("finish", "--summary", "too early")
        job = self.step(*args, "--mode", "regression")["dispatch"]
        self.report(job, GPU="pass", Player="blocked")
        with self.assertRaisesRegex(ValueError, "Player"):
            self.accept()
        self.report(self.step(*args)["dispatch"], Player="pass")
        for actor in ("qa", "codex-code-review"):
            with self.assertRaisesRegex(ValueError, "independent"):
                self.accept(actor)
        self.assertEqual(self.accept()["phase"], "accepted")
        done = self.step("finish", "--summary", "Delivered")
        self.assertEqual(done["phase"], "completed")
        self.assertEqual(len(done["assignments"]), 3)
        with self.assertRaisesRegex(ValueError, "completed"):
            self.step("develop")

    def test_evidence_tamper_and_loaded_binary_change(self):
        self.reviewed()
        job = self.step("test", "--changes", self.diff)["dispatch"]
        with self.assertRaisesRegex(ValueError, "independent"):
            self.report(job, "codex-code-review", default="pass")
        self.report(job, default="pass")
        evidence = next(Path(self.run).glob("test-*.json"))
        raw = evidence.read_bytes()
        evidence.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Modified test"):
            self.accept()
        evidence.write_bytes(raw)
        self.accept()
        self.binary.write_bytes(b"build-2")
        with self.assertRaisesRegex(ValueError, "artifacts"):
            self.step("finish", "--summary", "wrong build")
        resumed = self.step("resume")
        self.assertEqual(resumed["phase"], "code_pass")
        self.assertTrue(resumed["acp_code_pass"])
        self.assertTrue(resumed["environment_pending"])
        with self.assertRaisesRegex(ValueError, "prepare-test"):
            self.step("test", "--changes", self.diff)
        job = self.prepare_env()
        self.report(job, environment="pass")
        self.assertEqual(self.step("test", "--changes", self.diff)["phase"], "testing")

    def test_late_assist_and_late_test_stay_on_old_version(self):
        original = self.reviewed()
        args = ("assist", "--role", squad.CRASH, "--question", "first failure")
        a = self.step(*args, "--assign", "--agent-id", "crash")["dispatch"]
        b = self.step("assist", "--role", squad.CRASH, "--question", "other", "--assign")["dispatch"]
        job = self.step("test", "--changes", self.diff)["dispatch"]
        self.diff.write_text("new version")
        self.fake("code-review", extra=("--replaces", original["changes_sha"]))
        with self.assertRaisesRegex(ValueError, "match"):
            self.step(*args, "--assignment-id", b["assignment_id"], "--agent-id", "crash", "--report", self.plan)
        for _ in range(2):
            self.step(*args, "--assignment-id", a["assignment_id"], "--agent-id", "crash", "--report", self.plan)
        self.step(*args, "--agent-id", "legacy", "--report", self.plan)
        reports = self.step("status")["assists"]
        self.assertEqual([r["handoff"] for r in reports], ["stale", "unverified"])
        self.assertEqual(reports[0]["changes_sha"], original["changes_sha"])
        current = self.report(job, default="pass")
        self.assertTrue(current["assignments"][job["assignment_id"]]["result"]["stale"])
        self.assertEqual(current["phase"], "code_pass")
        self.assertFalse(self.step("status")["progress"]["outcomes"])

    def test_preparation_and_reproduction_are_separate_from_verification(self):
        for mode, goal, outcome, phase in (("environment", None, "pass", "prepared"),
                                           ("reproduction", "setup_only", "ready", "prepared"),
                                           ("reproduction", "observe", "reproduced", "reproduced"),
                                           ("reproduction", "observe", "not_reproduced", "not_reproduced")):
            self.run = self.call("new", "--base", self.root, "--task", "keep Play Mode")["run"]
            extra = ("--goal", goal) if goal else ()
            job = self.step("prepare-test", "--mode", mode, "--scope", "keep Play Mode", *extra)["dispatch"]
            if goal:
                with self.assertRaisesRegex(ValueError, "Invalid outcome"):
                    self.report(job, **{goal: "pass"})
            self.assertEqual(self.report(job, **{goal or mode: outcome})["phase"], phase)
            with self.assertRaises(ValueError):
                self.accept()
            self.assertEqual(self.step("finish", "--summary", outcome)["delivery"]["from_phase"], phase)

    def test_block_and_resume_with_live_reader(self):
        self.run = self.call("new", "--base", self.root, "--team", "bugfix", "--task", "闪屏")["run"]
        self.step("investigate", "--lead", "unity_architect", "--agent-id", "lead-2", "--report", self.plan)
        job = self.step("prepare-test", "--mode", "environment", "--scope", "check", "--agent-id", "qa")
        self.step("block", "--owner", "qa", "--reason", "offline", "--until", "login restored")
        with self.assertRaises(ValueError):
            self.step("resume")
        with squad.lock(Path(self.run)):
            st = self.step("handoff")
            self.assertEqual(self.step("status"), st)
            self.assertEqual(len(self.call("list", "--base", self.root)), 2)
        self.assertEqual(st["dispatch"]["agent_type"], "unity_architect")
        self.assertEqual(st["dispatch"]["agent_id"], "lead-2")
        self.assertEqual(st["progress"]["task"], "闪屏")
        self.assertEqual(st["progress"]["tester_id"], "qa")
        resumed = self.step("resume", "--scene", "login restored")
        self.assertEqual(resumed["progress"]["next_step"], "test-result")
        self.assertEqual(resumed["active_test"], job["active_test"])
        self.report(job["dispatch"], environment="blocked")
        with self.assertRaises(ValueError):
            self.step("finish", "--summary", "incomplete")

    def test_vcs_sync_without_verifiable_git_revokes_pass(self):
        self.reviewed()
        result = self.step("vcs", "--operation", "git-sync", "--task", "sync", "--agent-id", "op",
                           "--report", self.plan)
        self.assertEqual(result["phase"], "revise_code")
        with self.assertRaises(ValueError):
            self.step("test", "--changes", self.diff)

    def test_atomic_replace_retries_only_transient_failures(self):
        path = Path(self.run)/"state.json"
        replace = os.replace
        calls = []
        def flaky(src, dst):
            calls.append(dst)
            if len(calls) < 3:
                raise PermissionError(13, "sharing violation")
            replace(src, dst)
        with patch.object(os, "replace", side_effect=flaky), patch("runtime.time.sleep"):
            squad.write(path, {"phase": "ok"})
        self.assertEqual(len(calls), 3)
        for exc, count in ((PermissionError(13, "locked"), 7), (OSError(28, "disk full"), 1)):
            with patch.object(os, "replace", side_effect=exc) as op, patch("runtime.time.sleep"):
                with self.assertRaises(OSError):
                    squad.write(path, {"phase": "lost"})
                self.assertEqual(op.call_count, count)
            self.assertEqual(json.loads(path.read_bytes()), {"phase": "ok"})
            self.assertFalse(list(path.parent.glob("*.tmp")))

    def test_real_git_scope_index_untracked_and_head(self):
        import shutil
        import subprocess
        if not shutil.which("git"):
            self.skipTest("Git not installed")
        repo = self.root/"repo"
        repo.mkdir()
        def git(*args):
            subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", *args], cwd=repo, check=True, capture_output=True)
        git("init")
        (repo/"src").mkdir()
        code = repo/"src"/"code.txt"
        code.write_text("base")
        git("add", ".")
        git("commit", "-m", "initial")
        self.workspace.write_text(json.dumps({"git": [{"root": str(repo), "paths": ["src"]}]}))
        self.reviewed()
        (repo/"outside").write_text("untouched")
        self.assertTrue(self.step("check")["verified"])
        new = repo/"src"/"new"
        new.write_text("new")
        with self.assertRaisesRegex(ValueError, "git"):
            self.step("test", "--changes", self.diff)
        new.unlink()
        code.write_text("edited")
        with self.assertRaisesRegex(ValueError, "git"):
            self.step("check")
        saved = squad.candidate.capture({"git": [{"root": str(repo)}]})
        git("add", "src")
        with self.assertRaisesRegex(ValueError, "git"):
            squad.candidate.verify(saved)
        git("commit", "-m", "new base")
        with self.assertRaisesRegex(ValueError, "git"):
            self.step("test", "--changes", self.diff)

    def test_upm_lock_and_artifact_identity(self):
        pkg = self.root/"pkg"
        pkg.mkdir()
        (pkg/"package.json").write_text('{"name":"pkg"}')
        manifest = self.root/"manifest.json"
        manifest.write_text('{"dependencies":{"pkg":"file:pkg"}}')
        lock = self.root/"packages-lock.json"
        lock.write_text('{"dependencies":{"pkg":{"version":"file:pkg"}}}')
        loaded = self.root/"loaded.dll"
        loaded.write_bytes(self.binary.read_bytes())
        spec = dict(upm=dict(manifest=str(manifest), packages={"pkg": str(pkg)}),
                    artifacts=[dict(path=str(self.binary), loaded=str(loaded))])
        saved = squad.candidate.capture(spec)
        loaded.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "Loaded artifact"):
            squad.candidate.verify(saved)
        loaded.write_bytes(self.binary.read_bytes())
        lock.write_text('{"dependencies":{"pkg":{"version":"file:old"}}}')
        with self.assertRaisesRegex(ValueError, "packages-lock"):
            squad.candidate.verify(saved)

    def test_p4_have_cl_local_and_mapping(self):
        spec = dict(p4=dict(root=str(self.root), port="server:123", user="user", client="fixture",
                            files=[self.binary.name]))
        info = dict(clientName="fixture", clientRoot=str(self.root), clientStream="//project/dev")
        fstat = dict(clientFile=str(self.binary), depotFile="//project/dev/editor", haveRev="12", change="91")
        def query(root, argv):
            self.assertTrue("info" in argv or "fstat" in argv)
            return json.dumps(info if "info" in argv else fstat).encode()
        with patch.object(squad.candidate, "command", side_effect=query):
            saved = squad.candidate.capture(spec)
            for key in ("change", "haveRev"):
                original = fstat[key]
                fstat[key] = "123"
                with self.assertRaisesRegex(ValueError, "p4"):
                    squad.candidate.verify(saved)
                fstat[key] = original
            self.binary.write_bytes(b"local")
            with self.assertRaisesRegex(ValueError, "p4"):
                squad.candidate.verify(saved)
            info["clientName"] = "wrong"
            with self.assertRaisesRegex(ValueError, "mismatch"):
                squad.candidate.verify(saved)

    def test_bind_and_explicit_author_recovery_requires_new_review(self):
        self.reviewed()
        job = self.step("test", "--changes", self.diff)["dispatch"]
        bind = ("bind", "--assignment-id", job["assignment_id"], "--agent-id")
        with self.assertRaisesRegex(ValueError, "independent"):
            self.step(*bind, "codex-code-review")
        self.step(*bind, "qa")
        with self.assertRaisesRegex(ValueError, "Cannot change"):
            self.step(*bind, "qa2")
        self.assertEqual(self.step("status")["progress"]["current_agent_id"], "qa")
        self.step("block", "--reason", "old author unavailable", "--owner", "qa", "--until", "transfer")
        resumed = self.step("resume", "--scene", "evidence saved", "--takeover", "next", "--scope", "full")
        self.assertEqual(resumed["phase"], "revise_code")
        self.assertEqual(resumed["transfers"][0]["previous"], "codex-code-review")
        with self.assertRaises(ValueError):
            self.step("test", "--changes", self.diff)
        self.step("develop", "--agent-id", "next")
        with self.assertRaisesRegex(ValueError, "original author"):
            self.fake("code-review")
        self.fake("code-review", extra=("--author-id", "next"))
        with self.assertRaisesRegex(ValueError, "independent"):
            self.step("test", "--changes", self.diff, "--agent-id", "codex-code-review")
        self.assertEqual(self.step("test", "--changes", self.diff, "--agent-id", "qa")["phase"], "testing")

    def test_same_diff_re_review_starts_fresh_results(self):
        self.reviewed()
        job = self.step("test", "--changes", self.diff)["dispatch"]
        self.report(job, default="pass")
        self.fake("code-review")
        self.assertEqual(self.step("status")["progress"]["remaining"], ["default"])
        with self.assertRaises(ValueError):
            self.accept()

    def test_preparation_resume_does_not_reuse_changed_scene(self):
        args = ("prepare-test", "--mode", "environment", "--workspace", self.workspace, "--scope", "check")
        first = self.step(*args)["dispatch"]
        self.step("block", "--reason", "offline", "--owner", "qa", "--until", "ready")
        self.binary.write_bytes(b"replacement")
        resumed = self.step("resume", "--scene", "replaced")
        self.assertEqual(resumed["phase"], "preparation_incomplete")
        new = self.step(*args)["dispatch"]
        self.assertNotEqual(new["candidate_sha"], first["candidate_sha"])
        late = self.report(first, environment="pass")
        self.assertEqual(late["active_test"], new["assignment_id"])
        self.assertTrue(late["assignments"][first["assignment_id"]]["result"]["stale"])

    def test_unscoped_or_malformed_workspace_is_rejected(self):
        for spec in ({}, {"git": []}, {"git": ["path"]}, {"artifacts": "file"}, {"p4": []}):
            with self.assertRaises(ValueError):
                squad.candidate.capture(spec)
        saved = squad.candidate.capture({"artifacts": [str(self.binary)]})
        saved["observed"].clear()
        with self.assertRaisesRegex(ValueError, "checksum"):
            squad.candidate.verify(saved)

    def upm_fixture(self, p4=False):
        self.package = self.root/"source"/"com.demo"
        self.package.mkdir(parents=True)
        (self.package/"package.json").write_text('{"name":"com.demo","version":"1.0.0"}')
        self.manifest = self.root/"Packages"/"manifest.json"
        self.manifest.parent.mkdir()
        self.upm_lock = self.manifest.with_name("packages-lock.json")
        self.old_ref = "file:" + (self.root/"PackageRepo"/"com.demo").as_posix()
        self.target = "file:" + self.package.as_posix()
        self.manifest.write_text(json.dumps({"dependencies": {"com.demo": self.old_ref, "keep": "file:../keep"}},
                                            indent=2), encoding="utf-8")
        self.resolve_fixture(self.old_ref)
        spec = dict(upm=dict(manifest=str(self.manifest), packages={"com.demo": str(self.package)}),
                    artifacts=[str(self.binary)])
        if p4:
            spec["p4"] = dict(root=str(self.root), port="server:123", user="user", client="fixture",
                              files=["Packages/manifest.json", "Packages/packages-lock.json", self.plan.name])
        self.workspace.write_text(json.dumps(spec))
        self.run = self.call("new", "--base", self.root, "--workspace", self.workspace)["run"]

    def resolve_fixture(self, ref):
        # Simulate Unity's output only. switch-upm must never edit this file.
        self.upm_lock.write_text(json.dumps({"dependencies": {"com.demo": {"version": ref, "source": "local"}}}))

    def prepare_env(self, *extra):
        return self.step("prepare-test", "--mode", "environment", "--scope", "switch selected local references",
                         "--agent-id", "qa", *extra)["dispatch"]

    def switch(self, job, agent="qa"):
        return self.step("switch-upm", "--assignment-id", job["assignment_id"], "--agent-id", agent)

    def test_switch_upm_full_review_prepare_resolve_verify_accept(self):
        self.upm_fixture()
        original = self.manifest.read_bytes()
        self.binary.unlink()
        review = self.reviewed()
        self.assertEqual(self.manifest.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, "prepare-test"):
            self.step("test", "--changes", self.diff)
        job = self.prepare_env()
        self.assertEqual(job["upm"]["packages"]["com.demo"]["before"], self.old_ref)
        self.assertEqual(Path(job["upm"]["snapshot"]).read_bytes(), original)
        with self.assertRaisesRegex(ValueError, "manifest source mismatch"):
            self.report(job, environment="pass")
        with self.assertRaisesRegex(ValueError, "Bind"):
            self.switch(job, "intruder")
        before_lock = self.upm_lock.read_bytes()
        operation = self.switch(job)
        self.assertEqual(operation, self.switch(job))
        self.assertEqual(self.upm_lock.read_bytes(), before_lock)
        self.assertEqual(self.manifest.read_bytes(), original.replace(self.old_ref.encode(), self.target.encode()))
        with self.assertRaisesRegex(ValueError, "packages-lock"):
            self.report(job, environment="pass")
        self.resolve_fixture(self.target)
        with self.assertRaises(FileNotFoundError):
            self.report(job, environment="pass")
        self.binary.write_bytes(b"built after review")
        with self.assertRaisesRegex(ValueError, "Unity resolved package mismatch"):
            self.report(job, environment="pass", resolved={"com.demo": str(self.root)})
        st = self.report(job, environment="pass")
        self.assertEqual(st["phase"], "code_pass")
        self.assertEqual(st["review_id"], review["review_id"])
        self.assertEqual(st["candidate"]["sha"], review["candidate"]["sha"])
        with self.assertRaises(ValueError):
            self.switch(job)
        with self.assertRaises(ValueError):
            self.step("finish", "--summary", "environment only")
        verification = self.step("test", "--changes", self.diff, "--agent-id", "qa")["dispatch"]
        self.assertEqual(verification["environment_sha"], st["environment"]["sha"])
        self.report(verification, default="pass")
        self.accept()
        self.assertEqual(self.step("finish", "--summary", "verified")["phase"], "completed")

    def test_post_review_cannot_replace_targets_or_bypass_blocked_setup(self):
        self.upm_fixture()
        self.reviewed()
        other = self.root/"other.json"
        other.write_text(json.dumps(dict(artifacts=[str(self.binary)])))
        with self.assertRaisesRegex(ValueError, "workspace"):
            self.prepare_env("--workspace", other)
        with self.assertRaisesRegex(ValueError, "independent"):
            self.prepare_env("--agent-id", "codex-code-review")
        with self.assertRaisesRegex(ValueError, "Only environment"):
            self.step("prepare-test", "--mode", "reproduction", "--scope", "observe", "--goal", "observe")
        job = self.prepare_env()
        self.report(job, environment="blocked")
        with self.assertRaisesRegex(ValueError, "prepare-test"):
            self.step("test", "--changes", self.diff)
        retry = self.prepare_env()
        self.assertNotEqual(job["assignment_id"], retry["assignment_id"])
        self.switch(retry)
        self.resolve_fixture(self.target)
        self.report(retry, environment="pass")
        first = self.step("test", "--changes", self.diff)["dispatch"]
        self.report(first, default="pass")
        self.resolve_fixture(self.old_ref)
        with self.assertRaisesRegex(ValueError, "packages-lock"):
            self.accept()
        retry = self.prepare_env()
        self.assertFalse(retry["upm"]["packages"]["com.demo"]["switch"])
        self.resolve_fixture(self.target)
        self.report(retry, environment="pass")
        self.assertEqual(self.step("status")["progress"]["remaining"], ["default"])
        with self.assertRaises(ValueError):
            self.accept()

    def test_prepare_preserves_unrelated_dependencies_and_review_identity(self):
        self.upm_fixture()
        self.reviewed()
        job = self.prepare_env()
        self.manifest.write_text(self.manifest.read_text().replace("../keep", "../wrong"))
        with self.assertRaisesRegex(ValueError, "upm_source"):
            self.switch(job)
        self.assertEqual(self.step("resume")["phase"], "revise_code")

    def test_p4_edit_allowed_only_for_manifest_and_not_business_changes(self):
        self.edited = False
        def query(root, argv):
            if "info" in argv:
                return json.dumps(dict(clientName="fixture", clientRoot=str(self.root), clientStream="//game/dev")).encode()
            rows = []
            for file in argv[argv.index("-T")+2:]:
                path = Path(file)
                row = dict(clientFile=file, depotFile="//game/dev/"+path.name, haveRev="12")
                if self.edited and path == self.manifest:
                    row.update(action="edit", change="99")
                rows.append(json.dumps(row))
            return "\n".join(rows).encode()
        with patch.object(squad.candidate, "command", side_effect=query):
            self.upm_fixture(p4=True)
            self.reviewed()
            job = self.prepare_env()
            with self.assertRaisesRegex(ValueError, "p4 edit"):
                self.switch(job)
            self.edited = True
            self.switch(job)
            self.resolve_fixture(self.target)
            self.report(job, environment="pass")
            self.plan.write_text("unrelated business edit")
            with self.assertRaisesRegex(ValueError, "p4"):
                self.step("test", "--changes", self.diff)
            self.assertEqual(self.step("resume")["phase"], "revise_code")

    def test_pre_review_prepare_and_resume_after_manifest_switch(self):
        self.upm_fixture()
        job = self.prepare_env()
        self.switch(job)
        self.step("block", "--reason", "waiting for Unity", "--owner", "qa", "--until", "resolved")
        self.resolve_fixture(self.target)
        self.assertEqual(self.step("resume", "--scene", "resolved")["active_test"], job["assignment_id"])
        self.assertEqual(self.report(job, environment="pass")["phase"], "prepared")
        self.assertEqual(self.step("finish", "--summary", "setup")["phase"], "completed")
