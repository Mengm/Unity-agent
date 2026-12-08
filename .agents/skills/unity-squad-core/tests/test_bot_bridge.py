"""Synthetic transport and deployment tests. Never contact a live Orca server."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import bot_bridge as bots
import orca_dispatch as oc
import squad


class BotFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run = Path(tmp.name)
        self.folder = self.run/"dialogue/plan"
        self.folder.mkdir(parents=True)
        self.role = bots.REVIEWER
        self.cfg = dict(target="server", worker_host="local-exec", workspace=dict(id="workspace", path=str(self.run)),
                        roles={self.role:dict(id="review", name="Reviewer", agent="antigravity")})
        self.calls = []
        self.token = None
        self.answer = dict(stage="plan-review", artifact_sha="sha", verdict="revise", report="missing case")
        for mock in (patch.object(bots,"profile",return_value=self.cfg),patch.object(oc,"cli",side_effect=self.fake),
                     patch.object(bots,"acp_skills",return_value=Path(__file__).resolve().parents[2]),
                     patch.object(squad.antigravity,"invoke",side_effect=AssertionError("ACP review"))):
            mock.start()
            self.addCleanup(mock.stop)

    def fake(self,*args):
        self.calls.append(args)
        if args[:2] == ("terminal","create"):
            result = dict(terminal=dict(handle="sender"))
        elif args[:2] == ("orchestration","send"):
            self.assertIn("--on",args)
            self.token = args[args.index("--subject")+1]
            result = dict(message=dict(id="message"))
        elif args[:2] == ("bot","chats"):
            result = dict(chats=[dict(id="chat",title="from: "+self.token)])
        elif args[:2] == ("agent","read"):
            result = dict(orcaSessionId="chat",entries=[dict(role="user",text=self.token),
                          dict(role="assistant",text=json.dumps(dict(self.answer,request=self.token)))])
        else:
            self.fail(args)
        return dict(ok=True,result=result)

    def review(self, stage="plan-review"):
        return squad.invoke(stage,[self.run],"evidence",None,1,run_path=self.run,lock=squad.lock,
                            session_file=self.folder/"session.json",artifact_sha="sha")

    def test_two_rounds_keep_chat_and_direct_reviewer(self):
        first = self.review()
        self.assertEqual(first["verdict"],"revise")
        self.answer["verdict"]="pass"
        second = self.review()
        self.assertEqual(second["transport"],"orca-bot")
        self.assertNotEqual(first["request"],second["request"])
        self.assertEqual(second["conversation_id"],first["conversation_id"])
        self.assertEqual([v[v.index("--chat")+1] for v in self.calls if "--chat" in v], ["new","chat"])

    def test_wrong_sha_stops_gate_and_recovery_never_resends(self):
        self.answer["artifact_sha"]="wrong"
        with self.assertRaisesRegex(ValueError,"SHA"):
            self.review()
        self.answer["artifact_sha"]="sha"
        self.review()
        self.assertEqual(sum("--chat" in a for a in self.calls),1)

    def test_code_review_never_uses_acp(self):
        self.answer.update(stage="code-review",verdict="insufficient_evidence")
        self.assertEqual(self.review("code-review")["verdict"],"insufficient_evidence")

    def test_timeout_recovery(self):
        with patch.object(bots,"response",return_value=None), patch.object(bots.time,"monotonic",side_effect=[1,3]):
            with self.assertRaisesRegex(ValueError,"pending"):
                self.review()
        self.review()
        self.assertEqual(sum("--chat" in a for a in self.calls),1)

    def test_only_bound_bot_chat_and_current_request(self):
        req = dict(chat="chat",token="x")
        with patch.object(bots,"remote",side_effect=[dict(chats=[dict(id="unrelated",title="x")])]):
            self.assertIsNone(bots.response(self.cfg,self.role,req))
        stale = [dict(role="user",text="x"), dict(role="assistant",text='{"request":"previous"}')]
        with patch.object(bots,"remote",side_effect=[dict(chats=[dict(id="chat")]),dict(orcaSessionId="chat",entries=stale)]):
            self.assertIsNone(bots.response(self.cfg,self.role,req))

    def test_answer_card_requires_chat_request_bot_and_token(self):
        req = dict(chat="chat",token="nonce",message_id="m",sender_terminal="term")
        history = dict(orcaSessionId="chat",entries=[dict(role="user",text="nonce"),
                                                    dict(role="assistant",text="NO_REPLY")])
        card = dict(id="answer",type="status",body='{"request":"nonce","decision":"ready"}',
                    payload=dict(requestId="m",botAnswer=dict(**{"from":"Reviewer"})),
                    **{"from":"orca_session_id:chat on peer"})
        def read(*messages):
            with patch.object(bots,"remote",side_effect=[dict(chats=[dict(id="chat")]),history]), \
                 patch.object(oc,"cli",return_value=dict(ok=True,result=dict(messages=messages))) as cli:
                answer = bots.response(self.cfg,self.role,req)
                cli.assert_called_once_with("orchestration","check","--terminal","term","--all")
                return answer
        self.assertEqual(read(card)[0]["answer_message_id"],"answer")
        self.assertIsNone(read(dict(card,**{"from":"orca_session_id:other on peer"}),
                               dict(card,payload=dict(card["payload"],requestId="old")),
                               dict(card,payload=dict(card["payload"],botAnswer={"from":"other"})),
                               dict(card,body='{"request":"other"}')))
        with self.assertRaisesRegex(ValueError,"Ambiguous"):
            read(card,card)

    def test_wrong_worker_host_is_rejected(self):
        job=dict(role=self.role,workspace=str(self.run), worker_host="local-exec",
                 bot_request=dict(bot="review",target="server",workspace="workspace"),
                 dispatch="d",task_id="t",orca_run="r")
        shown=dict(dispatch=dict(id="d",taskId="t",runId="r"),server=dict(name="wrong"))
        with patch.object(bots,"remote",return_value=shown),self.assertRaisesRegex(ValueError,"host"):
            bots.observe(self.run,self.folder,job,squad.lock)

    def test_worker_spec_and_delivery_are_idempotent(self):
        job=dict(role=self.role,workspace=str(self.run),agent="codex")
        spec=self.folder/"task.md"
        spec.write_text("read only")
        for _ in range(2):
            bots.dispatch(self.run,self.folder,job,spec,None,None,None,squad.lock)
        self.assertEqual(sum("--chat" in a for a in self.calls),1)
        body=(self.folder/"bot/message.md").read_text(encoding="utf8")
        for expected in ("--on","local-exec","--worktree","read only",self.token):
            self.assertIn(expected,body)
        self.assertNotIn("new-child",body)

    def test_serial_queue_preserves_approvals_and_child_progress(self):
        first = self.run/"task-01"
        second = self.run/"task-02"
        child = self.run/"task-03"
        shared = dict(phase="awaiting_user",serial_workspace="fixed")
        oc.save(first/"state.json", dict(shared,created="1"))
        oc.save(second/"state.json", dict(shared,created="2"))
        oc.save(child/"state.json", dict(shared,created="3",serial_parent=str(first)))
        with self.assertRaisesRegex(ValueError,"earlier task"):
            bots.serial_turn(second,shared)
        bots.serial_turn(child,oc.load(child/"state.json"))
        oc.save(first/"state.json",dict(shared,created="1",phase="completed"))
        bots.serial_turn(second,shared)

    def test_review_rejects_author_identity(self):
        with self.assertRaisesRegex(ValueError,"own work"):
            bots.review("plan-review",[self.run],"text",None,1,run_path=self.run,lock=squad.lock,
                        artifact_sha="sha",author_id="orca_session_id:chat",session_file=self.folder/"session.json")
