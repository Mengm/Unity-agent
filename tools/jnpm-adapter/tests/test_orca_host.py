import json
import os
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapter import transaction
from claude import Loop
from receipt import record
from orca_host import handoff, BOT, Host, identify, await_final, RESULTS, resolve_continuously, dispatcher_lock
from unittest.mock import patch
from test_preview import issue
from orca_host import read_for_dispatch, LocalCLI, OrcaDisconnected, dispatch_one
from preview import JNPMNetworkError
import dispatcher


MR = 'https://code.example.org/team/repo/merge_requests/42'
EXPERIMENT = dict(kind='experiment', hypothesis='任务晚于队列关闭', action='先关闭再排空',
                  observation='触发失效访问', control='正常排空后关闭通过', evidence='AC2 日志')


class LocalOrca:
    def __init__(self, root):
        self.root = root
        self.bots = [dict(id='claude-id', name=BOT, agent='claude', paused=False)]
        self.calls = []
        self.terminal = None
        self.mails = []
        self.chats = []
        self.state = 'done'
        self.agent_state = 'done'
        self.entries = []
        self.lost_goal = False
        self.goal_turn = 'own'
        self.goal_outcome = 'success'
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
            if args[2] == 'end-request':
                return self.end_turn
            assert args[2] == 'request-1'
            return dict(status=self.wait_status, turn=self.goal_turn, outcome=self.goal_outcome,
                        orcaSessionId=self.chats[-1]['id'], requestId=args[2])
        if cmd == ('agent','read'):
            return dict(orcaSessionId=self.chats[-1]['id'],agent='claude',kind='chat',state=self.state,entries=self.entries)
        if cmd == ('agent', 'show'):
            chat = self.chats[-1]
            place = dict(orcaSessionId=chat['id'], agent='claude', state=self.agent_state, mainAgentState='done')
            return dict(orcaSessionId=chat['id'], kind='chat', places=[] if chat['closed'] else [place])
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
            links = extra.get('mrs', [MR] if state == 'verified' else None)
            if links is not None:
                data['mrs'] = links
        self.mails.append(dict(id=str(len(self.mails)), sequence=len(self.mails)+1, type='status',
                               from_handle=root['to_handle'], to_handle=root['from_handle'],thread_id='root',
                               body=root['subject']+' '+json.dumps(data, ensure_ascii=False)))


class HostFixture(unittest.TestCase):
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


