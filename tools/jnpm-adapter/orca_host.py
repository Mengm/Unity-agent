"""Single local Orca Claude Bot. One existing workspace, one open handoff, no implicit resends."""
import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from urllib.parse import urlsplit

from adapter import number, transaction
from claude import Loop, workspace
from preview import JNPM_CLI, JNPMNetworkError, readonly_call

RULES = Path(__file__).resolve().parent / 'protocol/orca-host.md'
PREFIX = 'orca_session_id:'
BOT = 'Unity工程协调官'
PROTOCOL = '2.4'
IDLE_SECONDS = 300
HANDOFF_REF = '--id {handoff_message_id}'
# Bound older tasks retain their original Goal, approval scope and receipt format.
GOAL_PROTOCOLS = ('2.2', '2.3', PROTOCOL)
SUCCESS = {'plan': 'planned', 'resolve': 'verified'}
TERMINATIONS = {'rejected', 'cancelled', 'unresolved'}
RESULTS = set(SUCCESS.values()) | TERMINATIONS


class LocalCLI:
    def __init__(self, exe):
        self.exe = exe

    def __call__(self, *args):
        result = subprocess.run([self.exe, *args, "--environment", "local", "--json"],
                                capture_output=True, encoding="utf-8", timeout=40)
        response = json.loads(result.stdout)
        if (args[:2] == ('agent', 'wait') and result.returncode == 2
                and (response.get('result') or {}).get('status') == 'timed_out'):
            return response['result']
        if result.returncode or response.get("ok") is not True:
            raise RuntimeError(f"Orca {args[:2]} request={response.get('id')} "
                               f"{response.get('error', {}).get('message', 'failed')}")
        return response["result"]


def single(rows, label):
    if len(rows) > 1:
        raise ValueError("ambiguous " + label)
    return rows[0] if rows else None


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate final field")
    return result


def identify(call, name, root):
    listing = call('bot', 'list')['bots']
    bot = single([b for b in listing if not any(b.get(k) for k in ('server', 'client', 'onClient'))
                  and b['name'] == name], 'local Bot')
    if not bot or bot.get('agent') != 'claude' or bot.get('paused') is not False or not bot.get('id'):
        raise ValueError(f'需要启用的本机 Claude Bot：{name}；不改用其他 Bot')
    rows = call('worktree', 'ps')['worktrees']
    if not single([w for w in rows if w.get('path') and Path(w['path']).resolve() == root], 'workspace'):
        raise ValueError('existing T3 workspace not registered in local Orca')
    if not RULES.is_file():
        raise ValueError('missing Bot protocol')
    return bot['id']


def bootstrap(root, mode, marker):
    # Orca wraps handoff mail. Only a standalone chat input is a slash command.
    return (f'JNPM V{PROTOCOL} [{mode}] {marker}。只建立独立 Chat 和回执通道。'
            f'唯一工作区 {root.as_posix()}，协议 {RULES.as_posix()}。'
            '本轮不执行任务、不调用工具、不回执，仅输出 NO_REPLY。任务和授权见本 Chat 随后的同标记原生目标。')


def delivery_condition():
    # Describe a completed event. Future silence cannot be proved at the first stop.
    return (f'唯一结束条件：原线程的 done 回执已送达。以本 Chat 的 orca orchestration reply {HANDOFF_REF} '
            '成功返回新 messageId 或原线程核实同一回执为准，当次即完成。')


