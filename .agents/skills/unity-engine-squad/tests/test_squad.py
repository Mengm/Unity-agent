"""Offline acceptance cases. Synthetic actors, brief and diffs in a temporary directory."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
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
        self.run = self.call("new", "--base", self.root)["run"]

    def call(self, *parts):
        with patch.object(sys, "argv", ["squad.py", *map(str,parts)]):
            return squad.main()

    def step(self, name, *extras):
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
        self.assertEqual(resumed, parent)

    def test_routing_and_explicit_override(self):
        for task in ("SVT 异步首绘全黑","材质闪烁","导出 frame.rdc","black screen","RenderDoc 花屏"):
            result=self.call("new","--base",self.root,"--team","bugfix","--task",task)
            self.assertEqual(result["suggested_lead"],squad.RENDER)
            self.assertEqual(self.call("status","--run",result["run"])["dispatch"]["agent_type"],squad.RENDER)
        for task in ("Shader 编译失败","渲染模块打包失败","JNPM 依赖缺失",""):
            self.assertEqual(squad.routing("bugfix",task,None)[0],"unity_architect")
        for team in ("crash","engine","performance"):
            self.assertEqual(squad.routing(team,"先闪烁后 GPU Hang",None)[0],squad.TEAMS[team])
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
            self.call("investigate","--run",child,"--lead",squad.RENDER,"--agent-id","r","--report",self.plan)
        self.assertEqual(links()[0]["summary"],"Test plan v1")
        self.plan.write_text("second report")
        self.call("investigate","--run",children[0],"--lead",squad.RENDER,"--agent-id","r",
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
        for role in (squad.CRASH,squad.RENDER,squad.TESTER):
            args=("--role",role,"--question","Check the original reproduction")
            advice=self.step("assist",*args)
            self.assertEqual(advice["dispatch"]["agent_type"],role)
            if role==squad.TESTER:
                self.assertEqual(advice["dispatch"]["mode"],"test_design_only")
        self.assertEqual(state.read_bytes(),unmodified)
        for role in (squad.CRASH,squad.RENDER,squad.TESTER):
            args=("--role",role,"--question","Check the original reproduction")
            for _ in range(2):
                self.step("assist",*args,"--agent-id",role+"-1","--report",self.plan)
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
        with self.assertRaisesRegex(ValueError,"original Codex"):
            self.step("plan-review","--root", self.root,"--plan",self.plan,"--author-id","different",
                      "--author-note",self.plan,"--author-position","agree")