class HostedTests(HostFixture):
    def setUp(self):
        super().setUp()
        # Exercise inbox recovery for handoffs created before local delivery.
        def legacy(*args):
            with patch('orca_host.delivery_condition', return_value='orca orchestration reply --id {handoff_message_id} '):
                return dict(goal=handoff(*args)['goal'].split('按协议保存一次本地回执')[0])
        self.enterContext(patch('orca_host.handoff', side_effect=legacy))

    def test_resolve_scope_and_instructions(self):
        self.host.start('resolve', self.loop, 80001)
        prompt = self.call.goal
        self.assertTrue(prompt.startswith('/goal JNPM V2.4 [resolve]'))
        rules = Path(__file__).resolve().parents[1] / 'protocol/orca-host.md'
        self.assertTrue(rules.is_file())
        self.assertIn(rules.as_posix(), prompt)
        self.assertIn('jnpm-cli/SKILL.md', prompt)
        for skill in ('issue-detail', 'download-run-pc-zip', 'download-install-apk', 'unity-build-packaging'):
            self.assertNotIn(skill, prompt)
        identity = (rules.parents[3] / 'bots/claude/unity_coordinator.md').read_text(encoding='utf-8')
        for source in (identity, prompt, rules.read_text(encoding='utf-8')):
            for term in ('确认', '直接修复', 'unresolved', '草稿 MR', 'mrs'):
                self.assertIn(term, source)
        for term in ('不等待真人审批', '不等补证', '独立评审和必测', '提交、推送', '禁止合入'):
            self.assertIn(term, prompt)
        self.assertNotIn('真人批准', prompt)

    def test_plan_and_resolve_are_the_only_dispatch_modes(self):
        with patch('sys.stderr'), patch('orca_host.workspace') as workspace:
            for args in (['demo'], ['once', '--issue', '80001'], ['run', '--limit', '1'],
                         ['serve', '--limit', '1'], ['plan'], ['plan', '--issue', '0'], ['resolve', '--issue', '0'],
                         ['plan', '--issue', '80001', '--limit', '2'],
                         ['resolve', '--issue', '80001', '--interval', '10'],
                         ['resolve', '--issue', '80001', '--bugfix-from-investigation', '1']):
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    dispatcher.main(['bot', *args])
            workspace.assert_not_called()
        for mode in ('once', 'demo', 'run', 'serve'):
            with self.assertRaisesRegex(ValueError, 'invalid task'):
                self.host.start(mode, self.loop, 80001)
        self.assertFalse(self.call.calls)

    def test_dispatcher_finishes_inconclusive_ticket_then_accepts_the_next(self):
        self.rows.append(issue(80003, 3))
        self.call.outcomes = ['unresolved', 'verified', 'planned']
        with (patch('orca_host.workspace', return_value=self.root),
              patch('orca_host.Path.home', return_value=self.root),
              patch('orca_host.shutil.which', return_value='orca'),
              patch('orca_host.LocalCLI', return_value=self.call),
              patch('orca_host.readonly_call', side_effect=lambda argv, workspace: self.query(argv)),
              patch('sys.stderr')):
            for mode, issue_id, outcome in [('resolve', 80001, 'unresolved'),
                                           ('resolve', 80002, 'verified'), ('plan', 80003, 'planned')]:
                result = dispatcher.main(['bot', mode, '--bot', BOT, '--issue', str(issue_id)])
                self.assertEqual('done', result['status'])
                self.assertEqual(issue_id, result['issue'])
                self.assertEqual(outcome, result['receipt']['result'])
                status = dispatcher.main(['bot', 'status'])
                self.assertFalse(status['occupied'])
                self.assertEqual(result['receipt'], status['receipt'])
        self.assertEqual(3, len(self.call.chats))

    def test_default_resolve_refreshes_priority_then_polls_every_five_minutes(self):
        self.rows = [issue(80001, 3), issue(80002, None)]
        def new_high_priority():
            self.rows.append(issue(80003, 3))
            self.call.reply('unresolved')
        self.call.outcomes = [new_high_priority, 'verified', 'cancelled', 'rejected']
        sleeps = []
        def idle(seconds):
            self.assertIsNone(self.call.terminal)
            self.assertEqual(300, seconds)
            sleeps.append(seconds)
            if len(sleeps) == 2:
                self.rows.append(issue(80004, 3))
            if len(sleeps) == 3:
                raise KeyboardInterrupt
        with (patch('orca_host.workspace', return_value=self.root),
              patch('orca_host.Path.home', return_value=self.root),
              patch('orca_host.shutil.which', return_value='orca'),
              patch('orca_host.LocalCLI', return_value=self.call),
              patch('orca_host.readonly_call', side_effect=lambda argv, workspace: self.query(argv)),
              patch('orca_host.time.sleep', side_effect=idle),
              patch('sys.stderr'), self.assertRaises(KeyboardInterrupt)):
            dispatcher.main(['bot', 'resolve', '--bot', BOT])
        sent = [a[3] for a in self.call.calls if a[:2] == ('agent', 'send')]
        self.assertEqual(4, len(sent))
        for goal, ticket in zip(sent, [80001, 80003, 80002, 80004]):
            self.assertIn('[resolve]', goal)
            self.assertIn(f'T3 #{ticket} ', goal)
        transitions = [a[:2] for a in self.call.calls if a[:2] in (('terminal','close'), ('orchestration','send'))]
        self.assertEqual([('orchestration','send'), ('terminal','close')]*4, transitions)
        self.assertEqual([300]*3, sleeps)
        with dispatcher_lock(self.root / '.unity-agent/jnpm-loop'):
            pass  # Ctrl+C released the receiver lock.

    def test_explicit_termination_after_failed_goal_requires_same_chat_and_unresolved(self):
        run = self.host.start('resolve', self.loop, 80001)
        self.call.goal_outcome = 'failure'
        self.call.reply('verified')
        def finish():
            return self.host.collect(self.loop, expected_tag=run['tag'], termination_request='end-request')
        with self.assertRaisesRegex(ValueError, 'unverified Goal'):
            finish()
        self.call.mails.pop()
        self.call.reply('unresolved')
        with self.assertRaisesRegex(ValueError, 'unverified Goal'):
            self.host.collect(self.loop)
        valid = dict(orcaSessionId=run['chat'], requestId='end-request', status='done', turn='own', outcome='success')
        for invalid in [dict(orcaSessionId='other'), dict(requestId='other'), dict(turn='shared'),
                        dict(status='timed_out'), dict(outcome='failure')]:
            self.call.end_turn = dict(valid, **invalid)
            with self.assertRaisesRegex(ValueError, 'unverified termination'):
                finish()
            self.assertTrue(self.host.status()['occupied'])
        self.call.end_turn = valid
        self.assertEqual('unresolved', finish()['receipt']['result'])
        self.assertFalse(self.host.status()['occupied'])
        with transaction(self.host.path) as db:
            archived = json.loads(db.execute('SELECT data FROM handoffs').fetchone()[0])
        self.assertEqual('request-1', archived['goal_request'])
        self.assertEqual('end-request', archived['termination_request'])

    def test_continuous_resume_does_not_relaunch_or_skip_inflight_repair(self):
        first = self.host.start('resolve', self.loop, 80001)
        self.call.outcomes = ['blocked', 'unresolved', 'verified']
        events = []
        with patch('orca_host.time.sleep', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            resolve_continuously(self.host, self.loop, None, events.append)
        self.assertEqual(first, events[0])
        self.assertEqual(['running', 'done', 'running', 'done', 'idle'], [e['status'] for e in events])
        self.assertEqual([80001, 80002], [e['issue'] for e in events if e['status'] == 'done'])
        self.assertEqual(2, len(self.call.chats))

    def test_continuous_never_takes_over_plan_or_skips_timeout(self):
        self.host.start('plan', self.loop, 80001)
        with self.assertRaisesRegex(ValueError, 'another mode'):
            resolve_continuously(self.host, self.loop, None, lambda _: None)
        self.call.reply('planned')
        self.host.collect(self.loop)
        self.rows.append(issue(80003, 3))
        with patch('orca_host.time.monotonic', side_effect=[0, 10]):
            result = resolve_continuously(self.host, self.loop, 5, lambda _: None)
        self.assertTrue(result['timed_out'])
        self.assertTrue(self.host.status()['occupied'])
        self.assertEqual(80002, result['issue'])
        self.assertEqual(2, len(self.call.chats))

    def test_continuous_retries_only_network_reads(self):
        events = []
        request = ['call', 'getCurrentUser']
        with (patch('orca_host.readonly_call', side_effect=[JNPMNetworkError(), self.query(request),
                                                            JNPMNetworkError(), ValueError('bad auth')]),
              patch('orca_host.time.sleep') as sleep):
            self.assertEqual(self.query(request), read_for_dispatch(request, self.root, True, events.append))
            with self.assertRaises(JNPMNetworkError):
                read_for_dispatch(request, self.root, False, events.append)
            with self.assertRaisesRegex(ValueError, 'bad auth'):
                read_for_dispatch(request, self.root, True, events.append)
            sleep.assert_called_once_with(300)
        self.assertEqual([dict(status='jnpm_unavailable', retry_in_seconds=300)], events)

    def test_orca_disconnect_is_distinct_from_permanent_errors(self):
        cli = LocalCLI('orca')
        def failure(message):
            return subprocess.CompletedProcess([], 1, json.dumps(dict(ok=False, error=dict(message=message))), '')
        for result in [failure('Orca closed the connection before responding.'),
                       failure('connect ECONNREFUSED'), failure('read ECONNRESET'),
                       subprocess.CompletedProcess([], 1, '', 'Unable to locate Orca.exe next to path'),
                       subprocess.CompletedProcess([], 1, '', '')]:
            with self.subTest(result=result), patch('orca_host.subprocess.run', return_value=result), \
                    self.assertRaises(OrcaDisconnected):
                cli('orchestration', 'check')
        for error in (FileNotFoundError(), subprocess.TimeoutExpired([], 40), BrokenPipeError()):
            with patch('orca_host.subprocess.run', side_effect=error), self.assertRaises(OrcaDisconnected):
                cli('bot', 'list')
        for result in [failure('permission denied'), failure('invalid terminal'),
                       subprocess.CompletedProcess([], 1, 'bad json', 'configuration error')]:
            with patch('orca_host.subprocess.run', return_value=result), self.assertRaises(RuntimeError):
                cli('bot', 'list')

    def test_reconnect_after_mailbox_disconnect_collects_reply_sent_during_outage(self):
        def disconnect():
            raise OrcaDisconnected('orchestration check')
        self.call.outcomes = [disconnect]
        events = []
        def during_outage(seconds):
            self.assertEqual(2, seconds)
            self.assertTrue(self.host.status()['occupied'])
            self.call.reply('unresolved')
        with patch('orca_host.time.sleep', side_effect=during_outage):
            result = dispatch_one(self.host, self.loop, 'resolve', 80001, None, None, events.append)
        self.assertEqual('unresolved', result['receipt']['result'])
        self.assertEqual(['running', 'orca_disconnected', 'orca_reconnected'], [e['status'] for e in events])
        self.assertEqual(1, len(self.call.chats))
        self.assertFalse(self.host.status()['occupied'])

    def test_disconnect_after_side_effect_reconciles_instead_of_resending(self):
        for i, command in enumerate([('orchestration', 'send'), ('agent', 'send'), ('terminal', 'close')]):
            self.rows.append(issue(80100 + i, 3))
            self.call.calls.clear()
            self.call.outcomes = ['verified']
            def lose_response(*args):
                response = self.call(*args)
                if args[:2] == command:
                    raise OrcaDisconnected(' '.join(command))
                return response
            self.host.call = lose_response
            with self.subTest(command=command), patch('orca_host.time.sleep') as sleep:
                final = dispatch_one(self.host, self.loop, 'resolve', 80100 + i, None, None, lambda _: None)
                self.assertEqual('verified', final['receipt']['result'])
                sleep.assert_called_once_with(2)
                for pair in (('orchestration', 'send'), ('agent', 'send'), ('terminal', 'close')):
                    self.assertEqual(1, sum(a[:2] == pair for a in self.call.calls))

    def test_outage_backs_off_and_revalidates_binding(self):
        run = self.host.start('resolve', self.loop, 80001)
        def unavailable(*args):
            raise OrcaDisconnected('bot list')
        self.host.call = unavailable
        pauses = []
        def wake(delay):
            pauses.append(delay)
            if len(pauses) == 7:
                self.call.bots[0]['id'] = 'other'
                self.host.call = self.call
        with patch('orca_host.time.sleep', side_effect=wake), self.assertRaisesRegex(ValueError, 'Bot changed'):
            dispatch_one(self.host, self.loop, 'resolve', None, self.host.current(), None, lambda _: None)
        self.assertEqual([2, 4, 8, 16, 32, 60, 60], pauses)
        self.assertEqual(run['tag'], self.host.current()['tag'])

    def test_disconnect_does_not_reset_explicit_deadline(self):
        self.host.start('resolve', self.loop, 80001)
        def unavailable(*args):
            raise OrcaDisconnected('bot list')
        self.host.call = unavailable
        with patch('orca_host.time.monotonic', side_effect=[10, 12, 13]), patch('orca_host.time.sleep') as sleep:
            result = dispatch_one(self.host, self.loop, 'wait', None, self.host.current(), 3, lambda _: None)
        sleep.assert_called_once_with(1)
        self.assertTrue(result['timed_out'])
        self.assertTrue(self.host.status()['occupied'])

    def test_bound_continuation_must_finish_own_turn_in_original_chat(self):
        job = self.host.start('resolve', self.loop, 80001)
        self.call.goal_outcome = 'failure'
        run = self.host.current()
        run['continuation_request'] = 'end-request'
        self.host.save(run)
        self.call.reply('unresolved')
        valid = dict(orcaSessionId=job['chat'], requestId='end-request', status='done', turn='own', outcome='success')
        for bad in [dict(orcaSessionId='other'), dict(requestId='other'), dict(turn='shared'), dict(outcome='failure')]:
            self.call.end_turn = dict(valid, **bad)
            with self.assertRaisesRegex(ValueError, 'continuation'):
                self.host.collect(self.loop)
            self.assertTrue(self.host.status()['occupied'])
        self.call.end_turn = dict(valid, status='timed_out')
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.end_turn = valid
        self.assertEqual('done', self.host.collect(self.loop)['status'])
        self.assertEqual(1, len(self.call.chats))

    def test_dispatcher_lock_rejects_second_receiver_without_blocking_status(self):
        with dispatcher_lock(self.root):
            with self.assertRaisesRegex(ValueError, 'already running'), dispatcher_lock(self.root):
                self.fail('two receivers')
            self.assertEqual('idle', self.host.status()['status'])
        with dispatcher_lock(self.root):
            self.assertFalse(self.host.current())

    def test_unconfirmed_root_cause_releases_lane_without_another_scan(self):
        first = self.host.start('resolve', self.loop, 80001)
        self.call.outcomes = ['unresolved']
        with patch.object(self.loop, 'scan', side_effect=OSError('no evidence service')):
            result = await_final(self.host, self.loop, first)
        self.assertEqual('done', result['status'])
        self.assertEqual('unresolved', result['receipt']['result'])
        self.assertFalse(self.host.status()['occupied'])
        self.assertIsNone(self.call.terminal)
        with self.assertRaisesRegex(ValueError, 'not pending'):
            self.host.start('resolve', self.loop, 80001)
        next_job = self.host.start('resolve', self.loop, 80002)
        self.assertNotEqual(first['chat'], next_job['chat'])
        self.call.reply('verified')
        self.assertEqual([MR], self.host.collect(self.loop)['receipt']['mrs'])

    def test_verified_requires_mr_links_and_plan_forbids_them(self):
        self.host.start('resolve', self.loop, 80001)
        for bad in (None, [], [None], [123], MR, [''], ['not a link'], [MR + '?token=test'],
                    ['https://name@code.example.org/mr/3'], ['https://code.example.org/']):
            self.call.reply('verified', mrs=bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.host.collect(self.loop)
            self.call.mails.pop()
            self.assertTrue(self.host.status()['occupied'])
        links = [MR, MR + '2']
        self.call.reply('verified', mrs=links)
        self.assertEqual(links, self.host.collect(self.loop)['receipt']['mrs'])
        self.host.start('plan', self.loop, 80002)
        self.call.reply('planned', mrs=links)
        with self.assertRaisesRegex(ValueError, 'envelope'):
            self.host.collect(self.loop)

    def test_separate_chat_same_workspace_wait_blocks_every_other_job(self):
        first = self.host.start('resolve',self.loop,80001)
        prompt = self.call.goal
        for term in ('下载同版辅助文件和包体', '安装、启动、复现', '构建和测试'):
            self.assertIn(term, prompt)
        cli = Path(__file__).resolve().parents[3] / '.agents/skills/jnpm-cli/scripts/jnpm.py'
        self.assertIn(str(cli), self.call.goal)
        self.call.reply('blocked')
        self.assertEqual('running',self.host.collect(self.loop)['status'])
        other = Host(self.root, self.root, self.call)
        with self.assertRaisesRegex(ValueError,'occupied'):
            other.start('plan',self.loop,80002)
        self.assertEqual(1, len(self.call.chats))
        # Neither idle turns nor background-agent gaps are completion.
        for state in ('working', 'done'):
            self.call.state = state
            self.assertEqual('running', other.collect(self.loop)['status'])
        self.call.reply('verified')
        self.assertEqual('done',other.collect(self.loop)['status'])
        self.assertIsNone(self.call.terminal)
        second = other.start('plan',self.loop,80002)
        self.assertNotEqual(first['chat'],second['chat'])
        self.assertEqual(80002,second['issue'])
        self.call.reply('planned')
        self.assertEqual('done',other.collect(self.loop)['status'])
        with self.assertRaisesRegex(ValueError, 'not pending'):
            other.start('plan', self.loop, 80002)
        self.assertFalse(any(a[:2] in [('worktree','create'),('orchestration','worker-start')] for a in self.call.calls))

    def test_status_prefers_current_owner_over_newer_history(self):
        first = self.host.start('plan', self.loop, 80001)
        with transaction(self.host.path) as db:
            # A restored handoff can predate the latest archive.
            archived = json.loads(db.execute('SELECT data FROM handoffs WHERE active=1').fetchone()[0])
            archived.update(tag='later', status='done', receipt={'result': 'planned'})
            db.execute("INSERT INTO handoffs VALUES('later',NULL,0,?)", (json.dumps(archived),))
        self.assertEqual(dict(first, occupied=True), self.host.status())
        self.call.reply('planned')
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
        self.assertNotIn('创建草稿 MR', self.call.goal)
        self.call.reply('needs_approval',plan='方案')
        self.call.reply('verified')
        with self.assertRaisesRegex(ValueError,'goal'):
            self.host.collect(self.loop)
        self.call.mails.pop()
        self.call.reply('planned')
        self.assertEqual('planned',self.host.collect(self.loop)['receipt']['result'])
        self.assertFalse(self.host.status()['occupied'])

    def test_only_one_sender_under_race(self):
        def start(_):
            try:
                return self.host.start('resolve', self.loop, 80001)['status']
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
            self.host.start('resolve', self.loop, 80001)
        other = Host(self.root,self.root,self.call)
        self.call.reply('needs_approval',plan='simulated',agents=['one','two'])
        with self.assertRaisesRegex(ValueError, 'bot wait'):
            other.collect(self.loop)
        self.assertEqual('running', other.collect(self.loop, launch=True)['status'])
        self.call.reply('verified')
        self.assertEqual('verified',other.collect(self.loop)['receipt']['result'])
        self.assertEqual(1,len(self.call.chats))

    def test_goal_inspects_chat_only_on_final_receipt(self):
        result = self.host.start('resolve', self.loop, 80001)
        self.assertIn('JNPM V2.4 [resolve]', self.call.goal)
        self.call.entries = [dict(kind='approval', pending=True)]
        self.call.outcomes = ['blocked', 'needs_input', 'needs_approval', 'verified']
        done = await_final(self.host, self.loop, result)
        self.assertEqual('done', done['status'])
        self.assertEqual('verified', done['receipt']['result'])
        self.assertEqual(1, sum(a[:2] == ('agent', 'read') for a in self.call.calls))
        self.assertEqual(1, len(self.call.chats))
        self.assertEqual('done', self.host.status()['status'])

    def test_receipt_can_settle_on_first_finished_turn_without_a_confirmation(self):
        self.host.start('plan', self.loop, 80001)
        self.call.entries.append(dict(kind='message', role='assistant', text='方案已确认。'))
        self.call.reply('planned')
        self.call.calls.clear()
        self.assertEqual('planned', self.host.collect(self.loop)['receipt']['result'])
        self.assertEqual([('agent', 'read'), ('agent', 'wait')],
                         [a[:2] for a in self.call.calls if a[0] == 'agent'])
        self.assertFalse(self.host.status()['occupied'])

    def test_quiet_followups_do_not_resend_or_release_before_verified_turn(self):
        self.host.start('plan', self.loop, 80001)
        self.call.entries.append(dict(kind='message', role='assistant', text='方案已确认。'))
        self.call.entries.append(dict(kind='message', role='assistant', text='NO_REPLY'))
        # Silence, even after a finished turn, is not a machine receipt.
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.reply('planned')
        self.call.state = 'working'
        for _ in range(3):
            self.call.entries.append(dict(kind='message', role='assistant', text='NO_REPLY'))
            self.assertEqual('running', self.host.collect(self.loop)['status'])
            self.assertTrue(self.host.status()['occupied'])
            self.assertIsNotNone(self.call.terminal)
        self.call.state = 'done'
        self.assertEqual('planned', self.host.collect(self.loop)['receipt']['result'])
        self.assertFalse(self.host.status()['occupied'])
        self.assertEqual('idle', self.host.collect(self.loop)['status'])
        for cmd in [('agent', 'send'), ('orchestration', 'send'), ('terminal', 'close')]:
            self.assertEqual(1, sum(a[:2] == cmd for a in self.call.calls))

    def test_recovered_handoff_uses_actual_mail_id_in_goal(self):
        self.call.lost = True
        with self.assertRaises(OSError):
            self.host.start('resolve', self.loop, 80001)
        self.call.mails[0]['id'] = 'msg_recovered'
        recovered = Host(self.root, self.root, self.call)
        recovered.collect(self.loop, launch=True)
        self.assertIn('reply --id msg_recovered ', self.call.goal)
        self.assertEqual(self.call.goal, recovered.current()['goal'])

    def test_goal_holds_lane_until_turn_and_receipt_match(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('verified')
        self.call.state = 'working'
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.state = 'done'
        self.call.wait_status = 'timed_out'
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.wait_status = 'done'
        self.call.goal_turn = 'shared'
        with self.assertRaisesRegex(ValueError, 'unverified Goal'):
            self.host.collect(self.loop)
        self.assertTrue(self.host.status()['occupied'])
        self.call.goal_turn = 'own'
        self.assertEqual('done', self.host.collect(self.loop)['status'])

    def test_lost_goal_response_reconciles_exact_input_without_resending(self):
        self.call.lost_goal = True
        with self.assertRaisesRegex(OSError, 'Goal response'):
            self.host.start('plan', self.loop, 80001)
        other = Host(self.root, self.root, self.call)
        original = self.call.entries.pop()
        for invalid in ([], [dict(original, role='assistant')], [dict(original, text='/goal other')],
                        [original, original]):
            self.call.entries = invalid
            with self.assertRaisesRegex(ValueError, 'uncertain'):
                other.collect(self.loop, launch=True)
        self.call.entries = [original]
        self.assertEqual('running', other.collect(self.loop)['status'])
        self.call.reply('planned')
        self.assertEqual('done', other.collect(self.loop)['status'])
        self.assertEqual(1, sum(a[:2] == ('agent', 'send') for a in self.call.calls))

    def test_older_bound_resolve_keeps_original_goal_and_receipt(self):
        for version, issue_id in [('2.2', 80001), ('2.3', 80002)]:
            goal = f'/goal JNPM V{version} [resolve] 原授权'
            self.call.lost_goal = True
            with (patch('orca_host.PROTOCOL', version), patch('orca_host.handoff', return_value=dict(goal=goal)),
                  self.assertRaisesRegex(OSError, 'Goal response lost')):
                self.host.start('resolve', self.loop, issue_id)
            self.call.lost_goal = False
            self.call.calls.clear()
            other = Host(self.root, self.root, self.call)
            self.assertEqual('running', other.collect(self.loop, launch=True)['status'])
            self.assertEqual(goal, other.current()['goal'])
            self.call.reply('verified', mrs=None)
            self.assertEqual('done', other.collect(self.loop)['status'])
            self.assertNotIn(('agent', 'send'), [a[:2] for a in self.call.calls])

    def test_removed_mode_cannot_be_launched_by_recovery(self):
        self.call.lost = True
        with self.assertRaises(OSError):
            self.host.start('plan', self.loop, 80001)
        run = self.host.current()
        run.update(mode='once', protocol='2.3')
        self.host.save(run)
        with self.assertRaisesRegex(ValueError, 'unsupported handoff'):
            self.host.collect(self.loop, launch=True)
        self.assertTrue(self.host.status()['occupied'])
        self.assertNotIn(('agent', 'send'), [a[:2] for a in self.call.calls])

    def test_unsupported_versions_stay_occupied_even_with_a_goal_and_receipt(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('verified')
        self.call.calls.clear()
        for version in (None, '2.1', '9.9'):
            run = self.host.current()
            run['protocol'] = version
            self.host.save(run)
            with self.assertRaisesRegex(ValueError, 'unsupported handoff'):
                self.host.collect(self.loop, launch=True)
            self.assertTrue(self.host.status()['occupied'])
        self.assertFalse(any(a[0] in ('agent', 'terminal') for a in self.call.calls))

    def test_incompatible_run_never_releases_or_restarts(self):
        self.host.start('resolve', self.loop, 80001)
        run = self.host.current()
        del run['goal'], run['goal_request']
        self.host.save(run)
        self.call.calls.clear()
        self.call.reply('verified')
        with self.assertRaisesRegex(ValueError, 'unsupported handoff'):
            self.host.collect(self.loop, launch=True)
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

    def test_recovery_uses_persisted_binding_when_global_history_rolls_off(self):
        self.host.start('plan', self.loop, 80001)
        self.call.reply('planned')
        self.call.mails.pop(0)
        other = Host(self.root, self.root, self.call)
        self.assertEqual('done', other.collect(self.loop)['status'])
        self.assertEqual(1, len(self.call.chats))

    def test_wrong_bot_wrong_sender_or_lost_evidence_blocks(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.reply('needs_approval',plan='test',agents=['a','b'])
        self.host.collect(self.loop)
        self.call.bots[0]['id']='replacement'
        with self.assertRaisesRegex(ValueError,'Bot changed'):
            self.host.collect(self.loop)
        self.call.bots[0]['id']='claude-id'
        self.call.mails[-1]['from_handle']='bot:other'
        with self.assertRaisesRegex(ValueError,'participant'):
            self.host.collect(self.loop)
        self.assertTrue(self.host.current())

    def test_terminal_mismatch_not_closed(self):
        self.host.start('plan', self.loop, 80001)
        self.call.reply('planned')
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
        self.host.start('plan', self.loop, 80001)
        self.call.reply('planned')
        with patch.object(self.loop, 'scan', side_effect=OSError('scan interrupted')), self.assertRaises(OSError):
            self.host.collect(self.loop)
        self.assertIsNone(self.call.terminal)
        self.assertTrue(self.host.status()['occupied'])
        self.assertEqual('running', self.host.status()['status'])
        other = Host(self.root, self.root, self.call)
        self.assertEqual('done', other.collect(self.loop)['status'])
        self.assertFalse(other.status()['occupied'])
        self.assertEqual(1, len(self.call.chats))


class DurableTests(HostFixture):
    def test_experiment_policy_rejects_incomplete_claims_before_commit(self):
        result = self.host.start('resolve', self.loop, 80001)
        self.assertEqual('experiment-v1', self.host.current()['investigation_policy'])
        for text in ('experiment-v1', '临时插桩', '最小实验', '无须唯一还原历史事故', 'investigation'):
            self.assertIn(text, self.call.goal)
        blocked = dict(kind='blocked', attempt='目标服启动', blocker='无节点',
                       fallback='离线用例缺协议数据', evidence='启动记录 AC3')
        invalid = [None, {}, dict(kind='static'), dict(EXPERIMENT, control=' '),
                   dict(EXPERIMENT, action=[]), dict(blocked, fallback=''),
                   dict(kind='excluded', reason='unknown', evidence='缺日志')]
        for proof in invalid:
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                self.store(investigation=proof)
        for proof in (EXPERIMENT, blocked, dict(kind='excluded', reason='already_fixed', evidence='MR')):
            with self.assertRaises(ValueError):
                self.store('verified', mrs=[MR], investigation=proof)
        self.assertIsNone(self.host.receipt(self.host.current()))
        self.store(investigation=blocked)
        done = self.host.collect(self.loop, expected_tag=result['tag'])
        self.assertEqual(blocked, done['receipt']['investigation'])
        self.assertEqual(80002, self.host.start('resolve', self.loop, None)['issue'])

    def test_saved_legacy_local_goal_and_read_only_plan_do_not_require_experiments(self):
        with patch('orca_host.handoff', return_value=dict(delivery='local', goal='/goal JNPM V2.4 [resolve]')):
            self.host.start('resolve', self.loop, 80001)
        self.store()
        other = Host(self.root, self.root, self.call)
        self.assertNotIn('investigation', other.collect(self.loop)['receipt'])
        other.start('plan', self.loop, 80002)
        self.assertNotIn('experiment-v1', self.call.goal)
        self.assertNotIn('临时插桩', self.call.goal)
        with self.assertRaises(ValueError):
            self.store('planned', investigation=EXPERIMENT)
        self.store('planned')
        self.assertEqual('planned', other.collect(self.loop)['receipt']['result'])

    def test_protocol_examples_match_the_new_goals(self):
        from orca_host import RULES, validate_receipt
        examples = [json.loads(line.split(' ', 1)[1]) for line in RULES.read_text(encoding='utf8').splitlines()
                    if line.startswith('<原标记> ')]
        self.assertEqual({'experiment', 'blocked', 'excluded'},
                         {row['investigation']['kind'] for row in examples if row['result'] == 'unresolved'})
        for row in examples:
            mode = 'plan' if row['result'] == 'planned' else 'resolve'
            validate_receipt(row, dict(mode=mode, protocol='2.4',
                             **handoff(self.root, dict(issue=1, generation=1, owner=77, reverts=0), mode, 'tag')))

    def test_failed_model_without_receipt_releases_and_continues(self):
        self.call.goal_outcome = 'failure'
        self.call.state = None  # Orca recorded an error as the last entry, not a response.
        events = []
        def observe(event):
            events.append(event)
            if event.get('issue') == 80002:
                raise KeyboardInterrupt
        with patch('orca_host.TURN_CHECK_SECONDS', 0), self.assertRaises(KeyboardInterrupt):
            resolve_continuously(self.host, self.loop, None, observe)
        self.assertEqual(['running', 'done', 'running'], [e['status'] for e in events])
        receipt = events[1]['receipt']
        self.assertEqual(('unresolved', 'orca_failed_turn', 'request-1'),
                         (receipt['result'], receipt['source'], receipt['request_id']))
        self.assertEqual(80002, self.host.current()['job']['issue'])
        self.assertEqual(2, len(self.call.chats))
        self.assertEqual(1, sum(c[:2] == ('terminal', 'close') for c in self.call.calls))

    def test_inconclusive_or_busy_turn_cannot_release(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.goal_outcome = 'failure'
        for status, turn, state, agent in [('timed_out', 'own', 'done', 'done'),
                                           ('unproven', 'own', 'done', 'done'),
                                           ('done', 'shared', 'done', 'done'),
                                           ('done', 'own', 'working', 'done'),
                                           ('done', 'own', None, 'working')]:
            self.call.wait_status, self.call.goal_turn = status, turn
            self.call.state, self.call.agent_state = state, agent
            self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.chats[0]['closed'] = True
        self.call.terminal = None
        self.assertEqual('unresolved', self.host.collect(self.loop)['receipt']['result'])

    def test_failed_plan_does_not_auto_settle(self):
        self.host.start('plan', self.loop, 80001)
        self.call.goal_outcome = 'failure'
        self.assertEqual('running', self.host.collect(self.loop)['status'])

    def test_failed_continuation_checks_binding_and_preserves_racing_receipt(self):
        result = self.host.start('resolve', self.loop, 80001)
        run = self.host.current()
        run['continuation_request'] = 'end-request'
        self.host.save(run)
        self.call.end_turn = dict(status='done', turn='own', outcome='failure',
                                  orcaSessionId='wrong', requestId='end-request')
        with self.assertRaisesRegex(ValueError, 'wrong failed turn'):
            self.host.collect(self.loop)
        self.call.end_turn['orcaSessionId'] = result['chat']
        def during_close(*args):
            self.store()
            return True
        with patch.object(self.host, '_failure_stopped', side_effect=during_close):
            self.assertEqual('running', self.host.collect(self.loop)['status'])
        with patch.object(self.host, '_close', side_effect=OSError('interrupted')), self.assertRaises(OSError):
            self.host.collect(self.loop)
        self.assertEqual('local', self.host.current()['bot_receipt']['source'])
        recovered = Host(self.root, self.root, self.call)
        self.assertEqual('end-request', recovered.collect(self.loop)['receipt']['request_id'])

    def test_requeue_without_dumps_runs_once_with_current_experiment_policy(self):
        with patch('orca_host.handoff', return_value=dict(delivery='local', goal='/goal JNPM V2.4 [resolve]')):
            old = self.host.start('resolve', self.loop, 80001)
        self.store()
        self.host.collect(self.loop)
        self.assertEqual([80001], self.host.requeue(self.loop, {old['tag']: []}))
        self.host.start('resolve', self.loop, 80001)
        run = self.host.current()
        self.assertEqual(old['tag'], run['job']['previous_tag'])
        self.assertEqual('experiment-v1', run['investigation_policy'])
        self.assertIn('codex/80001-', self.call.goal)
        self.assertNotIn('原始 Minidump', self.call.goal)
        self.store()
        self.host.collect(self.loop)
        self.assertEqual([80002], [row['issue'] for row in self.loop.scan()['pending']])

    def test_requeue_unresolved_preserves_previous_result_and_attaches_only_its_dumps(self):
        old = self.host.start('resolve', self.loop, 80001)
        self.store()
        self.host.collect(self.loop)
        done = self.host.start('resolve', self.loop, 80002)
        self.store('verified', mrs=[MR])
        self.host.collect(self.loop)
        dumps = [dict(path='C:/case/one.dmp', sha256='a' * 64)]
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            self.host.requeue(self.loop, {old['tag']: dumps, done['tag']: dumps})
        self.assertEqual([], self.loop.scan()['pending'])
        self.assertEqual([80001], self.host.requeue(self.loop, {old['tag']: dumps}))
        with self.assertRaisesRegex(ValueError, 'retried'):
            self.host.requeue(self.loop, {old['tag']: dumps})
        with self.assertRaisesRegex(ValueError, 'requires resolve'):
            self.host.start('plan', self.loop, 80001)
        self.host.start('resolve', self.loop, None)
        job = self.host.current()['job']
        self.assertEqual((80001, 2, dumps), (job['issue'], job['generation'], job['dumps']))
        self.assertIn('C:/case/one.dmp', self.call.goal)
        with transaction(self.loop.path) as db:
            previous = db.execute("SELECT * FROM jobs WHERE chat=?", (old['tag'],)).fetchone()
            self.assertEqual((0, 'done', 'unresolved'),
                             (previous['current'], previous['state'], json.loads(previous['report'])['receipt']['result']))

    def store(self, result='unresolved', **fields):
        run = self.host.current()
        if run.get('investigation_policy') and result in ('verified', 'unresolved'):
            proof = dict(EXPERIMENT, regression='原路径与正常路径通过') if result == 'verified' else EXPERIMENT
            fields.setdefault('investigation', proof)
        body = run['tag'] + ' ' + json.dumps(dict(status='done', result=result, summary='结论', **fields))
        return record(self.host.path, run['tag'], run['chat'], run['message'], body)

    def test_goal_command_commits_from_a_separate_process(self):
        directory = self.root / '.unity-agent/jnpm-loop'
        host = Host(directory, self.root, self.call)
        loop = Loop(directory, self.root, self.query)
        result = host.start('resolve', loop, 80001)
        command = self.call.goal.split('。用 ', 1)[1].split(' <UTF-8文件>', 1)[0]
        body = self.root / '本单 回执.txt'
        body.write_text(result['tag'] + ' {"status":"done","result":"unresolved","summary":"证据不足"}',
                        encoding='utf-8-sig')
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root))
        rejected = subprocess.run([*shlex.split(command), str(body)], env=env, cwd=self.root,
                                  capture_output=True, encoding='utf-8', timeout=15)
        self.assertNotEqual(0, rejected.returncode)
        self.assertIn('investigation', rejected.stderr)
        self.assertIsNone(host.receipt(host.current()))
        body.write_text(result['tag'] + ' ' + json.dumps(dict(status='done', result='unresolved',
                        summary='证据不足', investigation=EXPERIMENT), ensure_ascii=False), encoding='utf-8-sig')
        ids = []
        for _ in range(2):
            output = subprocess.check_output([*shlex.split(command), str(body)], env=env, cwd=self.root,
                                             encoding='utf-8', timeout=15)
            ids.append(json.loads(output)['receipt_id'])
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(ids[0], host.collect(loop)['receipt']['receipt_id'])

    def test_native_goal_is_a_single_queued_chat_command_after_binding(self):
        for mode, issue_id in [('plan', 80001), ('resolve', 80002)]:
            with self.subTest(mode=mode):
                self.call.calls.clear()
                result = self.host.start(mode, self.loop, issue_id)
                bootstrap = self.call.mails[0]['body']
                self.assertIn('NO_REPLY', bootstrap)
                self.assertNotIn('/goal', bootstrap)
                self.assertNotIn('jnpm.py', bootstrap)
                self.assertTrue(bootstrap.startswith(f'JNPM V2.4 [{mode}]'))
                self.assertNotIn('unity_goal_setter', bootstrap)
                self.assertTrue(self.call.goal.startswith(f'/goal JNPM V2.4 [{mode}]'))
                self.assertEqual(self.call.goal.count('/goal'), 1)
                self.assertLessEqual(len(self.call.goal), 4000)
                for term in ('unity_goal_setter', 'Task Goal v1', 'AC1', '不得代拟', '逐项'):
                    self.assertIn(term, self.call.goal)
                self.assertIn('内部记录', self.call.goal)
                self.assertNotIn('在主会话展示', self.call.goal)
                # The evaluator should need only the bound reply result, never a future turn.
                condition, instructions = self.call.goal.split('执行要求：', 1)
                self.assertIn('--chat ' + result['chat'] + ' --id root', condition)
                self.assertIn('receipt_id', condition)
                self.assertIn('receipt.py', condition)
                self.assertNotIn('NO_REPLY', self.call.goal)
                self.assertNotIn('续轮', self.call.goal)
                self.assertIn('第一句直接说准备查什么', instructions)
                self.assertNotIn('{handoff_message_id}', self.call.goal)
                self.assertEqual(self.call.goal, self.host.current()['goal'])
                self.assertIn('正文', self.call.goal)
                self.assertIn('评论', self.call.goal)
                self.assertIn('静默核单', instructions)
                self.assertIn(result['tag'], self.call.goal)
                self.assertNotIn('orchestration reply', self.call.goal)
                self.assertEqual('request-1', self.host.current()['goal_request'])
                self.host.collect(self.loop)
                self.store('cancelled')
                self.host.collect(self.loop)
                self.assertEqual(1, sum(a[:2] == ('agent', 'send') for a in self.call.calls))

    def test_closed_tab_cleaned_mailbox_and_dispatcher_restart(self):
        self.host.start('resolve', self.loop, 80001)
        self.call.chats[0]['closed'] = True
        self.call.mails.clear()
        self.call.entries.clear()
        self.call.terminal = None
        self.call.calls.clear()
        receipt_id = self.store()
        self.assertFalse(self.call.calls)
        other = Host(self.root, self.root, self.call)
        self.call.state = 'working'
        self.assertEqual('running', other.collect(self.loop)['status'])
        self.call.state = None  # Cleared transcript, but the original turn is still provable.
        self.call.wait_status = 'timed_out'
        self.assertEqual('running', other.collect(self.loop)['status'])
        self.call.wait_status = 'done'
        self.assertEqual(receipt_id, other.collect(self.loop)['receipt']['receipt_id'])
        self.assertFalse(any(a[0] == 'orchestration' for a in self.call.calls))
        self.assertEqual(80002, other.start('resolve', self.loop, None)['issue'])

    def test_new_handoff_ignores_mail_only_and_wakes_after_offline_commit(self):
        result = self.host.start('resolve', self.loop, 80001)
        self.call.reply('verified')
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.calls.clear()
        def commit(seconds):
            self.assertEqual(2, seconds)
            self.assertFalse(self.call.calls)
            self.store()
        with patch('orca_host.time.sleep', side_effect=commit):
            done = await_final(self.host, self.loop, result)
        self.assertEqual('unresolved', done['receipt']['result'])
        self.assertFalse(any(a[0] == 'orchestration' for a in self.call.calls))

    def test_orca_restart_during_settlement(self):
        self.host.start('resolve', self.loop, 80001)
        self.store('verified', mrs=[MR])
        self.host.call = lambda *args: (_ for _ in ()).throw(OrcaDisconnected('bot list'))
        def reconnect(seconds):
            self.assertEqual(2, seconds)
            self.call.mails.clear()
            self.call.chats[0]['closed'] = True
            self.host.call = self.call
        events = []
        with patch('orca_host.time.sleep', side_effect=reconnect):
            result = dispatch_one(self.host, self.loop, 'resolve', None, self.host.current(), None, events.append)
        self.assertEqual([MR], result['receipt']['mrs'])
        self.assertEqual(1, sum(a[:2] == ('agent', 'send') for a in self.call.calls))
        self.assertEqual(['orca_disconnected', 'orca_reconnected'], [e['status'] for e in events])

    def test_expired_turn_needs_matching_request_and_done_session(self):
        self.host.start('resolve', self.loop, 80001)
        self.store()
        wait = dict(status='unproven', reason='receipt_unavailable', requestId='other')
        def call(*args):
            return wait if args[:2] == ('agent', 'wait') else self.call(*args)
        self.host.call = call
        with self.assertRaisesRegex(ValueError, 'wrong Goal'):
            self.host.collect(self.loop)
        wait['requestId'] = 'request-1'
        self.call.state = 'working'
        self.assertEqual('running', self.host.collect(self.loop)['status'])
        self.call.state = 'done'
        self.assertEqual('done', self.host.collect(self.loop)['status'])

    def test_bound_immutable_result(self):
        run = self.host.start('resolve', self.loop, 80001)
        body = run['tag'] + ' ' + json.dumps(dict(status='done', result='unresolved', summary='结论',
                                                  investigation=EXPERIMENT))
        for chat, message, value in [('other', 'root', body), (run['chat'], 'other', body),
                                     (run['chat'], 'root', 'wrong ' + body),
                                     (run['chat'], 'root', body[:-1] + ',"summary":"x"}')]:
            with self.assertRaises(ValueError):
                record(self.host.path, run['tag'], chat, message, value)
        for invalid in ('verified', 'planned'):
            with self.assertRaises(ValueError):
                self.store(invalid)
        with ThreadPoolExecutor(2) as pool:
            ids = list(pool.map(self.store, ['unresolved', 'unresolved']))
        self.assertEqual(ids[0], ids[1])
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            self.store('cancelled')
        self.assertEqual(ids[0], self.host.collect(self.loop)['receipt']['receipt_id'])
        self.host.start('plan', self.loop, 80002)
        self.assertEqual(ids[0], record(self.host.path, run['tag'], run['chat'], 'root', body))
        self.assertEqual('running', self.host.collect(self.loop)['status'])
