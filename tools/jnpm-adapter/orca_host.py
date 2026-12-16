"""Single local Orca Claude Bot. One existing workspace, one open handoff, no implicit retries."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

from adapter import number, transaction
from claude import Loop, workspace
from preview import JNPM_CLI, readonly_call

ROOT = Path(__file__).resolve().parents[2]
RULES = Path(__file__).resolve().parent / 'protocol/orca-host.md'
PREFIX = 'orca_session_id:'
BOT = 'Unity工程协调官'
PROTOCOL = '2.2'
RESULTS = {'investigated', 'planned', 'verified', 'rejected', 'cancelled', 'unresolved'}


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
    return (f'JNPM V{PROTOCOL} [{mode}] {marker}。此交接只建立独立 Chat 和回执通道。'
            f'唯一工作区 {root.as_posix()}，协议 {RULES.as_posix()}。'
            '当前不执行任务，不调用工具，不回执，只输出 NO_REPLY 并结束本轮。'
            '任务和授权范围由本 Chat 随后的同标记原生目标指定。')


def handoff(root, job, mode, marker):
    if mode == 'demo':
        goal = ('隔离演练 DEMO。仅用虚构题面：分页每页10项，20项按整除加一算成3页。'
                '用原生子代理核算并独立复核；展示方案，等待真人批准，批准后仅返回正确页数。'
                '不得访问真实工单和项目，不改文件，不执行修复。')
    else:
        goals = {
            'once': '只读调查本单根因，交付可核实的因果依据、反证及未确认项，不申请实施。',
            'plan': ('只读方案验证。独立查证关联文档、本地 Git 历史和目标版本覆盖，对方案做独立复核。'
                     '在本 Chat 用 AskUserQuestion 请求真人确认方案，明确仅确认方案、不授权实施。'
                     '确认后仅交付 planned，拒绝则 rejected。全程禁止修改工程、构建、复现、回写、外发。'),
            'resolve': ('修复测试。允许本单调查、读取构建日志、下载同版辅助文件和包体、解压、安装、启动、复现及测试，'
                        '允许不改动工程文件的本地构建，在工程外独立临时目录保存产物，复用已有证据，无需逐步询问。'
                        '修改工程前先独立评审方案，在本 Chat 取得本版真人批准。'
                        '提交或推送、发布或部署、关闭工单各需单独明确批准，禁止自动执行。'),
        }
        goal = (f"仅处理 T3 JNPM #{job['issue']} 第 {job['generation']} 轮，项目5029、类型19、待修复14、"
                f"指派人ID {job['owner']}、退回 {job['reverts']} 次。" + goals[mode]
                + f' JNPM 只读查询统一使用 "{sys.executable}" -B -X utf8 "{JNPM_CLI}" call，'
                + f'按 "{(JNPM_CLI.parents[1] / "SKILL.md").as_posix()}" 核对字段和评论，不预读项目同类技能。'
                  '按问题自主选择工具和专业技能，区分现场事实、推断与未验证项。')
    if job and job.get('from_investigation'):
        goal += (f' 从第 {job["from_investigation"]} 轮已完成的只读调查转入修复测试。'
                 '复用可核验的原件，核对事故版本和当前基线。原调查不构成实施批准。')
    return (f'/goal JNPM V{PROTOCOL} [{mode}] {goal} 唯一工作区 {root.as_posix()}，禁止新检出或切换分支。'
            f'遵守 {RULES.as_posix()}。本单的调查、审批和验收限本 Chat。'
            f'所有工作结束并展示中文报告后，仅向原 handoff 回复一次 done，前缀为 {marker}。'
            '目标在按协议交付或明确终止并发出该回执后完成。等待真人批准时停在原生问答。'
            '已发出回执即停止，禁止重发或继续操作工程。')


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
    legacy = 'protocol' not in run
    if not legacy and run['protocol'] != PROTOCOL:
        raise ValueError('unknown handoff protocol')
    final = None
    history = []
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
        if legacy:
            history.append(dict(data, message_id=msg['id']))
        if state in ('needs_input', 'needs_approval', 'blocked'):
            if final:
                raise ValueError('activity after final receipt')
            continue  # Historical messages never change scheduling or authorize work.
        if legacy:
            if (state not in RESULTS - {'unresolved'} or data.get('children_complete') is not True
                    or not re.fullmatch(r'v[1-9]\d*', data.get('version', ''))):
                raise ValueError('invalid legacy completion')
            result = state
        else:
            if state != 'done' or set(data) != {'status', 'result', 'summary'}:
                raise ValueError('invalid completion envelope')
            result = data['result']
        expected = {'once': 'investigated', 'plan': 'planned', 'resolve': 'verified', 'demo': 'verified'}
        if result not in {expected[run['mode']], 'rejected', 'cancelled', 'unresolved'}:
            raise ValueError('receipt exceeds or misses goal')
        if not isinstance(data.get('summary'), str) or not data['summary'].strip():
            raise ValueError('missing completion summary')
        receipt = dict(status='done', result=result, summary=data['summary'], message_id=msg['id'])
        if final and receipt != final:
            raise ValueError('conflicting completion receipts')
        final = receipt
    if legacy:
        if history[:len(run['progress'])] != run['progress']:
            raise ValueError('earlier receipt missing or changed')
        run['progress'] = history
    return final


def legacy_report(session, run):
    """Accept only a matching assistant message, not tool output, a question or Bot silence."""
    messages = [entry for entry in session.get('entries', [])
                if entry.get('kind') == 'message' and entry.get('role') in ('assistant', 'user')]
    if not messages or messages[-1]['role'] != 'assistant':
        return None
    text = messages[-1].get('text', '').strip()
    final = run['progress'][-1]
    ticket = f"#{run['job']['issue']}" if run['job'] else 'DEMO'
    if (not text or 'NO_REPLY' in text or not re.search(re.escape(ticket) + r'(?!\d)', text) or
            not re.search(r'(?<![a-zA-Z0-9])' + re.escape(final['version']) + r'(?![a-zA-Z0-9])', text) or
            final['summary'].strip() not in text or not all(label in text for label in ('结论', '证据', '下一步'))):
        return None
    return text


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

    def _promote(self, db, loop, bot, issue, generation, revision):
        # Only promote the exact, settled read-only attempt from the latest scan.
        old = db.execute("""SELECT j.*, h.data FROM q.jobs j JOIN main.handoffs h ON h.tag=j.chat
            JOIN q.scan s ON s.owner=? AND s.revision=?
            WHERE j.issue=? AND j.generation=? AND j.current=1 AND j.state='done'
            AND h.active IS NULL""", (loop.owner, revision, issue, generation)).fetchone()
        if not old:
            raise ValueError('no current completed investigation for this issue and generation')
        archived = json.loads(old['data'])
        expected = dict(issue=issue, key=old['key'], generation=generation, reverts=old['reverts'], owner=loop.owner)
        saved = json.loads(old['report'])
        if 'protocol' in archived:
            valid = (archived['status'] == 'done' and archived['receipt']['result'] == 'investigated'
                     and view(archived) == saved)
        else:
            # V2.1 archives stored the old public status and the complete assistant report.
            valid = (archived['status'] == 'investigated' and archived.get('report')
                     and legacy_view(archived) == saved)
        if (archived['mode'] != 'once' or not valid
                or archived['bot'] != bot or archived['workspace'] != str(self.root)
                or archived['job'] != expected or archived['tag'] != old['chat']):
            raise ValueError('expected a matching archived investigation in this workspace')
        job = dict(expected, generation=generation + 1, key=uuid.uuid4().hex, from_investigation=generation)
        db.execute('UPDATE q.jobs SET current=0 WHERE id=?', (old['id'],))
        db.execute("""INSERT INTO q.jobs(issue,reverts,generation,priority,key,state)
                      VALUES(?,?,?,?,?,'pending')""",
                   (issue, old['reverts'], job['generation'], old['priority'], job['key']))
        return job

    def start(self, mode, loop=None, issue=None, key=None, *, from_investigation=None):
        if self.current():
            raise ValueError('workspace occupied; collect existing handoff first')
        if from_investigation is not None:
            number(from_investigation)
            number(issue)
            if mode != 'resolve' or key is not None:
                raise ValueError('investigation promotion requires resolve and an explicit issue')
        bot = identify(self.call, self.name, self.root)
        job = None
        if mode != 'demo':
            if mode not in ('once', 'plan', 'resolve') or loop.root != self.root:
                raise ValueError('invalid task or workspace')
            snapshot = loop.scan()
        if mode != 'demo' and from_investigation is None:
            jobs = snapshot['pending']
            job = next((j for j in jobs if issue is None or j['issue'] == issue), None)
            if not job:
                if issue is not None:
                    raise ValueError('requested issue not pending')
                return {'status': 'empty'}
            if key and job['key'] != key:
                raise ValueError('job generation changed')
            job = dict(issue=job['issue'], key=job['key'], generation=job['generation'],
                       reverts=job['revertTimes'], owner=loop.owner)
        # The lane and the regular queue claim commit together, before any external action.
        with transaction(self.path) as db:
            if mode != 'demo':
                db.execute('ATTACH DATABASE ? AS q', (str(loop.path),))
                if db.execute("SELECT 1 FROM q.sqlite_master WHERE name='loop_batches'").fetchone() and db.execute(
                        'SELECT 1 FROM q.loop_batches WHERE finished=0').fetchone():
                    raise ValueError('old batch owns workspace')
                if from_investigation is not None:
                    job = self._promote(db, loop, bot, issue, from_investigation, snapshot['revision'])
            tag = 'JNPM-' + (str(job['issue']) if job else 'DEMO') + '-' + uuid.uuid4().hex
            run = dict(tag=tag, mode=mode, job=job, workspace=str(self.root), bot=bot, name=self.name,
                       protocol=PROTOCOL, prompt=bootstrap(self.root, mode, tag), goal=handoff(self.root, job, mode, tag),
                       chat=None, message=None,
                       revision=0, status='reserved')
            if job:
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
        # Persist the uncertain-send boundary before the only external mutation.
        run['status'] = 'sending_goal'
        self.save(run, bind_loop=loop if run['job'] else None)
        result = self.call('agent', 'send', PREFIX + run['chat'], run['goal'])
        receipt = result.get('receipt') or {}
        if (result.get('status') != 'accepted' or receipt.get('kind') != 'chat'
                or receipt.get('orcaSessionId') != run['chat'] or not receipt.get('requestId')
                or receipt.get('delivery') not in ('admitted_submitted', 'admitted_queued')):
            raise ValueError('unconfirmed Goal delivery; reconcile original Chat, never resend')
        run.update(goal_request=receipt['requestId'], status='running')
        self.save(run)

    def collect(self, loop=None, *, expected_tag=None, launch=False):
        run = self.current()
        if expected_tag and (not run or run['tag'] != expected_tag):
            raise ValueError('another collector changed the lane')
        if not run:
            return {'status': 'idle'}
        if (run['workspace'] != str(self.root) or run['name'] != self.name or
                identify(self.call, self.name, self.root) != run['bot']):
            raise ValueError('workspace or Bot changed')
        job = run['job']
        if job and (not loop or loop.owner != job['owner'] or loop.root != self.root):
            raise ValueError('JNPM account or workspace changed')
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

            previous = len(run.get('progress', []))
            final = inspect()
            # V2.1 and already-dispatched V2.2 mail have no Goal field.
            native = run.get('protocol') == PROTOCOL and 'goal' in run
            if native and first:
                if final:
                    raise ValueError('completion before Goal dispatch')
                if not launch:
                    raise ValueError('Goal not yet dispatched; use bot wait to continue the bound handoff')
                self._launch_goal(run, loop)
                return view(run)
            if native and run['status'] == 'sending_goal':
                # Lost response or crash. A matching user input proves delivery, never completion.
                session = self._session(run, 100)
                matches = [e for e in session.get('entries', []) if e.get('kind') == 'message'
                           and e.get('role') == 'user' and e.get('text') == run['goal']]
                if len(matches) != 1:
                    raise ValueError('Goal delivery uncertain; reconcile original Chat, never resend')
                run.update(status='running', goal_reconciled=True)
                self.save(run)
            run['status'] = 'running'
            if first or len(run.get('progress', [])) != previous:
                self.save(run, bind_loop=loop if first and job else None)
            if not final:
                return view(run)
            if native:
                # done can arrive while the session's Goal Stop hook is still evaluating.
                if self._session(run, 1).get('state') != 'done':
                    return view(run)
                if 'goal_request' in run:
                    turn = self.call('agent', 'wait', run['goal_request'], '--timeout', '1')
                    if (turn.get('requestId'), turn.get('orcaSessionId')) != (run['goal_request'], run['chat']):
                        raise ValueError('wrong Goal turn or Chat')
                    if turn.get('status') == 'timed_out':
                        return view(run)
                    if (turn.get('status'), turn.get('turn'), turn.get('outcome')) != ('done', 'own', 'success'):
                        raise ValueError('unverified Goal turn; keep workspace occupied')
                elif not run.get('goal_reconciled'):
                    raise ValueError('missing Goal delivery')
            if 'protocol' not in run:
                # Old Bots sent the machine receipt BEFORE the human report.
                session = self.call('agent', 'read', PREFIX + run['chat'], '--limit', '30')
                if (session['orcaSessionId'] != run['chat'] or session['agent'] != 'claude'
                        or session['kind'] != 'chat'):
                    raise ValueError('wrong agent session')
                report = legacy_report(session, run)
                if session.get('state') != 'done' or not report:
                    return view(run)
                run['report'] = report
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
        if 'protocol' not in run:
            # Includes interrupted V2.1 settlements already checkpointed as closing.
            run['status'] = run['progress'][-1]['status']
        else:
            run['status'] = 'done'
        if job:
            loop.scan()
        with transaction(self.path) as db:
            if job:
                db.execute('ATTACH DATABASE ? AS q', (str(loop.path),))
                if not db.execute("""UPDATE q.jobs SET state=CASE WHEN current THEN 'done' ELSE 'withdrawn' END,
                       report=? WHERE key=? AND chat=? AND state IN ('dispatching','running')""",
                       (json.dumps(view(run) if 'protocol' in run else legacy_view(run)), job['key'], run['tag'])).rowcount:
                    raise ValueError('lost queue ownership')
            if not db.execute('UPDATE handoffs SET active=NULL,data=? WHERE active=1 AND tag=? AND revision=?',
                              (json.dumps(run), run['tag'], run['revision'])).rowcount:
                raise ValueError('lost slot')
        return view(run)


def view(run, *, active=False):
    receipt = None
    if not active and run['status'] == 'done':
        receipt = run['receipt']
    elif not active and run['status'] in RESULTS:
        old = run['progress'][-1]
        receipt = dict(status='done', result=old['status'], summary=old['summary'], message_id=old['message_id'])
    return dict(status='done' if receipt else 'running', bot=run['name'], chat=run['chat'], tag=run['tag'],
                issue=run['job']['issue'] if run['job'] else None, receipt=receipt)


def legacy_view(run):
    return dict(status=run['status'], bot=run['name'], chat=run['chat'], tag=run['tag'],
                issue=run['job']['issue'] if run['job'] else None,
                receipt=run['progress'][-1] if run['progress'] else None, report=run.get('report'))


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
        # Legacy mail stays unread. Back off on repeated notifications.
        ids = {m['id'] for m in mail}
        if not ids and current.get('protocol') == PROTOCOL:
            continue  # No new mail. Do not query Chat or Bot state while idle.
        if ids and ids <= seen:
            time.sleep(min(10, remaining))
        seen.update(ids)
        result = host.collect(loop, expected_tag=current['tag'])
    return result


def serial(host, loop, limit, timeout, *, live=False, interval=300, notify=None):
    """Only settlement permits the next send. The ticket outcome belongs to the archive."""
    if timeout is not None:
        number(timeout)
    number(limit)
    number(interval)
    jobs = [] if live else loop.scan()['pending'][:limit]
    results = []
    for i in range(limit if live else len(jobs)):
        if live:
            while not (pending := loop.scan()['pending']):
                time.sleep(interval)
            job = pending[0]
        else:
            job = jobs[i]
        started = host.start('once', loop, job['issue'], job['key'])
        result = await_final(host, loop, started, timeout, notify)
        results.append(result)
        if result['status'] != 'done':
            return dict(status=result['status'], items=results, timed_out=result.get('timed_out', False))
    return dict(status='finished', items=results)


def main(argv):
    parser = argparse.ArgumentParser(prog='dispatcher.py bot', allow_abbrev=False)
    parser.add_argument('action', choices=['check', 'demo', 'once', 'run', 'serve', 'plan', 'resolve', 'collect', 'wait', 'status'])
    parser.add_argument('--limit', type=int)
    parser.add_argument('--interval', type=int, default=300)
    parser.add_argument('--timeout', type=int, help='optional per-job wait in seconds, default unlimited')
    parser.add_argument('--bot', default=os.environ.get('JNPM_ORCA_BOT'))
    parser.add_argument('--issue', type=int)
    parser.add_argument('--bugfix-from-investigation', type=int, metavar='GENERATION',
                        help='resolve only: start a Bugfix round after this completed read-only generation')
    args = parser.parse_args(argv)
    if args.bugfix_from_investigation is not None and (
            args.action != 'resolve' or args.bugfix_from_investigation < 1):
        parser.error('--bugfix-from-investigation requires resolve and a positive generation')
    if (args.action in ('run', 'serve')) != (args.limit is not None):
        parser.error('run and serve require --limit')
    if args.timeout is not None:
        number(args.timeout)
    if args.issue is not None:
        number(args.issue)
        if args.action not in ('once', 'plan', 'resolve'):
            parser.error('only once, plan and resolve take --issue')
    if args.action in ('plan', 'resolve') and args.issue is None:
        parser.error('plan and resolve require --issue')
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

    recovering = args.action in ('collect', 'wait')
    if recovering and not run:
        return {'status': 'idle'}
    if not recovering and run:
        raise ValueError('workspace occupied; use bot wait to continue collecting')
    loop = None
    if args.action != 'demo' and not (recovering and not run['job']):
        loop = Loop(directory, root, lambda argv: readonly_call(argv, workspace=root))
    if args.action in ('run', 'serve'):
        return serial(host, loop, args.limit, args.timeout, live=args.action == 'serve',
                      interval=args.interval, notify=notify)
    if recovering:
        result = host.collect(loop, expected_tag=run['tag'], launch=args.action == 'wait')
        if args.action == 'collect':
            return result
    else:
        result = host.start(args.action, loop, args.issue, from_investigation=args.bugfix_from_investigation)
    return await_final(host, loop, result, args.timeout, notify)