def handoff(root, job, mode, marker):
    goals = {
        'plan': ('只读方案验证。核查文档、Git 历史和目标版本覆盖，独立复核后仅请真人确认方案。'
                 '禁止实施、构建、复现、回写和外发。'),
        'resolve': ('授权本单取证、读构建日志、下载同版辅助文件和包体、解压、安装、启动、复现、构建和测试。'
                    '确认当前缺陷和根因后直接修复，不等待真人审批。独立评审和必测须通过同一候选。'
                    '授权在本单专用 Git 分支提交、推送并创建草稿 MR，核实目标和提交后以 verified 回传 mrs 链接。'
                    '无法确认问题或根因时直接结束调查，说明证据和缺口，回复 done / unresolved，不等补证，不改工程。'
                    '禁止合入、发布、部署、P4 提交和工单回写。'),
    }
    goal = (f"仅处理 T3 #{job['issue']} 第 {job['generation']} 轮，项目5029、类型19、待修复14、"
            f"指派人ID {job['owner']}、退回 {job['reverts']} 次。{goals[mode]}"
            f'用 "{sys.executable}" -B -X utf8 "{JNPM_CLI}" call 静默核单，'
            f'按 "{(JNPM_CLI.parents[1] / "SKILL.md").as_posix()}" 只读核对字段、正文和必要评论。')
    missing = ('无有效提案时只读说明缺口并以 unresolved 结束。' if mode == 'resolve'
               else '无有效提案时保持只读，说明阻塞。')
    return (f'/goal JNPM V{PROTOCOL} [{mode}] {delivery_condition()}'
            f'执行要求：仅在本 Chat 处理，唯一工作区 {root.as_posix()}。先读并遵守 {RULES.as_posix()}。'
            f'{goal}第一句直接说准备查什么。'
            f'执行前须委托只读原生子代理 unity_goal_setter 拟定目标。不得代拟。{missing}'
            '核实后将 Task Goal v1 和判据（AC1 起）存入内部记录，按最新版逐项留证。'
            '按协议验收或明确终止后先给用户一次结论，'
            f'仅向原 handoff 回复一次 done，前缀为 {marker}。结果不明只查原线程，不重发。')


def bind_handoff(rows, run):
    root = single([m for m in rows if m.get('from_handle') == run['sender']
                   and m['type'] == 'handoff'], 'original handoff')
    if not root:
        raise ValueError('handoff missing; reconcile original sender, never resend')
    target = root['to_handle']
    if (root['subject'] != run['tag'] or root['body'] != run['prompt'] or not target.startswith(PREFIX)
            or not target[len(PREFIX):] or not root['id']
            or (run['chat'] and target != PREFIX + run['chat'])
            or (run['message'] and root['id'] != run['message'])):
        raise ValueError('wrong handoff, chat or message')
    run.update(chat=target[len(PREFIX):], message=root['id'], sequence=root['sequence'])


def completion(rows, run):
    """The dedicated mailbox only receives replies. The verified outbound ID is durable."""
    if run.get('protocol') not in GOAL_PROTOCOLS:
        raise ValueError('unknown handoff protocol')
    final = None
    for msg in sorted(rows, key=lambda m: m['sequence']):
        if msg.get('thread_id') != run['message'] or msg['sequence'] <= run['sequence']:
            continue
        if (msg.get('from_handle') != PREFIX + run['chat'] or msg.get('to_handle') != run['sender']
                or msg['type'] != 'status' or not msg.get('id')):
            raise ValueError('unexpected thread participant')
        prefix, _, body = msg['body'].strip().partition(' ')
        if prefix != run['tag']:
            continue
        data = json.loads(body, object_pairs_hook=unique_object)
        if not isinstance(data, dict):
            raise ValueError('expected a receipt object')
        state = data.get('status')
        if state in ('needs_input', 'needs_approval', 'blocked'):
            if final:
                raise ValueError('activity after final receipt')
            continue  # Historical messages never change scheduling or authorize work.
        result = data.get('result')
        if state != 'done':
            raise ValueError('invalid completion envelope')
        if result not in (SUCCESS[run['mode']], *TERMINATIONS):
            raise ValueError('receipt exceeds or misses goal')
        needs_mrs = run['protocol'] == '2.4' and result == 'verified'
        fields = {'status', 'result', 'summary'}
        if needs_mrs:
            fields.add('mrs')
        if set(data) != fields:
            raise ValueError('invalid completion envelope')
        if not isinstance(data.get('summary'), str) or not data['summary'].strip():
            raise ValueError('missing completion summary')
        receipt = dict(status='done', result=result, summary=data['summary'], message_id=msg['id'])
        if needs_mrs:
            links = data['mrs']
            if not isinstance(links, list) or not links:
                raise ValueError('missing MR links')
            for link in links:
                if not isinstance(link, str) or any(c.isspace() for c in link):
                    raise ValueError('invalid MR link')
                url = urlsplit(link)
                if (url.scheme != 'https' or not url.hostname or not url.path.strip('/')
                        or url.username is not None or url.query or url.fragment):
                    raise ValueError('expected a clean HTTPS MR link')
            receipt['mrs'] = links
        if final and receipt != final:
            raise ValueError('conflicting completion receipts')
        final = receipt
    return final


