import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapter import transaction
from claude import Loop
from orca_host import BOT, Host, identify, serial, await_final, RESULTS
from unittest.mock import patch
from test_preview import issue
import dispatcher


class LocalOrca:
    def __init__(self, root):
        self.root = root
        self.bots = [dict(id='claude-id', name=BOT, agent='claude', paused=False)]
        self.calls = []
        self.terminal = None
        self.mails = []
        self.chats = []
        self.state = 'done'
        self.entries = []
        self.lost_goal = False
        self.goal_turn = 'own'
        self.wait_status = 'done'
        self.lost = False

    def __call__(self, *args):
        self.calls.append(args)
        cmd = args[:2]
        def val(flag):
            return args[args.index(flag)+1]
        if cmd == ('bot', 'list'):
            return dict(bots=self.bots)
        if cmd == ('worktree', 'ps'):
            return dict(worktrees=[dict(path=str(self.root))])
        if cmd == ('terminal', 'create'):
            assert val('--worktree') == 'path:' + str(self.root)
            self.terminal = dict(handle='term_1', incarnationId='original', title=val('--title'))
            return dict(terminal=self.terminal)
        if cmd == ('orchestration', 'send'):
            assert val('--chat') == 'new' and val('--to') == 'bot:claude-id'
            chat = 'chat-' + str(len(self.chats))
            self.chats.append(dict(id=chat, home=False, closed=False))
            self.mails = [dict(id='root', from_handle='term_1', to_handle='orca_session_id:'+chat,
                               type='handoff', sequence=1, subject=val('--subject'), body=val('--body'))]
            if self.lost:
                raise OSError('send response lost')
            return {}
        if cmd == ('orchestration','check'):
            assert '--peek' in args and '--wait' in args
            event = self.outcomes.pop(0)
            if isinstance(event, str):
                self.reply(event)
            else:
                event()
            return dict(messages=[m for m in self.mails if m['to_handle'] == val('--terminal')])
        if cmd == ('orchestration','inbox'):
            if '--terminal' in args:
                return dict(messages=[m for m in self.mails if m['to_handle'] == val('--terminal')])
            return dict(messages=self.mails.copy())
        if cmd == ('bot','chats'):
            return dict(chats=self.chats)
        if cmd == ('agent', 'send'):
            assert args[2] == self.mails[0]['to_handle'] and len(args) == 4
            self.goal = args[3]
            self.entries = [dict(kind='message', role='user', text=self.goal)]
            if self.lost_goal:
                raise OSError('Goal response lost')
            return dict(status='accepted', receipt=dict(kind='chat', orcaSessionId=self.chats[-1]['id'],
                        requestId='request-1', delivery='admitted_queued'))
        if cmd == ('agent', 'wait'):
            assert args[2] == 'request-1'
            return dict(status=self.wait_status, turn=self.goal_turn, outcome='success',
                        orcaSessionId=self.chats[-1]['id'], requestId=args[2])
        if cmd == ('agent','read'):
            return dict(orcaSessionId=self.chats[-1]['id'],agent='claude',kind='chat',state=self.state,entries=self.entries)
        if cmd == ('terminal','list'):
            return dict(terminals=[self.terminal] if self.terminal else [],truncated=False)
        if cmd == ('terminal','close'):
            assert self.terminal and val('--terminal') == self.terminal['handle']
            self.terminal = None
            return {}
        raise AssertionError(args)

    def reply(self, state, **extra):
        root = self.mails[0]
        data = dict(status=state, summary='已处理', **extra)
        if state in RESULTS:
            data = dict(status='done', result=state, summary='已处理')
        self.mails.append(dict(id=str(len(self.mails)), sequence=len(self.mails)+1, type='status',
                               from_handle=root['to_handle'], to_handle=root['from_handle'],thread_id='root',
                               body=root['subject']+' '+json.dumps(data, ensure_ascii=False)))


class HostedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name in ('jnunity','jnunity-packages','Project-T3'):
            (self.root / name).mkdir()
        self.call = LocalOrca(self.root)
        self.rows = [issue(80001, 3), issue(80002, 3)]
        self.loop = Loop(self.root, self.root, self.query)
        self.host = Host(self.root, self.root, self.call)

    def query(self, args):
        return dict(ok=True,data={'getCurrentUser':{'id':77},'getIssuePriorities':[{'id':3,'fullName':'高'}],
                                  'searchIssues':dict(total=len(self.rows),entities=self.rows)}[args[1]])

    def test_promote_investigation_to_bugfix_preserves_history_and_approval(self):
        first = self.host.start('once', self.loop, 80001)
        self.assertNotIn('下载同版辅助文件和包体', self.call.goal)
        self.call.reply('investigated')
        archived = self.host.collect(self.loop)
        with self.assertRaisesRegex(ValueError, 'not pending'):
            self.host.start('resolve', self.loop, 80001)
        second = self.host.start('resolve', self.loop, 80001, from_investigation=1)
        self.assertNotEqual(first['chat'], second['chat'])
        prompt = self.call.goal
        self.assertIn('从第 1 轮', prompt)
        self.assertNotIn('squad', prompt)
        self.assertTrue(prompt.startswith('/goal JNPM V2.3 [resolve]'))
        rules = Path(__file__).resolve().parents[1] / 'protocol/orca-host.md'
        self.assertTrue(rules.is_file())
        self.assertIn(rules.as_posix(), prompt)
        self.assertIn('jnpm-cli/SKILL.md', prompt)
        for skill in ('issue-detail', 'download-run-pc-zip', 'download-install-apk', 'unity-build-packaging'):
            self.assertNotIn(skill, prompt)
        self.assertNotIn('禁止下载包体', self.call.goal)
        self.assertIn('下载同版辅助文件和包体', self.call.goal)
        with transaction(self.loop.path) as db:
            rows = db.execute('SELECT * FROM jobs WHERE issue=80001 ORDER BY generation').fetchall()
            self.assertEqual([(1,0,'done'), (2,1,'running')],
                             [(r['generation'], r['current'], r['state']) for r in rows])
            self.assertEqual(json.loads(rows[0]['report']), archived)
            self.assertNotEqual(rows[0]['key'], rows[1]['key'])
        self.call.reply('needs_approval', plan='v1 scope')
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.reply('verified')
        self.assertEqual('verified', self.host.collect(self.loop)['receipt']['result'])
        for g in (1, 2):
            with self.assertRaises(ValueError):
                self.host.start('resolve', self.loop, 80001, from_investigation=g)
        self.assertEqual(2, len(self.call.chats))

    def test_promotion_rejects_wrong_issue_generation_or_returned_bug(self):
        self.host.start('once', self.loop, 80001)
        self.call.reply('investigated')
        self.host.collect(self.loop)
        for mode, issue_id, generation in [('once',80001,1), ('resolve',80002,1), ('resolve',80001,2)]:
            with self.assertRaises(ValueError):
                self.host.start(mode, self.loop, issue_id, from_investigation=generation)
        self.rows[0]['revertTimes'] = 1
        with self.assertRaises(ValueError):
            self.host.start('resolve', self.loop, 80001, from_investigation=1)
        self.assertEqual(1, len(self.call.chats))
        self.assertFalse(self.host.current())

    def test_failed_promotion_rolls_back_before_sending(self):
        self.host.start('once', self.loop, 80001)
        self.call.reply('investigated')
        self.host.collect(self.loop)
        with patch('orca_host.handoff', side_effect=ValueError('missing skill')):
            with self.assertRaisesRegex(ValueError, 'missing skill'):
                self.host.start('resolve', self.loop, 80001, from_investigation=1)
        with transaction(self.loop.path) as db:
            rows = db.execute('SELECT generation,current FROM jobs WHERE issue=80001').fetchall()
            self.assertEqual([(1,1)], [tuple(r) for r in rows])
        self.assertEqual(1, len(self.call.chats))

    def test_bot_identity_distinguishes_resolve_from_readonly_investigation(self):
        template = Path(__file__).resolve().parents[3] / 'bots/claude/unity_coordinator.md'
        identity = template.read_text(encoding='utf-8')
        self.assertNotIn('Read-only until a live owner decision', identity)
        for term in ('plan-only handoffs remain read-only', '`resolve`', 'installation, launch, reproduction',
                     'Before modifying the project', 'ticket closure each require separate explicit authorization'):
            self.assertIn(term, identity)

    def test_separate_chat_same_workspace_wait_blocks_every_other_job(self):
        first = self.host.start('resolve',self.loop,80001)
        prompt = self.call.goal
        for term in ('下载同版辅助文件和包体', '安装、启动、复现及测试', '不改动工程文件的本地构建', '修改工程前', '真人批准',
                     '提交或推送', '发布或部署', '关闭工单各需单独明确批准'):
            self.assertIn(term, prompt)
        cli = Path(__file__).resolve().parents[3] / '.agents/skills/jnpm-cli/scripts/jnpm.py'
        self.assertIn(str(cli), self.call.goal)
        self.call.reply('needs_approval',plan='v1 only')
        self.assertEqual('running',self.host.collect(self.loop)['status'])
        other = Host(self.root, self.root, self.call)
        with self.assertRaisesRegex(ValueError,'occupied'):
            other.start('once',self.loop)
        self.assertEqual(1, len(self.call.chats))
        # Neither idle turns nor background-agent gaps are completion.
        for state in ('working', 'done'):
            self.call.state = state
            self.assertEqual('running', other.collect(self.loop)['status'])
        self.call.reply('verified')
        self.assertEqual('done',other.collect(self.loop)['status'])
        self.assertIsNone(self.call.terminal)
        second = other.start('once',self.loop)
        self.assertNotEqual(first['chat'],second['chat'])
        self.assertEqual(80002,second['issue'])
        self.call.reply('investigated')
        self.assertEqual('done',other.collect(self.loop)['status'])
        self.assertEqual('empty',other.start('once',self.loop)['status'])
        self.assertFalse(any(a[:2] in [('worktree','create'),('orchestration','worker-start')] for a in self.call.calls))

    def test_batch_waits_for_final_before_next(self):
        self.call.outcomes = ['investigated', 'investigated']
        result = serial(self.host, self.loop, 2, 20)
        self.assertEqual('finished', result['status'])
        self.assertEqual([80001,80002], [r['issue'] for r in result['items']])
        transitions = [a[:2] for a in self.call.calls if a[:2] in (('terminal','close'), ('orchestration','send'))]
        self.assertEqual([('orchestration','send'), ('terminal','close')]*2, transitions)

    def test_paused_batch_waits_before_advancing(self):
        def resume():
            self.assertEqual('running', self.host.current()['status'])
            self.assertEqual(1,len(self.call.chats))
            self.call.reply('investigated')
        self.call.outcomes = ['needs_input', resume, 'investigated']
        result = serial(self.host, self.loop, 2, 20)
        self.assertEqual('finished', result['status'])
        self.assertEqual(2, len(self.call.chats))

    def test_status_prefers_current_owner_over_newer_history(self):
        first = self.host.start('once', self.loop, 80001)
        with transaction(self.host.path) as db:
            # A restored handoff can predate the latest archive.
            archived = json.loads(db.execute('SELECT data FROM handoffs WHERE active=1').fetchone()[0])
            archived.update(tag='later', status='done', receipt={'result': 'investigated'})
            db.execute("INSERT INTO handoffs VALUES('later',NULL,0,?)", (json.dumps(archived),))
        self.assertEqual(dict(first, occupied=True), self.host.status())
        self.call.reply('investigated')
        self.host.collect(self.loop)
        self.assertFalse(self.host.status()['occupied'])
        self.assertEqual('later', self.host.status()['tag'])

    def test_wait_preserves_ownership_on_timeout_and_resumes_without_send(self):
        result = self.host.start('resolve',self.loop,80001)
        with patch('orca_host.time.monotonic',side_effect=[0, 10]):
            timed = await_final(self.host,self.loop,result,5)
        self.assertTrue(timed['timed_out'])
        self.assertTrue(self.host.status()['occupied'])
        self.call.outcomes = [lambda: self.call.reply('needs_approval',plan='scope'),
                              'rejected']
        final = await_final(self.host,self.loop,self.host.collect(self.loop),10)
        self.assertEqual('rejected',final['receipt']['result'])
        self.assertEqual(1,len(self.call.chats))

    def test_dispatcher_requires_bot_and_rejects_session_takeover(self):
        with patch('sys.stderr'), patch('orca_host.workspace') as workspace:
            for args in (['resolve', '--issue', '80001'], ['resume'], ['approve'],
                         ['bot', 'plan', '--issue', '80001', '--from-attempt', '00000000-0000-0000-0000-000000000001']):
                with self.subTest(args=args), self.assertRaises(SystemExit) as exc:
                    dispatcher.main(args)
                self.assertEqual(2, exc.exception.code)
            workspace.assert_not_called()
        with patch('orca_host.main') as hosted:
            dispatcher.main(['bot', 'resolve', '--issue', '80001'])
            hosted.assert_called_once_with(['resolve', '--issue', '80001'])

    def test_existing_chat_cannot_be_claimed_even_after_stale_scan(self):
        snapshot = self.loop.scan()
        with transaction(self.loop.path) as db:
            db.execute("UPDATE jobs SET chat='previous' WHERE issue=80001")
        self.assertEqual([80002], [j['issue'] for j in self.loop.scan()['pending']])
        with patch.object(self.loop, 'scan', return_value=snapshot), self.assertRaisesRegex(ValueError, 'already claimed'):
            self.host.start('plan', self.loop, 80001)
        self.assertIsNone(self.host.current())
        self.assertFalse(self.call.chats)

    def test_plan_confirmation_cannot_authorize_implementation(self):
        self.host.start('plan',self.loop,80001)
        self.assertIn('只读方案验证',self.call.goal)
        self.call.reply('needs_approval',plan='方案')
        self.call.reply('verified')
        with self.assertRaisesRegex(ValueError,'goal'):
            self.host.collect(self.loop)
        self.call.mails.pop()
        self.call.reply('planned')
        self.assertEqual('planned',self.host.collect(self.loop)['receipt']['result'])
        self.assertFalse(self.host.status()['occupied'])

    def test_live_mode_obeys_limit(self):
        self.call.outcomes=['investigated']
        result=serial(self.host,self.loop,1,20,live=True)
        self.assertEqual('finished',result['status'])
        self.assertEqual(1,self.loop.scan()['pendingCount'])

    def test_only_one_sender_under_race(self):
        def start(_):
            try:
                return self.host.start('demo')['status']
            except (sqlite3.IntegrityError,ValueError):
                return 'refused'
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(['running','refused'],pool.map(start,range(2)))
        self.assertEqual(1,len(self.call.chats))

    def test_only_active_local_claude(self):
        entry = self.call.bots[0]
        for bots in ([],[entry,entry],[dict(entry,agent='codex')],[dict(entry,paused=True)],
                     [dict(entry,server='remote')],[dict(entry,onClient='remote')]):
            self.call.bots = bots
            with self.assertRaises(ValueError):
                identify(self.call,BOT,self.root)
        self.assertFalse(self.call.chats)

    def test_recovery_reads_original_thread_only(self):
        self.call.lost = True
        with self.assertRaises(OSError):
            self.host.start('demo')
        other = Host(self.root,self.root,self.call)
        self.call.reply('needs_approval',plan='simulated',agents=['one','two'])
        with self.assertRaisesRegex(ValueError, 'bot wait'):
            other.collect()
        self.assertEqual('running', other.collect(launch=True)['status'])
        self.call.reply('verified')
        self.assertEqual('verified',other.collect()['receipt']['result'])
        self.assertEqual(1,len(self.call.chats))

    def test_goal_inspects_chat_only_on_final_receipt(self):
        result = self.host.start('resolve', self.loop, 80001)
        self.assertIn('JNPM V2.3 [resolve]', self.call.goal)
        self.assertIn('仅向原 handoff 回复一次 done', self.call.goal)
        self.call.entries = [dict(kind='approval', pending=True)]
        self.call.outcomes = ['blocked', 'needs_input', 'needs_approval', 'verified']
        done = await_final(self.host, self.loop, result)
        self.assertEqual('done', done['status'])
        self.assertEqual('verified', done['receipt']['result'])
        self.assertEqual(1, sum(a[:2] == ('agent', 'read') for a in self.call.calls))
        self.assertEqual(1, len(self.call.chats))
        self.assertEqual('done', self.host.status()['status'])

    def test_native_goal_is_a_single_queued_chat_command_after_binding(self):
        self.rows.append(issue(80003, 3))
        for mode in ('demo', 'once', 'plan', 'resolve'):
            with self.subTest(mode=mode):
                self.call.calls.clear()
                result = self.host.start(mode, self.loop)
                bootstrap = self.call.mails[0]['body']
                self.assertIn('NO_REPLY', bootstrap)
                self.assertNotIn('/goal', bootstrap)
                self.assertNotIn('jnpm.py', bootstrap)
                self.assertTrue(bootstrap.startswith(f'JNPM V2.3 [{mode}]'))
                self.assertNotIn('unity_goal_setter', bootstrap)
                self.assertTrue(self.call.goal.startswith(f'/goal JNPM V2.3 [{mode}]'))
                self.assertEqual(self.call.goal.count('/goal'), 1)
                self.assertLessEqual(len(self.call.goal), 4000)
                for term in ('unity_goal_setter', 'Task Goal v1', 'AC1', '不得代拟', '逐项'):
                    self.assertIn(term, self.call.goal)
                self.assertIn('内部记录', self.call.goal)
                self.assertNotIn('在主会话展示', self.call.goal)
                # The evaluator should need only the bound reply result, never a future turn.
                condition, instructions = self.call.goal.split('执行要求：', 1)
                self.assertIn('orca orchestration reply --id root', condition)
                self.assertIn('messageId', condition)
                self.assertIn('原线程', condition)
                self.assertNotIn('NO_REPLY', self.call.goal)
                self.assertNotIn('续轮', self.call.goal)
                self.assertIn('第一句直接说准备查什么', instructions)
                self.assertNotIn('{handoff_message_id}', self.call.goal)
                self.assertEqual(self.call.goal, self.host.current()['goal'])
                if mode == 'demo':
                    self.assertNotIn('jnpm.py', self.call.goal)
                    self.assertIn('仅将虚构题面', self.call.goal)
                else:
                    self.assertIn('正文', self.call.goal)
                    self.assertIn('评论', self.call.goal)
                    self.assertIn('静默核单', instructions)
                self.assertIn(result['tag'], self.call.goal)
                self.assertIn('结果不明只查原线程，不重发', self.call.goal)
                self.assertEqual('request-1', self.host.current()['goal_request'])
                self.host.collect(self.loop)
                self.call.reply('cancelled')
                self.host.collect(self.loop)
                self.assertEqual(1, sum(a[:2] == ('agent', 'send') for a in self.call.calls))

    def test_receipt_can_settle_on_first_finished_turn_without_a_confirmation(self):
        self.host.start('once', self.loop, 80001)
        self.call.entries.append(dict(kind='message', role='assistant', text='已定位到错误，缺少设备日志。'))
        self.call.reply('investigated')
        self.call.calls.clear()
        self.assertEqual('investigated', self.host.collect(self.loop)['receipt']['result'])
        self.assertEqual([('agent', 'read'), ('agent', 'wait')],
                         [a[:2] for a in self.call.calls if a[0] == 'agent'])
        self.assertFalse(self.host.status()['occupied'])

    def test_quiet_followups_do_not_resend_or_release_before_verified_turn(self):
        self.host.start('once', self.loop, 80001)
        self.call.entries.append(dict(kind='message', role='assistant', text='没有现场读取记录，暂时无法确定原因。'))
        self.call.entries.append(dict(kind='message', role='assistant', text='NO_REPLY'))
        # Silence, even after a finished turn, is not a machine receipt.
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.reply('investigated')
        self.call.state = 'working'
        for _ in range(3):
            self.call.entries.append(dict(kind='message', role='assistant', text='NO_REPLY'))
            self.assertEqual('running', self.host.collect(self.loop)['status'])
            self.assertTrue(self.host.status()['occupied'])
            self.assertIsNotNone(self.call.terminal)
        self.call.state = 'done'
        self.assertEqual('investigated', self.host.collect(self.loop)['receipt']['result'])
        self.assertFalse(self.host.status()['occupied'])
        self.assertEqual('idle', self.host.collect(self.loop)['status'])
        for cmd in [('agent', 'send'), ('orchestration', 'send'), ('terminal', 'close')]:
            self.assertEqual(1, sum(a[:2] == cmd for a in self.call.calls))

    def test_recovered_handoff_uses_actual_mail_id_in_goal(self):
        self.call.lost = True
        with self.assertRaises(OSError):
            self.host.start('demo')
        self.call.mails[0]['id'] = 'msg_recovered'
        recovered = Host(self.root, self.root, self.call)
        recovered.collect(launch=True)
        self.assertIn('reply --id msg_recovered ', self.call.goal)
        self.assertEqual(self.call.goal, recovered.current()['goal'])

    def test_goal_holds_lane_until_turn_and_receipt_match(self):
        self.host.start('demo')
        self.call.reply('verified')
        self.call.state = 'working'
        self.assertEqual('running', self.host.collect()['status'])
        self.call.state = 'done'
        self.call.wait_status = 'timed_out'
        self.assertEqual('running', self.host.collect()['status'])
        self.call.wait_status = 'done'
        self.call.goal_turn = 'shared'
        with self.assertRaisesRegex(ValueError, 'unverified Goal'):
            self.host.collect()
        self.assertTrue(self.host.status()['occupied'])
        self.call.goal_turn = 'own'
        self.assertEqual('done', self.host.collect()['status'])

    def test_lost_goal_response_reconciles_exact_input_without_resending(self):
        self.call.lost_goal = True
        with self.assertRaisesRegex(OSError, 'Goal response'):
            self.host.start('once', self.loop)
        other = Host(self.root, self.root, self.call)
        original = self.call.entries.pop()
        for invalid in ([], [dict(original, role='assistant')], [dict(original, text='/goal other')],
                        [original, original]):
            self.call.entries = invalid
            with self.assertRaisesRegex(ValueError, 'uncertain'):
                other.collect(self.loop, launch=True)
        self.call.entries = [original]
        self.assertEqual('running', other.collect(self.loop)['status'])
        self.call.reply('investigated')
        self.assertEqual('done', other.collect(self.loop)['status'])
        self.assertEqual(1, sum(a[:2] == ('agent', 'send') for a in self.call.calls))

    def test_v22_resume_uses_original_goal_then_promotes_to_new_meta_goal(self):
        # Simulate an already-bound investigation whose send response was lost before upgrade.
        self.call.lost_goal = True
        with (patch('orca_host.PROTOCOL', '2.2'),
              patch('orca_host.handoff', return_value='/goal JNPM V2.2 [once] 原调查'),
              self.assertRaisesRegex(OSError, 'Goal response lost')):
            self.host.start('once', self.loop, 80001)
        self.call.lost_goal = False
        self.call.calls.clear()
        other = Host(self.root, self.root, self.call)
        self.assertEqual('running', other.collect(self.loop, launch=True)['status'])
        self.assertEqual('/goal JNPM V2.2 [once] 原调查', other.current()['goal'])
        self.call.reply('investigated')
        self.assertEqual('done', other.collect(self.loop)['status'])
        self.assertNotIn(('agent', 'send'), [a[:2] for a in self.call.calls])
        other.start('resolve', self.loop, 80001, from_investigation=1)
        self.assertTrue(self.call.goal.startswith('/goal JNPM V2.3 [resolve]'))
        self.assertIn('unity_goal_setter', self.call.goal)
        self.assertEqual(1, sum(a[:2] == ('agent', 'send') for a in self.call.calls))

    def test_unsupported_versions_stay_occupied_even_with_a_goal_and_receipt(self):
        self.host.start('demo')
        self.call.reply('verified')
        self.call.calls.clear()
        for version in (None, '2.1', '9.9'):
            run = self.host.current()
            run['protocol'] = version
            self.host.save(run)
            with self.assertRaisesRegex(ValueError, 'unsupported handoff'):
                self.host.collect(launch=True)
            self.assertTrue(self.host.status()['occupied'])
        self.assertFalse(any(a[0] in ('agent', 'terminal') for a in self.call.calls))

    def test_incompatible_run_never_releases_or_restarts(self):
        self.host.start('demo')
        run = self.host.current()
        del run['goal'], run['goal_request']
        self.host.save(run)
        self.call.calls.clear()
        self.call.reply('verified')
        with self.assertRaisesRegex(ValueError, 'unsupported handoff'):
            self.host.collect(launch=True)
        self.assertTrue(self.host.status()['occupied'])
        self.assertFalse(any(a[0] == 'agent' for a in self.call.calls))

    def test_empty_wait_only_checks_mailbox_and_never_polls_chat(self):
        result = self.host.start('resolve', self.loop, 80001)
        self.call.calls.clear()
        def finish():
            self.assertEqual([('orchestration', 'check')]*2, [a[:2] for a in self.call.calls])
            self.call.reply('verified')
        self.call.outcomes = [lambda: None, finish]
        self.assertEqual('done', await_final(self.host, self.loop, result)['status'])

    def test_serial_advances_on_settlement_independent_of_ticket_outcome(self):
        self.call.outcomes = ['unresolved', 'investigated']
        result = serial(self.host, self.loop, 2, None)
        self.assertEqual('finished', result['status'])
        self.assertEqual(['unresolved', 'investigated'], [item['receipt']['result'] for item in result['items']])
        self.assertFalse(self.host.status()['occupied'])

    def test_serial_wait_timeout_never_advances(self):
        with patch('orca_host.time.monotonic', side_effect=[0, 10]):
            result = serial(self.host, self.loop, 2, 5)
        self.assertTrue(result['timed_out'])
        self.assertEqual(1, len(self.call.chats))
        self.assertTrue(self.host.status()['occupied'])

    def test_recovery_uses_persisted_binding_when_global_history_rolls_off(self):
        self.host.start('once', self.loop)
        self.call.reply('investigated')
        self.call.mails.pop(0)
        other = Host(self.root, self.root, self.call)
        self.assertEqual('done', other.collect(self.loop)['status'])
        self.assertEqual(1, len(self.call.chats))

    def test_wrong_bot_wrong_sender_or_lost_evidence_blocks(self):
        self.host.start('demo')
        self.call.reply('needs_approval',plan='test',agents=['a','b'])
        self.host.collect()
        self.call.bots[0]['id']='replacement'
        with self.assertRaisesRegex(ValueError,'Bot changed'):
            self.host.collect()
        self.call.bots[0]['id']='claude-id'
        self.call.mails[-1]['from_handle']='bot:other'
        with self.assertRaisesRegex(ValueError,'participant'):
            self.host.collect()
        self.assertTrue(self.host.current())

    def test_terminal_mismatch_not_closed(self):
        self.host.start('once',self.loop)
        self.call.reply('investigated')
        self.call.terminal['incarnationId']='changed'
        with self.assertRaisesRegex(ValueError,'terminal identity'):
            self.host.collect(self.loop)
        self.assertTrue(self.call.terminal)

    def test_old_terminal_cannot_finish_new_handoff(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('verified')
        self.call.mails[-1]['body'] = self.host.current()['tag'] + ' {"status":"verified"}'
        with self.assertRaisesRegex(ValueError, 'envelope'):
            self.host.collect(self.loop)
        self.assertTrue(self.host.status()['occupied'])

    def test_invalid_receipts_never_release(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('verified')
        msg = self.call.mails[-1]
        tag = self.host.current()['tag']
        for raw in ('{"status":"done","result":"verified","summary":""}',
                    '{"status":"done","result":"verified","summary":"ok","summary":"x"}',
                    '{"status":"done","summary":"ok"}',
                    '{"status":"done","result":"invalid","summary":"ok"}'):
            msg['body'] = tag + ' ' + raw
            with self.assertRaises(ValueError):
                self.host.collect(self.loop)
            self.assertTrue(self.host.status()['occupied'])

    def test_repeated_delivery_only_closes_once(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('verified')
        self.call.mails.append(self.call.mails[-1].copy())
        self.assertEqual('done', self.host.collect(self.loop)['status'])
        self.assertEqual('idle', self.host.collect(self.loop)['status'])
        self.assertEqual(1, sum(a[:2] == ('terminal', 'close') for a in self.call.calls))

    def test_conflicting_notifications_do_not_release(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('verified')
        self.call.reply('cancelled')
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            self.host.collect(self.loop)
        self.assertTrue(self.host.status()['occupied'])

    def test_unrelated_thread_or_marker_is_ignored(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('unresolved')
        msg = self.call.mails[-1]
        for change in (dict(thread_id='other'), dict(body='other ' + msg['body'])):
            self.call.mails[-1] = dict(msg, **change)
            self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.mails[-1] = msg
        self.assertEqual('unresolved', self.host.collect(self.loop)['receipt']['result'])

    def test_settlement_recovery_after_terminal_closure(self):
        self.host.start('once', self.loop)
        self.call.reply('investigated')
        with patch.object(self.loop, 'scan', side_effect=OSError('scan interrupted')), self.assertRaises(OSError):
            self.host.collect(self.loop)
        self.assertIsNone(self.call.terminal)
        self.assertTrue(self.host.status()['occupied'])
        self.assertEqual('running', self.host.status()['status'])
        other = Host(self.root, self.root, self.call)
        self.assertEqual('done', other.collect(self.loop)['status'])
        self.assertFalse(other.status()['occupied'])
        self.assertEqual(1, len(self.call.chats))
