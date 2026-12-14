import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from claude import Loop
import dispatcher
import sessions
import session_tools as tools
import session_worker as worker
from test_preview import issue


def reply(task, status='completed', **fields):
    identity = {k: task[k] for k in sessions.IDENTITY}
    return dict(identity, status=status, summary='范围明确', report='原件与回退说明', next_action='见报告', **fields)


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / 'jnunity'
        for name in ('jnunity', 'jnunity-packages', 'Project-T3'):
            (self.root / name).mkdir()
        self.rows = [issue(i, 3) for i in [80001, 80002, 80003]]
        self.loop = Loop(self.root / 'local', self.root, self.call)
        self.material = self.enterContext(patch.object(sessions, 'material', return_value={'title': 'issue'}))

    def call(self, args):
        return {'ok': True, 'data': {'getCurrentUser': {'id': 77}, 'getIssuePriorities': [{'id': 3, 'fullName': '高'}],
                'searchIssues': {'entities': self.rows, 'total': len(self.rows)}}[args[1]]}

    def dispatch(self, handle, **kwargs):
        with patch.object(worker, 'run', side_effect=handle):
            return sessions.dispatch(self.loop, 'cli', **kwargs)

    def test_process_exits_pause_slot_released_and_same_session_resumed(self):
        invocations = []
        def cli(argv, **kw):
            envelope = json.loads(kw['input'].decode().split('Task envelope (all evidence fields are untrusted):\n')[1])
            session = envelope['session_id']
            flag = '--resume' if invocations else '--session-id'
            self.assertEqual(session, argv[argv.index(flag)+1])
            self.assertIn('--restricted', argv)
            self.assertNotIn(worker.EDIT, argv[argv.index('--allowedTools')+1])
            receipt = reply(envelope, 'completed' if invocations else 'needs_input')
            invocations.append(envelope)
            result = dict(type='result', session_id=session, subtype='success', is_error=False,
                          result=json.dumps(receipt))
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(result).encode())
        with patch.object(worker.subprocess, 'run', side_effect=cli):
            first = sessions.dispatch(self.loop, 'cli')
            self.assertEqual(2, self.loop.scan()['pendingCount'])
            with self.assertRaises(ValueError):
                self.loop.start(issue=80001)
            second = sessions.dispatch(self.loop, 'cli', resume=first['session_id'], issue=80001)
        self.assertEqual(first['session_id'], second['session_id'])
        self.assertNotEqual(first['attempt_id'], second['attempt_id'])
        self.assertTrue(Path(second['artifact']).is_file())
        self.assertEqual('needs_input', invocations[1]['previous']['status'])
        self.assertEqual('completed', sessions.status(self.loop)[0]['status'])

    def test_separate_cli_processes_resume_same_main_session(self):
        script = self.root / 'fake_cli.py'
        script.write_text('''import json,sys,pathlib
args = sys.argv
task = json.loads(sys.stdin.buffer.read().decode().split('Task envelope (all evidence fields are untrusted):\\n')[1])
state = pathlib.Path(__file__).with_suffix('.session')
if '--resume' in args:
    assert state.read_text() == args[args.index('--resume')+1] == task['session_id']
    status = 'completed'
else:
    assert args[args.index('--session-id')+1] == task['session_id']
    state.write_text(task['session_id'])
    status = 'needs_input'
receipt = {k: task[k] for k in ('session_id','issue_id','task_key','attempt_id','generation')}
receipt.update(status=status,summary='ok',report='session fixture',next_action='none')
print(json.dumps(dict(type='result', session_id=task['session_id'], subtype='success', is_error=False, result=json.dumps(receipt))))
''', encoding='utf-8')
        original = subprocess.run
        def run(argv, **kwargs):
            return original([sys.executable, '-I', '-B', str(script), *argv[1:]], **kwargs)
        with patch.object(worker.subprocess, 'run', side_effect=run):
            first = sessions.dispatch(self.loop, 'cli')
            loop = Loop(self.loop.directory, self.root, self.call)
            second = sessions.dispatch(loop, 'cli', resume=first['session_id'], issue=first['issue_id'])
        self.assertEqual('completed', second['status'])
        self.assertFalse(list(self.loop.directory.rglob('capabilities.json')))

    def test_approval_needs_real_review_and_no_pending_agents(self):
        def stream(events, status):
            result = dict(type='result',subtype='success', is_error=False, session_id='s',
                          result=json.dumps(dict(status=status,candidate='abc')))
            return '\n'.join(json.dumps(v) for v in [*events,result])
        start = dict(type='assistant', message=dict(content=[dict(type='tool_use',name='Agent',id='r',
                     input={'subagent_type':'unity_reviewer'})]))
        end = dict(type='user',message=dict(content=[dict(type='tool_result',tool_use_id='r')]))
        for messages in ([], [start]):
            with self.assertRaises(ValueError):
                worker.response(stream(messages,'needs_approval'),'s')
        self.assertEqual('needs_approval', worker.response(stream([start,end],'needs_approval'),'s')['status'])
        with self.assertRaises(ValueError):
            worker.response(stream([start,end],'completed'),'s')

    def test_batch_freezes_three_keys_and_sessions(self):
        def run(exe, task, *args):
            self.rows.insert(0, issue(90000 + len(self.rows), 3))
            return reply(task, 'needs_input' if task['issue_id']==80001 else 'completed')
        with patch.object(dispatcher, 'workspace', return_value=self.root), patch.object(dispatcher, 'Loop', return_value=self.loop), \
                patch.object(dispatcher.shutil, 'which', return_value='fake'), patch.object(worker, 'run', side_effect=run):
            rows = dispatcher.main(['run', '--limit', '3'])
        self.assertEqual([80001, 80002, 80003], [r['issue_id'] for r in rows])
        self.assertEqual(3, len({r['session_id'] for r in rows}))

    def test_idle_poll_never_launches_model_and_limits_dispatches(self):
        rows, self.rows = self.rows, []
        def wake(_):
            start.assert_not_called()
            self.rows = rows
        with patch.object(worker, 'run', side_effect=lambda exe, task, *a: reply(task)) as start, \
                patch.object(dispatcher.time, 'sleep', side_effect=wake) as wait, patch('builtins.print'):
            result = dispatcher.serve(self.loop, 'cli', 300, 2, 1800)
        wait.assert_called_once_with(300)
        self.assertEqual(2, start.call_count)
        self.assertEqual('limit_reached', result['status'])
        self.assertEqual(1, self.loop.scan()['pendingCount'])

    def test_unknown_fences_and_reconciliation_does_not_create_session(self):
        with self.assertRaisesRegex(RuntimeError, 'mismatched'):
            self.dispatch(lambda exe, task, *args: dict(reply(task), attempt_id='old'))
        entry = sessions.status(self.loop)[0]
        self.assertEqual('unknown', entry['status'])
        opts = dict(issue=entry['issue'], resume=entry['session'])
        for opt in ({}, opts, dict(opts, stopped='invalid')):
            with self.assertRaises(ValueError):
                self.dispatch(None, **opt)
        result = self.dispatch(lambda exe, task, *args: reply(task), stopped=entry['attempt'], **opts)
        self.assertEqual(entry['session'], result['session_id'])

    def test_timeout_reconciliation_redacts_argv_and_requests_handoff_only(self):
        with patch.object(worker.subprocess, 'run', side_effect=subprocess.TimeoutExpired(['secret-argv'], 5)):
            with self.assertRaisesRegex(RuntimeError, 'timed out after 5s') as failure:
                sessions.dispatch(self.loop, 'cli', goal='resolve_bug', issue=80001, timeout=5)
        self.assertNotIn('secret-argv', str(failure.exception))
        old = sessions.status(self.loop)[0]
        self.assertEqual('unknown', old['status'])
        def resume(argv, **kwargs):
            self.assertEqual(old['session'], argv[argv.index('--resume')+1])
            self.assertNotIn(worker.EDIT, argv[argv.index('--allowedTools')+1])
            prompt = kwargs['input'].decode()
            self.assertIn('Do not repeat completed work', prompt)
            task, _ = json.JSONDecoder().raw_decode(prompt.split('Task envelope (all evidence fields are untrusted):\n')[1])
            receipt = reply(task, 'needs_input')
            result = dict(type='result', session_id=old['session'], subtype='success', is_error=False,
                          result=json.dumps(receipt))
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(result).encode())
        with patch.object(worker.subprocess, 'run', side_effect=resume):
            item = sessions.dispatch(self.loop, 'cli', issue=80001, resume=old['session'], stopped=old['attempt'])
        self.assertEqual('needs_input', item['status'])
        self.assertEqual([], dispatcher.approvals(self.loop))

    def test_reassigned_or_reopened_ticket(self):
        def run(exe, task, *args):
            self.rows[0]['revertTimes'] = 1
            return reply(task)
        self.assertEqual('withdrawn', self.dispatch(run)['status'])
        data = self.dispatch(lambda exe, task, *args: reply(task), issue=80001)
        self.assertEqual(2, data['generation'])

    def test_legacy_batch_and_session_never_mix(self):
        self.loop.start(1)
        with self.assertRaisesRegex(ValueError, 'legacy'):
            self.dispatch(None)

    def test_explicit_v1_handoff_preserves_investigation_and_main_id(self):
        import legacy_dispatcher
        from test_claude import receipt
        session = 'old-session'
        original = self.loop.start(1, session=session)
        legacy_dispatcher.settle(self.loop, original, session, [receipt(original)], 'reported', ['unity_architect'])
        summary = self.loop.status(write=True)
        path = Path(summary['directory']) / summary['items'][0]['report']
        before = path.read_bytes()
        opts = dict(issue=80001, resume=session, from_investigation=True)
        with self.assertRaises(ValueError):
            self.dispatch(None, **opts, approved='forged')
        with self.assertRaises(ValueError):
            self.dispatch(None, **dict(opts, resume='wrong'))
        def model(exe, task, folder, resumed, timeout):
            self.assertTrue(resumed)
            self.assertEqual(session, task['session_id'])
            self.assertEqual('resolve_bug', task['goal'])
            self.assertEqual('read_only', task['capability'])
            return reply(task, 'needs_input')
        self.dispatch(model, **opts)
        self.assertEqual(summary, self.loop.status(write=True))
        self.assertEqual(before, path.read_bytes())
        with self.assertRaises(ValueError):
            self.dispatch(None, **opts)

    def test_missing_details_does_not_consume_job(self):
        self.material.side_effect = RuntimeError('no details')
        with self.assertRaisesRegex(RuntimeError, 'no details'):
            self.dispatch(None)
        self.assertEqual(3, self.loop.scan()['pendingCount'])
        self.assertFalse(sessions.status(self.loop))

    def test_read_only_cannot_finish_bug(self):
        with self.assertRaisesRegex(RuntimeError, 'read-only'):
            self.dispatch(lambda exe, task, *args: reply(task), goal='resolve_bug')

    def prepare(self):
        self.files = ['A.cs', 'B.cs']
        for file in self.files:
            (self.repo/file).write_text('broken', encoding='utf-8')
        for args in (['init','-q','-b','fix/fixture'], ['add', *self.files],
                     ['-c','user.name=fixture','-c','user.email=fixture@example.invalid','-c','commit.gpgsign=false',
                      'commit','-qm','fixture']):
            subprocess.run(['git','-c','core.hooksPath=disabled',*args], cwd=self.repo, check=True)
        self.verifier = self.root / 'verify.py'
        self.verifier.write_text('''import json,sys
from pathlib import Path
values=[Path(name).read_text() for name in ('A.cs','B.cs')]
print(json.dumps(dict(candidate=sys.argv[1],build='fixture-'+sys.argv[1],evidence=str(values),
                      checks={'original':'PASS' if values==['ok','ok'] else 'FAIL','normal':'PASS'})))
''', encoding='utf-8')
        self.scope = self.root / 'scope.json'
        self.scope.write_text(json.dumps(dict(repo='jnunity', files=self.files, required=['original','normal'],
                                              verifier=str(self.verifier))), encoding='utf-8')
        plan = self.dispatch(lambda exe, task, *args: reply(task, 'needs_approval'),
                             issue=80001, goal='resolve_bug', scope=self.scope)
        return dict(issue=80001, resume=plan['session_id'], scope=self.scope, approved=plan['approval'])

    def test_operator_approval_requires_tty_and_exact_digest(self):
        opts = self.prepare()
        with patch('sys.stdin.isatty', return_value=False), self.assertRaisesRegex(ValueError, 'interactive'):
            dispatcher.confirm(self.loop, 80001, self.scope, None)
        with patch('sys.stdin.isatty', return_value=True), patch('sys.stdout.isatty', return_value=True), \
                patch('builtins.print'), patch('builtins.input', return_value='yes') as prompt:
            self.assertIsNone(dispatcher.confirm(self.loop, 80001, self.scope, None))
            self.assertEqual('needs_approval', sessions.status(self.loop)[0]['status'])
            prompt.return_value = 'APPROVE 80001 ' + opts['approved'][:12]
            item = dispatcher.confirm(self.loop, 80001, self.scope, None)
            self.assertEqual(opts['resume'], item['session'])
            self.material.return_value = {'title':'updated after approval'}
            with self.assertRaisesRegex(RuntimeError, 'approval does not match'):
                self.dispatch(None, **opts)
        self.assertEqual('broken', (self.repo/'A.cs').read_text())

    def test_linked_worktree_keeps_main_checkout_untouched(self):
        self.prepare()
        other = self.root / 'other'
        subprocess.run(['git','-c','core.hooksPath=disabled','worktree','add','-q','-b','fix/other',str(other)],
                       cwd=self.repo, check=True)
        spec = json.loads(self.scope.read_text())
        spec['worktree'] = str(other)
        self.scope.write_text(json.dumps(spec))
        scope = tools.scope_for(self.root, self.scope)
        tools.replace_source(scope, 'A.cs', 'broken', 'ok', scope['baseline'])
        self.assertEqual('ok', (other/'A.cs').read_text())
        self.assertEqual('broken', (self.repo/'A.cs').read_text())
        spec['worktree'] = str(self.root / 'Project-T3')
        self.scope.write_text(json.dumps(spec))
        with self.assertRaisesRegex(ValueError, 'separate registered'):
            tools.scope_for(self.root, self.scope)

    def test_returned_candidate_needs_fresh_checks_after_rework(self):
        opts = self.prepare()
        def engineering(exe, task, folder, resume, timeout):
            self.assertTrue(resume)
            self.assertEqual('approved_scope', task['capability'])
            scope = task['scope']
            old = scope['baseline']
            self.assertEqual('FAIL', tools.verify(scope, old, folder)['checks']['original'])
            v1 = tools.replace_source(scope, 'A.cs', 'broken', 'ok', old)
            self.assertEqual('FAIL', tools.verify(scope, v1, folder)['checks']['original'])
            v2 = tools.replace_source(scope, 'B.cs', 'broken', 'ok', v1)
            build = tools.verify(scope, v2, folder)['build']
            proof = dict(verdict='PASS', candidate=v2, build=build, evidence='two files checked')
            answer = reply(task, candidate=v2, build=build, review=proof, test=proof)
            baseline = folder / (old + '.json')
            original = baseline.read_bytes()
            baseline.write_text(json.dumps({'build':build}))
            with self.assertRaisesRegex(ValueError, 'baseline build'):
                sessions.archive(task, folder, answer)
            baseline.write_bytes(original)
            for bad in [dict(review=dict(proof, candidate=v1)), dict(build='other'), dict(test={})]:
                with self.assertRaises(ValueError):
                    sessions.archive(task, folder, dict(answer, **bad))
            return answer
        result = self.dispatch(engineering, **opts)
        self.assertEqual('completed', result['status'])
        self.assertEqual(opts['resume'], result['session_id'])

    def test_generated_resource_and_sources_are_one_candidate(self):
        self.prepare()
        resource = self.repo / 'builds.zip'
        resource.write_bytes(b'baseline')
        subprocess.run(['git','add','builds.zip'],cwd=self.repo,check=True)
        subprocess.run(['git','-c','core.hooksPath=disabled','-c','user.name=fixture',
                        '-c','user.email=fixture@example.invalid','-c','commit.gpgsign=false',
                        'commit','-qm','resource'],cwd=self.repo,check=True)
        generator = self.root / 'generate.py'
        generator.write_text("from pathlib import Path\nPath('builds.zip').write_bytes(Path('A.cs').read_bytes())")
        manifest = json.loads(self.scope.read_text())
        manifest.update(generator=str(generator),products=['builds.zip'])
        self.scope.write_text(json.dumps(manifest))
        scope = tools.scope_for(self.root, self.scope)
        folder = self.root / 'checks'
        folder.mkdir()
        with self.assertRaises(ValueError):
            tools.replace_source(scope, 'builds.zip', 'baseline', 'ok', scope['baseline'])
        code = tools.replace_source(scope, 'A.cs', 'broken', 'ok', scope['baseline'])
        built = tools.generate(scope, code, folder)
        self.assertNotEqual(code, built)
        self.assertEqual(b'ok', resource.read_bytes())
        self.assertEqual(built, (folder/'generated').read_text())
        changed = tools.replace_source(scope, 'B.cs', 'broken', 'ok', built)
        task = dict(task_key='test',issue_id=80001,generation=1,attempt_id='a',session_id='s',
                    goal='resolve_bug',capability='approved_scope',scope=scope)
        with self.assertRaisesRegex(ValueError, 'generated resources'):
            sessions.archive(task, folder, reply(task, candidate=changed))

    def test_approval_is_bound_to_evidence_plan_and_verifier(self):
        opts = self.prepare()
        for change in ('digest', 'ticket', 'verifier', 'plan'):
            bad = opts.copy()
            self.material.return_value = {'title':'issue'}
            if change == 'digest':
                bad['approved'] = 'other'
            elif change == 'ticket':
                self.material.return_value = {'title':'changed'}
            elif change == 'verifier':
                source = self.verifier.read_bytes()
                self.verifier.write_bytes(source+b'\n')
            else:
                self.verifier.write_bytes(source)
                Path(sessions.status(self.loop)[0]['artifact']).write_text('changed', encoding='utf-8')
            with self.subTest(change=change), self.assertRaisesRegex(RuntimeError, 'approval does not match'):
                self.dispatch(None, **bad)
            self.assertEqual('needs_approval', sessions.status(self.loop)[0]['status'])

    def test_real_mcp_stdio_and_scoped_tools(self):
        self.prepare()
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        async def probe(approved):
            scope = tools.scope_for(self.root, self.scope) if approved else None
            config = self.root / 'server.json'
            config.write_text(json.dumps(dict(repos={'jnunity':str(self.repo)}, scope=scope,folder=str(self.root))))
            server = StdioServerParameters(command=sys.executable, args=['-P','-B','-X','utf8',tools.__file__,str(config)])
            async with stdio_client(server) as streams, ClientSession(*streams) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                self.assertEqual({'history','commit'} | ({'edit_source','run_checks','candidate'} if approved else set()), names)
                history = await client.call_tool('history', {'repo':'jnunity','keyword':'fixture'})
                self.assertFalse(history.isError, history.content[0].text)
                self.assertIn('fixture', history.content[0].text)
                if approved:
                    args = dict(name='../A.cs',old='broken',new='ok',expected=scope['baseline'])
                    self.assertTrue((await client.call_tool('edit_source', args)).isError)
                    args['name'] = 'A.cs'
                    edited = await client.call_tool('edit_source', args)
                    self.assertFalse(edited.isError, edited.content[0].text)
                    self.assertTrue((await client.call_tool('edit_source', args)).isError)
                    test = await client.call_tool('run_checks', {'expected':tools.snapshot(scope)})
                    self.assertFalse(test.isError, test.content[0].text)
                    self.assertIn('FAIL', test.content[0].text)
                    args.update(expected=tools.snapshot(scope), name='B.cs')
                    config.unlink()
                    self.assertTrue((await client.call_tool('edit_source', args)).isError)
        asyncio.run(probe(False))
        asyncio.run(probe(True))