class Host:
    def __init__(self, directory, root, call, name=BOT):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / 'orca-host.sqlite'
        self.root, self.call, self.name = root, call, name
        self.selector = 'path:' + str(root)
        with transaction(self.path) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS handoffs(
                tag TEXT PRIMARY KEY, active INTEGER UNIQUE, revision INTEGER NOT NULL, data TEXT NOT NULL)''')

    def current(self):
        with transaction(self.path) as db:
            row = db.execute('SELECT data FROM handoffs WHERE active=1').fetchone()
            return json.loads(row[0]) if row else None

    def status(self):
        with transaction(self.path) as db:
            row = db.execute('SELECT active,data FROM handoffs ORDER BY active=1 DESC, rowid DESC LIMIT 1').fetchone()
            if not row:
                return {'status': 'idle'}
            return dict(view(json.loads(row['data']), active=bool(row['active'])), occupied=bool(row['active']))

    def save(self, run, *, bind_loop=None):
        with transaction(self.path) as db:
            if bind_loop:
                db.execute('ATTACH DATABASE ? AS q', (str(bind_loop.path),))
                if not db.execute("""UPDATE q.jobs SET state='running' WHERE key=? AND chat=?
                                  AND state='dispatching'""", (run['job']['key'], run['tag'])).rowcount:
                    raise ValueError('lost queue ownership')
            old = run['revision']
            run['revision'] += 1
            if not db.execute('''UPDATE handoffs SET revision=?, data=?
                    WHERE tag=? AND revision=? AND active=1''',
                    (run['revision'], json.dumps(run), run['tag'], old)).rowcount:
                raise ValueError('concurrent collection; reread status')

    def start(self, mode, loop, issue):
        if mode not in SUCCESS or loop.root != self.root:
            raise ValueError('invalid task or workspace')
        if mode != 'resolve' or issue is not None:
            number(issue)
        if self.current():
            raise ValueError('workspace occupied; collect existing handoff first')
        bot = identify(self.call, self.name, self.root)
        pending = loop.scan()['pending']
        if issue is None:
            if not pending:
                return {'status': 'idle', 'retry_in_seconds': IDLE_SECONDS}
            row = pending[0]
            issue = row['issue']
        else:
            row = next((j for j in pending if j['issue'] == issue), None)
            if not row:
                raise ValueError('requested issue not pending')
        job = dict(issue=issue, key=row['key'], generation=row['generation'],
                   reverts=row['revertTimes'], owner=loop.owner)
        # The lane and the queue claim commit together, before any external action.
        with transaction(self.path) as db:
            db.execute('ATTACH DATABASE ? AS q', (str(loop.path),))
            tag = f'JNPM-{issue}-{uuid.uuid4().hex}'
            run = dict(tag=tag, mode=mode, job=job, workspace=str(self.root), bot=bot, name=self.name,
                       protocol=PROTOCOL, prompt=bootstrap(self.root, mode, tag), goal=handoff(self.root, job, mode, tag),
                       chat=None, message=None,
                       revision=0, status='reserved')
            if not db.execute("""UPDATE q.jobs SET state='dispatching',chat=? WHERE key=?
                     AND current=1 AND state='pending' AND chat IS NULL""",
                      (tag, job['key'])).rowcount:
                raise ValueError('ticket already claimed or withdrawn')
            db.execute('INSERT INTO handoffs VALUES(?,1,0,?)', (tag, json.dumps(run)))
        title = 'JNPM-' + tag[-12:]
        term = self.call('terminal', 'create', '--worktree', self.selector, '--title', title)['terminal']
        run.update(sender=term['handle'], incarnation=term['incarnationId'], title=title, status='dispatching')
        self.save(run)
        self.call('orchestration', 'send', '--from', run['sender'], '--to', 'bot:' + bot,
                  '--chat', 'new', '--type', 'handoff', '--subject', tag, '--body', run['prompt'])
        return self.collect(loop, expected_tag=tag, launch=True)

    def _session(self, run, limit):
        session = self.call('agent', 'read', PREFIX + run['chat'], '--limit', str(limit))
        if (session.get('orcaSessionId'), session.get('kind'), session.get('agent')) != (
                run['chat'], 'chat', 'claude'):
            raise ValueError('wrong agent session')
        return session

    def _launch_goal(self, run, loop):
        # Bind the stop condition to the verified thread before saving the exact input.
        # Older saved goals have no placeholder and must be sent verbatim.
        run['goal'] = run['goal'].replace(HANDOFF_REF, '--id ' + run['message'])
        # Persist the uncertain-send boundary before the only external mutation.
        run['status'] = 'sending_goal'
        self.save(run, bind_loop=loop)
        result = self.call('agent', 'send', PREFIX + run['chat'], run['goal'])
        receipt = result.get('receipt') or {}
        if (result.get('status') != 'accepted' or receipt.get('kind') != 'chat'
                or receipt.get('orcaSessionId') != run['chat'] or not receipt.get('requestId')
                or receipt.get('delivery') not in ('admitted_submitted', 'admitted_queued')):
            raise ValueError('unconfirmed Goal delivery; reconcile original Chat, never resend')
        run.update(goal_request=receipt['requestId'], status='running')
        self.save(run)

    def collect(self, loop=None, *, expected_tag=None, launch=False, termination_request=None):
        run = self.current()
        if expected_tag and (not run or run['tag'] != expected_tag):
            raise ValueError('another collector changed the lane')
        if not run:
            return {'status': 'idle'}
        if (run['workspace'] != str(self.root) or run['name'] != self.name or
                identify(self.call, self.name, self.root) != run['bot']):
            raise ValueError('workspace or Bot changed')
        job = run['job']
        if run.get('mode') not in SUCCESS or not job:
            raise ValueError('unsupported handoff mode; keep workspace occupied')
        if not loop or loop.owner != job['owner'] or loop.root != self.root:
            raise ValueError('JNPM account or workspace changed')
        if run.get('protocol') not in GOAL_PROTOCOLS or not run.get('goal'):
            raise ValueError('unsupported handoff; expected a supported native Goal')
        if not run.get('sender'):
            raise ValueError('terminal creation uncertain; manual reconciliation required')
        if run['status'] != 'closing':
            # Bind once. Long jobs can outlive the last 200 global messages.
            first = 'sequence' not in run
            if first:
                rows = self.call('orchestration', 'inbox', '--limit', '200', '--full')['messages']
                bind_handoff(rows, run)
            chats = self.call('bot', 'chats', '--bot', run['bot'], '--all')['chats']
            if not single([c for c in chats if c['id'] == run['chat'] and not c.get('home')
                           and not c.get('closed')], 'bot chat'):
                raise ValueError('cannot verify dedicated Bot chat')

            def inspect():
                rows = self.call('orchestration', 'inbox', '--terminal', run['sender'],
                                 '--limit', '200', '--full')['messages']
                return completion(rows, run)

            final = inspect()
            if first:
                if final:
                    raise ValueError('completion before Goal dispatch')
                if not launch:
                    raise ValueError('Goal not yet dispatched; use bot wait to continue the bound handoff')
                self._launch_goal(run, loop)
                return view(run)
            if run['status'] == 'sending_goal':
                # Lost response or crash. A matching user input proves delivery, never completion.
                session = self._session(run, 100)
                matches = [e for e in session.get('entries', []) if e.get('kind') == 'message'
                           and e.get('role') == 'user' and e.get('text') == run['goal']]
                if len(matches) != 1:
                    raise ValueError('Goal delivery uncertain; reconcile original Chat, never resend')
                run.update(status='running', goal_reconciled=True)
                self.save(run)
            if not final:
                return view(run)
            # done can arrive while the session's Goal Stop hook is still evaluating.
            if self._session(run, 1).get('state') != 'done':
                return view(run)
            if 'goal_request' in run:
                turn = self.call('agent', 'wait', run['goal_request'], '--timeout', '1')
                if (turn.get('requestId'), turn.get('orcaSessionId')) != (run['goal_request'], run['chat']):
                    raise ValueError('wrong Goal turn or Chat')
                if turn.get('status') == 'timed_out':
                    return view(run)
                outcome = (turn.get('status'), turn.get('turn'), turn.get('outcome'))
                if (outcome == ('done', 'own', 'failure') and termination_request and expected_tag
                        and run['mode'] == 'resolve' and final['result'] == 'unresolved'):
                    # A paused Goal may have failed before the owner explicitly ended the
                    # investigation in a later turn. Keep both request IDs for the audit.
                    ended = self.call('agent', 'wait', termination_request, '--timeout', '1')
                    if (ended.get('requestId'), ended.get('orcaSessionId'), ended.get('status'),
                            ended.get('turn'), ended.get('outcome')) != (
                            termination_request, run['chat'], 'done', 'own', 'success'):
                        raise ValueError('unverified termination turn; keep workspace occupied')
                    run['termination_request'] = termination_request
                elif outcome != ('done', 'own', 'success'):
                    raise ValueError('unverified Goal turn; keep workspace occupied')
            elif not run.get('goal_reconciled'):
                raise ValueError('missing Goal delivery')
            if inspect() != final:
                raise ValueError('activity during settlement')
            run.update(receipt=final, status='closing')
            self.save(run)
        terminals = self.call('terminal', 'list', '--worktree', self.selector)
        term = single([t for t in terminals['terminals'] if t['handle'] == run['sender']], 'reply terminal')
        if term:
            if (term['title'], term['incarnationId']) != (run['title'], run['incarnation']):
                raise ValueError('terminal identity changed')
            self.call('terminal', 'close', '--terminal', run['sender'])
        elif terminals.get('truncated') is not False:
            raise ValueError('cannot confirm reply terminal was closed')
        run['status'] = 'done'
        # Every new dispatch scans again. An inconclusive investigation must not
        # keep the workspace busy if the evidence service is still unavailable.
        if not (run['protocol'] == '2.4' and run['mode'] == 'resolve'
                and run['receipt']['result'] == 'unresolved'):
            loop.scan()
        with transaction(self.path) as db:
            db.execute('ATTACH DATABASE ? AS q', (str(loop.path),))
            if not db.execute("""UPDATE q.jobs SET state=CASE WHEN current THEN 'done' ELSE 'withdrawn' END,
                   report=? WHERE key=? AND chat=? AND state IN ('dispatching','running')""",
                   (json.dumps(view(run)), job['key'], run['tag'])).rowcount:
                raise ValueError('lost queue ownership')
            if not db.execute('UPDATE handoffs SET active=NULL,data=? WHERE active=1 AND tag=? AND revision=?',
                              (json.dumps(run), run['tag'], run['revision'])).rowcount:
                raise ValueError('lost slot')
        return view(run)


def view(run, *, active=False):
    receipt = None
    if not active and run['status'] == 'done':
        receipt = run['receipt']
    return dict(status='done' if receipt else 'running', bot=run['name'], chat=run['chat'], tag=run['tag'],
                issue=run['job']['issue'] if run['job'] else None, receipt=receipt)


def await_final(host, loop, result, timeout=None, notify=None):
    """Wait for completion only. An explicit process deadline never cancels a job."""
    deadline = None if timeout is None else time.monotonic() + number(timeout)
    seen = set()
    if result['status'] == 'running' and notify:
        notify(result)
    while result['status'] == 'running':
        current = host.current()
        if not current or current['tag'] != result['tag']:
            raise ValueError('another collector changed the lane')
        remaining = 20 if deadline is None else deadline - time.monotonic()
        if remaining <= 0:
            return dict(result, timed_out=True, occupied=True)
        mail = host.call('orchestration', 'check', '--terminal', current['sender'], '--peek', '--wait',
                         '--timeout-ms', str(max(1, int(min(20, remaining) * 1000))))['messages']
        # Peek leaves mail unread. Back off on repeated notifications.
        ids = {m['id'] for m in mail}
        if not ids:
            continue  # No new mail. Do not query Chat or Bot state while idle.
        if ids and ids <= seen:
            time.sleep(min(10, remaining))
        seen.update(ids)
        result = host.collect(loop, expected_tag=current['tag'])
    return result


@contextmanager
def dispatcher_lock(directory):
    """One local receiver, including while the queue is empty. Never lock the job databases."""
    with closing(sqlite3.connect(directory / 'dispatcher-lock.sqlite', timeout=0)) as lock:
        try:
            lock.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise ValueError('dispatcher already running; use bot status') from exc
        yield


def read_for_dispatch(argv, workspace, continuous, notify):
    # Only retry the read-only JNPM CLI. Never repeat an uncertain Orca send.
    while True:
        try:
            return readonly_call(argv, workspace=workspace)
        except (JNPMNetworkError, subprocess.TimeoutExpired):
            if not continuous:
                raise
            notify(dict(status='jnpm_unavailable', retry_in_seconds=IDLE_SECONDS))
            time.sleep(IDLE_SECONDS)


def resolve_continuously(host, loop, timeout, notify):
    """Resume a bound repair or claim the latest head. Only settlement permits another send."""
    run = host.current()
    if run and run['mode'] != 'resolve':
        raise ValueError('workspace occupied by another mode; use bot wait')
    while True:
        if run:
            result = host.collect(loop, expected_tag=run['tag'], launch=True)
            run = None
        else:
            result = host.start('resolve', loop, None)
        if result['status'] == 'idle':
            notify(result)
            time.sleep(IDLE_SECONDS)
            continue
        final = await_final(host, loop, result, timeout, notify)
        if final['status'] != 'done':
            return final
        notify(final)


def main(argv):
    parser = argparse.ArgumentParser(prog='dispatcher.py bot', allow_abbrev=False)
    parser.add_argument('action', choices=['check', *SUCCESS, 'collect', 'wait', 'status'])
    parser.add_argument('--timeout', type=int, help='optional wait in seconds, default unlimited')
    parser.add_argument('--bot', default=os.environ.get('JNPM_ORCA_BOT'))
    parser.add_argument('--issue', type=int, help='required for plan; omit for continuous resolve (5 min idle poll)')
    args = parser.parse_args(argv)
    if args.timeout is not None:
        number(args.timeout)
    if args.action == 'plan' and args.issue is None:
        parser.error('plan requires --issue')
    if args.issue is not None and (args.action not in SUCCESS or args.issue < 1):
        parser.error('only plan and resolve take a positive --issue')
    root = workspace()
    directory = Path.home() / '.unity-agent/jnpm-loop'
    exe = os.environ.get('ORCA_CLI_COMMAND') or shutil.which('orca-dev' if os.environ.get('ORCA_DEV_REPO_ROOT') else 'orca')
    if not exe:
        parser.error('Orca CLI not found')
    call = LocalCLI(exe)
    host = Host(directory, root, call, args.bot or BOT)
    run = host.current()
    if run and not args.bot and args.action in ('collect', 'check', 'wait'):
        host.name = run['name']
    if args.action == 'status':
        return host.status()
    if args.action == 'check':
        return dict(status='ready', bot=identify(call, host.name, root), name=host.name, workspace=str(root))
    def notify(result):
        import sys
        print(json.dumps(result, ensure_ascii=False), file=sys.stderr, flush=True)

    with dispatcher_lock(directory):
        run = host.current()
        continuous = args.action == 'resolve' and args.issue is None
        recovering = args.action in ('collect', 'wait')
        if recovering and not run:
            return {'status': 'idle'}
        if run and not (recovering or continuous):
            raise ValueError('workspace occupied; use bot wait to continue collecting')
        loop = Loop(directory, root, lambda argv: read_for_dispatch(argv, root, continuous, notify))
        if continuous:
            return resolve_continuously(host, loop, args.timeout, notify)
        if recovering:
            result = host.collect(loop, expected_tag=run['tag'], launch=args.action == 'wait')
            if args.action == 'collect':
                return result
        else:
            result = host.start(args.action, loop, args.issue)
        return await_final(host, loop, result, args.timeout, notify)
