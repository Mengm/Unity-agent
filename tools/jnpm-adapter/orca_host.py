"""Single local Orca Claude Bot. One existing workspace, one open handoff, no implicit retries."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import time
import uuid

from adapter import number, transaction
from claude import Loop, workspace
from orca_sim import LocalCLI, Mailbox
from preview import readonly_call
from receipts import PREFIX, single, unique_object

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / '.agents/skills/unity-squad/references/orca-host.md'
BOT = 'Unity工程协调官'
DONE = {'investigated', 'planned', 'verified', 'rejected', 'cancelled'}
PAUSED = {'needs_input', 'needs_approval', 'blocked'}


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


def handoff(root, job, mode, marker):
    if mode == 'demo':
        goal = ('隔离演练 DEMO。仅用虚构题面：分页每页10项，20项按整除加一算成3页。'
                '用原生子代理核算并独立复核；展示方案，等待真人批准，批准后仅返回正确页数。'
                '不得访问真实工单和项目，不改文件，不执行修复。')
    else:
        goals = {
            'once': '仅只读调查，不申请实施。',
            'plan': ('只读方案验证。独立查证关联文档、本地 Git 历史和目标版本覆盖，原生专家和独立评审核实方案。'
                     '在本 Chat 用 AskUserQuestion 请求真人确认方案，明确仅确认方案、不授权实施。'
                     '确认后仅交付 planned，拒绝则 rejected。全程禁止修改工程、构建、复现、回写、外发。'),
            'resolve': '先只读调查并独立评审方案，在原聊天等待真人批准；批准前禁止任何工程写入。',
        }
        goal = (f"仅处理 T3 JNPM #{job['issue']} 第 {job['generation']} 轮，项目5029、类型19、待修复14、"
                f"指派人ID {job['owner']}、退回 {job['reverts']} 次。" + goals[mode])
    return (f'{goal} 唯一工作区 {root.as_posix()}，禁止新检出或切换分支。'
            f'先读并严格遵守 {RULES.as_posix()}。本 Chat 是唯一协调者，只用 Claude Code 原生子代理。'
            f'不得转派 Bot 或 Worker。向原 handoff 发送机器回执，前缀为 {marker}。'
            '发送终态回执后必须另用本 Chat 最终正文给真人展示中文报告（含原样 summary），禁止 NO_REPLY。')


def parse_progress(rows, run):
    sender = run['sender']
    root = single([m for m in rows if m['from_handle'] == sender and m['type'] == 'handoff'], 'original handoff')
    if not root:
        raise ValueError('handoff missing; reconcile original sender, never resend')
    target = root['to_handle']
    if (root['subject'] != run['tag'] or root['body'] != run['prompt'] or not target.startswith(PREFIX)
            or not target[len(PREFIX):] or (run['chat'] and target != PREFIX + run['chat'])
            or (run['message'] and root['id'] != run['message'])):
        raise ValueError('wrong handoff, chat or message')
    progress = []
    version = 0
    for msg in sorted(rows, key=lambda m: m['sequence']):
        if msg['sequence'] <= root['sequence'] or msg.get('thread_id') != root['id']:
            continue
        if msg['from_handle'] != target or msg.get('to_handle') != sender or msg['type'] != 'status':
            raise ValueError('unexpected thread participant')
        prefix, _, body = msg['body'].strip().partition(' ')
        if prefix != run['tag']:
            continue
        if progress and progress[-1]['status'] in DONE:
            raise ValueError('activity after final receipt')
        data = json.loads(body, object_pairs_hook=unique_object)
        if not isinstance(data, dict):
            raise ValueError('expected a receipt object')
        state = data.get('status')
        if state not in PAUSED | DONE or not re.fullmatch(r'v[1-9]\d*', data.get('version', '')):
            raise ValueError('invalid receipt state or version')
        fields = ['summary']
        if state in DONE and data.get('children_complete') is not True:
            raise ValueError('unsettled child tasks')
        target_state = {'once': 'investigated', 'plan': 'planned', 'demo': 'verified', 'resolve': 'verified'}[run['mode']]
        if ((state in ('verified', 'planned', 'investigated') and state != target_state) or
                (run['mode'] == 'once' and state in ('needs_approval', 'rejected'))):
            raise ValueError('receipt exceeds or misses goal')
        if state == 'needs_approval':
            fields.append('plan')
            if int(data['version'][1:]) <= version:
                raise ValueError('revised plan must have a fresh version')
            version = int(data['version'][1:])
        if state in ('verified', 'planned', 'rejected'):
            if (not progress or progress[-1]['status'] != 'needs_approval' or
                    progress[-1]['version'] != data['version']):
                raise ValueError('missing matching plan')
            fields.append('decision_ref')
        if state == 'verified':
            fields.extend(('candidate', 'review', 'tests'))
            if run['mode'] == 'demo' and data.get('candidate') != '2':
                raise ValueError('wrong demo result')
        if run['mode'] == 'demo' and state in ('needs_approval', 'verified'):
            agents = data.get('agents')
            if (not isinstance(agents, list) or len(agents) != 2 or
                    not all(isinstance(a, str) and a.strip() for a in agents) or agents[0] == agents[1]):
                raise ValueError('missing native agent references')
        if not all(isinstance(data.get(k), str) and data[k].strip() for k in fields):
            raise ValueError('incomplete receipt')
        progress.append(dict(data, message_id=msg['id']))
    if progress[:len(run['progress'])] != run['progress']:
        raise ValueError('earlier receipt missing or changed')
    return target[len(PREFIX):], root['id'], progress


def visible_report(session, run):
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


def paused_job(loop, issue, attempt):
    # An explicit, one-way handoff, not a new generation or a second active main session.
    from sessions import latest, workspace_id
    with transaction(loop.path) as db:
        row = db.execute("SELECT * FROM jobs WHERE issue=? AND current=1 AND state='pending'", (issue,)).fetchone()
        if not row or not row['chat']:
            raise ValueError('no current paused session')
        prior = latest(db, row['key'])
        if (not prior or prior['id'] != attempt or prior['status'] != 'needs_input' or not prior['finished']
                or prior['session'] != row['chat'] or json.loads(prior['workspace']) != workspace_id(loop)):
            raise ValueError('expected the latest settled needs_input attempt in this workspace')
        return dict(issue=issue, key=row['key'], generation=row['generation'], revertTimes=row['reverts'],
                    source_session=row['chat'], source_attempt=attempt)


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
            row = db.execute('SELECT active,data FROM handoffs ORDER BY rowid DESC LIMIT 1').fetchone()
            if not row:
                return {'status': 'idle'}
            return dict(view(json.loads(row['data'])), occupied=bool(row['active']))

    def save(self, run):
        with transaction(self.path) as db:
            old = run['revision']
            run['revision'] += 1
            if not db.execute('''UPDATE handoffs SET revision=?, data=?
                    WHERE tag=? AND revision=? AND active=1''',
                    (run['revision'], json.dumps(run), run['tag'], old)).rowcount:
                raise ValueError('concurrent collection; reread status')

    def start(self, mode, loop=None, issue=None, key=None, *, from_attempt=None):
        if self.current():
            raise ValueError('workspace occupied; collect existing handoff first')
        bot = identify(self.call, self.name, self.root)
        job = None
        if from_attempt and (mode != 'plan' or not issue):
            raise ValueError('only an explicit read-only plan may take over a paused investigation')
        if mode != 'demo':
            if mode not in ('once', 'plan', 'resolve') or loop.root != self.root:
                raise ValueError('invalid task or workspace')
            jobs = loop.scan()['pending']
            job = (paused_job(loop, issue, from_attempt) if from_attempt else
                   next((j for j in jobs if issue is None or j['issue'] == issue), None))
            if not job:
                if issue is not None:
                    raise ValueError('requested issue not pending')
                return {'status': 'empty'}
            if key and job['key'] != key:
                raise ValueError('job generation changed')
            job = dict(issue=job['issue'], key=job['key'], generation=job['generation'],
                       reverts=job['revertTimes'], owner=loop.owner, source_session=job.get('source_session'),
                       source_attempt=from_attempt)
        tag = 'JNPM-' + (str(job['issue']) if job else 'DEMO') + '-' + uuid.uuid4().hex
        run = dict(tag=tag, mode=mode, job=job, workspace=str(self.root), bot=bot, name=self.name,
                   prompt=handoff(self.root, job, mode, tag), progress=[], chat=None, message=None,
                   revision=0, status='reserved')
        # The lane and the regular queue claim commit together, before any external action.
        with transaction(self.path) as db:
            if job:
                db.execute('ATTACH DATABASE ? AS q', (str(loop.path),))
                if db.execute("SELECT 1 FROM q.sqlite_master WHERE name='loop_batches'").fetchone() and db.execute(
                        'SELECT 1 FROM q.loop_batches WHERE finished=0').fetchone():
                    raise ValueError('old batch owns workspace')
                if from_attempt:
                    if not db.execute("""UPDATE q.squad_attempts SET status='transferred' WHERE id=? AND task=?
                          AND session=? AND status='needs_input' AND finished IS NOT NULL AND rowid=(
                          SELECT max(rowid) FROM q.squad_attempts WHERE task=?)""",
                          (from_attempt, job['key'], job['source_session'], job['key'])).rowcount:
                        raise ValueError('stale handoff; original session changed')
                if not db.execute("""UPDATE q.jobs SET state='dispatching',chat=? WHERE key=?
                         AND current=1 AND state='pending' AND chat IS ?""",
                         (tag, job['key'], job['source_session'])).rowcount:
                    raise ValueError('ticket already claimed or withdrawn')
            db.execute('INSERT INTO handoffs VALUES(?,1,0,?)', (tag, json.dumps(run)))
        title = 'JNPM-' + tag[-12:]
        term = self.call('terminal', 'create', '--worktree', self.selector, '--title', title)['terminal']
        run.update(sender=term['handle'], incarnation=term['incarnationId'], title=title, status='dispatching')
        self.save(run)
        self.call('orchestration', 'send', '--from', run['sender'], '--to', 'bot:' + bot,
                  '--chat', 'new', '--type', 'handoff', '--subject', tag, '--body', run['prompt'])
        return self.collect(loop)

    def collect(self, loop=None, *, expected_tag=None, resume_wait=False):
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
            def inspect():
                # --terminal lists incoming mail only. The original handoff is outbound.
                rows = self.call('orchestration', 'inbox', '--limit', '200', '--full')['messages']
                return parse_progress([m for m in rows if run['sender'] in
                                       (m.get('from_handle'), m.get('to_handle'))], run)
            chat, message, progress = inspect()
            chats = self.call('bot', 'chats', '--bot', run['bot'], '--all')['chats']
            if not single([c for c in chats if c['id'] == chat and not c.get('home') and not c.get('closed')], 'bot chat'):
                raise ValueError('cannot verify dedicated Bot chat')
            # Explicitly resuming collection after a block waits for a *new* receipt.
            # An idle chat between native subagent turns is not another block.
            if resume_wait and run['progress'] and run['progress'][-1]['status'] == 'blocked':
                run['resumed_block'] = run['progress'][-1]['message_id']
            run.update(chat=chat, message=message, progress=progress, status='running')
            state = progress[-1]['status'] if progress else 'running'
            session = self.call('agent', 'read', PREFIX + chat, '--limit', '30')
            if session['orcaSessionId'] != chat or session['agent'] != 'claude' or session['kind'] != 'chat':
                raise ValueError('wrong agent session')
            if any(e.get('kind') == 'approval' and e.get('pending') is True for e in session.get('entries', [])):
                # Tool permissions never imply consent to an engineering plan.
                run['status'] = 'needs_tool_permission'
                self.save(run)
                return view(run)
            if state not in DONE:
                # A fresh turn in the same chat can be working through a previous block.
                # Keep the old receipt as evidence without exiting the collector again.
                if state == 'blocked' and progress[-1]['message_id'] == run.get('resumed_block'):
                    run['status'] = 'awaiting_update'
                else:
                    run['status'] = 'running' if state == 'blocked' and session.get('state') == 'working' else state
                self.save(run)
                return view(run)
            if session.get('state') != 'done' or any(
                    e.get('kind') == 'question' and e.get('pending') for e in session.get('entries', [])):
                self.save(run)
                return view(run)
            report = visible_report(session, run)
            if not report:
                run['status'] = 'needs_report'
                self.save(run)
                return view(run)
            run['report'] = report
            if inspect() != (chat, message, progress):
                raise ValueError('activity during settlement')
            run['status'] = 'closing'
            self.save(run)
        terminals = self.call('terminal', 'list', '--worktree', self.selector)
        term = single([t for t in terminals['terminals'] if t['handle'] == run['sender']], 'reply terminal')
        if term:
            if (term['title'], term['incarnationId']) != (run['title'], run['incarnation']):
                raise ValueError('terminal identity changed')
            self.call('terminal', 'close', '--terminal', run['sender'])
        elif terminals.get('truncated') is not False:
            raise ValueError('cannot confirm reply terminal was closed')
        run['status'] = run['progress'][-1]['status']
        if job:
            loop.scan()
        with transaction(self.path) as db:
            if job:
                db.execute('ATTACH DATABASE ? AS q', (str(loop.path),))
                if not db.execute("""UPDATE q.jobs SET state=CASE WHEN current THEN 'done' ELSE 'withdrawn' END,
                       report=? WHERE key=? AND chat=? AND state='dispatching'""",
                       (json.dumps(view(run)), job['key'], run['tag'])).rowcount:
                    raise ValueError('lost queue ownership')
            if not db.execute('UPDATE handoffs SET active=NULL,data=? WHERE active=1 AND tag=? AND revision=?',
                              (json.dumps(run), run['tag'], run['revision'])).rowcount:
                raise ValueError('lost slot')
        return view(run)


def view(run):
    return dict(status=run['status'], bot=run['name'], chat=run['chat'], tag=run['tag'],
                issue=run['job']['issue'] if run['job'] else None,
                receipt=run['progress'][-1] if run['progress'] else None, report=run.get('report'))


def await_final(host, loop, result, timeout, notify=None):
    """Wait on the dedicated reply address, never ACK or send anything during recovery."""
    deadline = time.monotonic() + number(timeout)
    seen = set()
    previous = None
    while result['status'] in ('running', 'awaiting_update', 'needs_tool_permission', 'needs_approval', 'needs_input', 'needs_report'):
        current = host.current()
        if not current or current['tag'] != result['tag']:
            raise ValueError('another collector changed the lane')
        change = result['status'], (result['receipt'] or {}).get('message_id')
        if change != previous and notify:
            notify(result)
        previous = change
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return dict(result, timed_out=True, occupied=True)
        mail = Mailbox(host.call, current['sender']).wait(min(20, remaining))
        # Peek leaves earlier approval replies unread. Avoid spinning on those while the owner decides.
        ids = {m['id'] for m in mail}
        if ids and not ids - seen:
            time.sleep(min(2 if result['status'] == 'running' else 12, remaining))
        seen.update(ids)
        result = host.collect(loop, expected_tag=current['tag'])
    return result


def serial(host, loop, limit, timeout, *, live=False, interval=300, notify=None):
    """Only a settled investigation permits the next send. A live run never drains beyond its budget."""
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
        if result['status'] != 'investigated':
            return dict(status=result['status'], items=results, timed_out=result.get('timed_out', False))
    return dict(status='finished', items=results)


def main(argv):
    parser = argparse.ArgumentParser(prog='dispatcher.py bot', allow_abbrev=False)
    parser.add_argument('action', choices=['check', 'demo', 'once', 'run', 'serve', 'plan', 'resolve', 'collect', 'wait', 'status'])
    parser.add_argument('--limit', type=int)
    parser.add_argument('--interval', type=int, default=300)
    parser.add_argument('--from-attempt', type=uuid.UUID, help='explicitly transfer a paused needs_input task to read-only plan')
    parser.add_argument('--timeout', type=int, default=1800)
    parser.add_argument('--bot', default=os.environ.get('JNPM_ORCA_BOT'))
    parser.add_argument('--issue', type=int)
    args = parser.parse_args(argv)
    if (args.action in ('run', 'serve')) != (args.limit is not None):
        parser.error('run and serve require --limit')
    if args.from_attempt and args.action != 'plan':
        parser.error('--from-attempt is only for plan')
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
        result = host.collect(loop, expected_tag=run['tag'], resume_wait=args.action == 'wait')
        if args.action == 'collect':
            return result
    else:
        result = host.start(args.action, loop, args.issue,
                            from_attempt=args.from_attempt.hex if args.from_attempt else None)
    return await_final(host, loop, result, args.timeout, notify)
