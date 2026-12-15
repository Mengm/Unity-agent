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
from orca_host import BOT, Host, identify, serial, await_final, DONE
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
            return dict(messages=[])
        if cmd == ('orchestration','inbox'):
            if '--terminal' in args:
                return dict(messages=[m for m in self.mails if m['to_handle'] == val('--terminal')])
            return dict(messages=self.mails.copy())
        if cmd == ('bot','chats'):
            return dict(chats=self.chats)
        if cmd == ('agent','read'):
            return dict(orcaSessionId=self.chats[-1]['id'],agent='claude',kind='chat',state=self.state,entries=self.entries)
        if cmd == ('terminal','list'):
            return dict(terminals=[self.terminal] if self.terminal else [],truncated=False)
        if cmd == ('terminal','close'):
            assert self.terminal and val('--terminal') == self.terminal['handle']
            self.terminal = None
            return {}
        raise AssertionError(args)

    def reply(self, state, version='v1', **extra):
        root = self.mails[0]
        data = dict(status=state, version=version, summary='已处理', children_complete=True, **extra)
        if state in DONE:
            ticket = root['subject'].split('-')[1]
            label = 'DEMO' if ticket == 'DEMO' else '#' + ticket
            self.entries.append(dict(kind='message',role='assistant',
                                     text=f'JNPM {label} {version}\n结论：已处理\n证据：本地验证\n下一步：无'))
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
        self.assertNotIn('下载同版辅助文件和包体', self.call.mails[0]['body'])
        self.call.reply('investigated')
        archived = self.host.collect(self.loop)
        with self.assertRaisesRegex(ValueError, 'not pending'):
            self.host.start('resolve', self.loop, 80001)
        second = self.host.start('resolve', self.loop, 80001, from_investigation=1)
        self.assertNotEqual(first['chat'], second['chat'])
        self.assertIn('unity-bugfix-squad/SKILL.md', self.call.mails[0]['body'])
        self.assertIn('trace_engine_revision.py', self.call.mails[0]['body'])
        prompt = self.call.mails[0]['body']
        self.assertIn('假设', prompt)
        self.assertNotRegex(prompt, r'(?i)BuildSVT|Manifest|JNFS|Granite')
        self.assertIn('download_evidence.py', prompt)
        self.assertIn('jnpm-cli/SKILL.md', prompt)
        for skill in ('issue-detail', 'download-run-pc-zip', 'download-install-apk', 'unity-build-packaging'):
            self.assertNotIn(skill, prompt)
        self.assertNotIn('禁止下载包体', self.call.mails[0]['body'])
        self.assertIn('下载同版辅助文件和包体', self.call.mails[0]['body'])
        with transaction(self.loop.path) as db:
            rows = db.execute('SELECT * FROM jobs WHERE issue=80001 ORDER BY generation').fetchall()
            self.assertEqual([(1,0,'done'), (2,1,'dispatching')],
                             [(r['generation'], r['current'], r['state']) for r in rows])
            self.assertEqual(json.loads(rows[0]['report']), archived)
            self.assertNotEqual(rows[0]['key'], rows[1]['key'])
        self.call.reply('needs_approval', plan='v1 scope')
        self.assertEqual('needs_approval', self.host.collect(self.loop)['status'])
        self.call.reply('verified', decision_ref='owner-2', candidate='candidate', review='review', tests='tests')
        self.assertEqual('verified', self.host.collect(self.loop)['status'])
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
        prompt = self.call.mails[0]['body']
        for term in ('下载同版辅助文件和包体', '安装、启动、复现及测试', '不改动工程文件的本地构建', '修改工程前', '真人批准',
                     '提交或推送', '发布或部署', '关闭工单各需单独明确批准'):
            self.assertIn(term, prompt)
        cli = Path(__file__).resolve().parents[3] / '.agents/skills/jnpm-cli/scripts/jnpm.py'
        self.assertIn(str(cli), self.call.mails[0]['body'])
        self.call.reply('needs_approval',plan='v1 only')
        self.assertEqual('needs_approval',self.host.collect(self.loop)['status'])
        other = Host(self.root, self.root, self.call)
        with self.assertRaisesRegex(ValueError,'occupied'):
            other.start('once',self.loop)
        self.assertEqual(1, len(self.call.chats))
        self.call.reply('verified',decision_ref='owner-1',candidate='hash',review='r1',tests='t1')
        self.call.state = 'working'
        self.assertEqual('running',other.collect(self.loop)['status'])
        self.call.state = 'done'
        self.assertEqual('verified',other.collect(self.loop)['status'])
        self.assertIsNone(self.call.terminal)
        second = other.start('once',self.loop)
        self.assertNotEqual(first['chat'],second['chat'])
        self.assertEqual(80002,second['issue'])
        self.call.reply('investigated')
        self.assertEqual('investigated',other.collect(self.loop)['status'])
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
            self.assertEqual('needs_input', self.host.current()['status'])
            self.assertEqual(1,len(self.call.chats))
            self.call.reply('investigated')
        self.call.outcomes = ['needs_input', resume, 'investigated']
        result = serial(self.host, self.loop, 2, 20)
        self.assertEqual('finished', result['status'])
        self.assertEqual(2, len(self.call.chats))

    def test_no_reply_wrong_version_or_question_never_releases(self):
        self.host.start('once', self.loop)
        self.call.reply('investigated')
        message = self.call.entries.pop()
        for invalid in ([],[dict(message,text='NO_REPLY')], [dict(message,role='user')],
                        [dict(message,text=message['text'].replace('v1','v10'))],
                        [dict(message,text=message['text'].replace('已处理','未执行'))],
                        [dict(message,kind='question')], [dict(message,text=message['text'].replace('#80001','#80002'))]):
            self.call.entries = invalid
            self.assertEqual('needs_report', self.host.collect(self.loop)['status'])
            self.assertTrue(self.host.status()['occupied'])
        self.call.entries = [message]
        self.assertEqual(message['text'], self.host.collect(self.loop)['report'])
        self.assertFalse(self.host.status()['occupied'])

    def test_wait_preserves_ownership_on_timeout_and_resumes_without_send(self):
        result = self.host.start('resolve',self.loop,80001)
        with patch('orca_host.time.monotonic',side_effect=[0, 10]):
            timed = await_final(self.host,self.loop,result,5)
        self.assertTrue(timed['timed_out'])
        self.assertTrue(self.host.status()['occupied'])
        self.call.outcomes = [lambda: self.call.reply('needs_approval',plan='scope'),
                              lambda: self.call.reply('rejected',decision_ref='owner')]
        final = await_final(self.host,self.loop,self.host.collect(self.loop),10)
        self.assertEqual('rejected',final['status'])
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
        self.assertIn('只读方案验证',self.call.mails[0]['body'])
        self.call.reply('needs_approval',plan='方案')
        self.call.reply('verified',candidate='c',review='r',tests='t',decision_ref='owner')
        with self.assertRaisesRegex(ValueError,'goal'):
            self.host.collect(self.loop)
        self.call.mails.pop()
        self.call.reply('planned',decision_ref='owner')
        self.assertEqual('planned',self.host.collect(self.loop)['status'])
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
        self.assertEqual('needs_approval',other.collect()['status'])
        self.call.reply('verified',candidate='2',decision_ref='user-1',review='ok',tests='ok',agents=['one','two'])
        self.assertEqual('verified',other.collect()['status'])
        self.assertEqual(1,len(self.call.chats))

    def test_working_turn_after_block_resumes_original_chat_without_permission_loop(self):
        first = self.host.start('plan', self.loop, 80001)
        self.call.reply('blocked')
        self.assertEqual('blocked', self.host.collect(self.loop)['status'])
        self.call.state = 'working'
        self.call.entries = [dict(kind='approval', pending=False), dict(kind='tool', name='Read', state='completed')]
        resumed = self.host.collect(self.loop)
        self.assertEqual('running', resumed['status'])
        self.assertEqual('blocked', resumed['receipt']['status'])
        self.assertEqual(first['chat'], resumed['chat'])
        self.call.reply('needs_approval', plan='plan only')
        self.assertEqual('needs_approval', self.host.collect(self.loop)['status'])
        self.assertEqual(1, len(self.call.chats))
        self.assertTrue(self.host.status()['occupied'])

    def test_wait_ignores_only_the_resumed_block_during_idle_agent_gap(self):
        self.host.start('plan', self.loop, 80001)
        self.call.reply('blocked')
        self.assertEqual('blocked', self.host.collect(self.loop)['status'])
        self.call.state = 'working'
        self.host.collect(self.loop, resume_wait=True)
        self.call.state = 'done'
        other = Host(self.root, self.root, self.call)
        waiting = other.collect(self.loop)
        self.assertEqual('awaiting_update', waiting['status'])
        self.call.outcomes = ['blocked']
        self.assertEqual('blocked', await_final(other, self.loop, waiting, 10)['status'])
        self.assertTrue(other.status()['occupied'])
        self.assertEqual(1, len(self.call.chats))

    def test_stale_decision_cannot_release_lane(self):
        self.host.start('resolve',self.loop,80002)
        self.call.reply('needs_approval',plan='old')
        self.call.reply('needs_approval',version='v2',plan='revised')
        self.call.reply('verified',candidate='c',review='r',tests='t',decision_ref='old')
        with self.assertRaisesRegex(ValueError,'matching plan'):
            self.host.collect(self.loop)
        self.assertIsNotNone(self.host.current())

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
        self.call.mails.pop()
        with self.assertRaisesRegex(ValueError,'earlier receipt'):
            self.host.collect()
        self.assertTrue(self.host.current())

    def test_terminal_mismatch_not_closed(self):
        self.host.start('once',self.loop)
        self.call.reply('investigated')
        self.call.terminal['incarnationId']='changed'
        with self.assertRaisesRegex(ValueError,'terminal identity'):
            self.host.collect(self.loop)
        self.assertTrue(self.call.terminal)

    def test_tool_permission_does_not_grant_plan_approval(self):
        self.call.entries = [dict(kind='approval',pending=True,text='Allow Read?')]
        self.assertEqual('needs_tool_permission',self.host.start('demo')['status'])
        self.assertTrue(self.host.status()['occupied'])
        self.call.entries[0]['pending'] = False
        self.assertEqual('running',self.host.collect()['status'])
        self.call.reply('needs_approval',plan='test',agents=['one','two'])
        self.assertEqual('needs_approval',self.host.collect()['status'])
        self.call.reply('rejected',decision_ref='question-1')
        self.assertEqual('rejected',self.host.collect()['status'])
        self.assertFalse(self.host.status()['occupied'])

    def test_no_approval_from_bare_verified(self):
        self.host.start('resolve',self.loop,80001)
        self.call.reply('verified',decision_ref='bot',candidate='c',review='r',tests='t')
        with self.assertRaisesRegex(ValueError,'matching plan'):
            self.host.collect(self.loop)
        self.assertTrue(self.host.current())
