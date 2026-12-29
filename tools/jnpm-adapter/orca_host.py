"""Single local Orca Claude Bot. One existing workspace, one open handoff, no implicit resends."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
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
EXPERIMENT_POLICY = 'experiment-v1'
IDLE_SECONDS = 300
TURN_CHECK_SECONDS = 20
HANDOFF_REF = '--id {handoff_message_id}'
CHAT_REF = '--chat {chat_id}'
RECEIPT_CLI = Path(__file__).resolve().with_name('receipt.py')
# Bound older tasks retain their original Goal, approval scope and receipt format.
GOAL_PROTOCOLS = ('2.2', '2.3', PROTOCOL)
SUCCESS = {'plan': 'planned', 'resolve': 'verified'}
TERMINATIONS = {'rejected', 'cancelled', 'unresolved'}
RESULTS = set(SUCCESS.values()) | TERMINATIONS


class OrcaDisconnected(ConnectionError):
    """The local IPC request lost its transport. A write may already have happened."""


def connection_lost(message):
    text = message.casefold()
    return any(marker in text for marker in (
        'orca closed the connection', 'connection closed', 'connection reset',
        'connection refused', 'connection lost', 'socket hang up', 'broken pipe',
        'connection was closed', 'socket closed', 'socket disconnected', 'connection timed out',
        'econnreset', 'econnrefused', 'etimedout', 'epipe', 'unable to locate orca.exe',
        'could not connect to orca', 'cannot connect to orca', 'orca is not running',
        'timed out connecting', 'failed to connect to orca', 'connect enoent',
    ))


class LocalCLI:
    def __init__(self, exe):
        self.exe = exe

    def __call__(self, *args):
        operation = ' '.join(args[:2])
        try:
            result = subprocess.run([self.exe, *args, "--environment", "local", "--json"],
                                    capture_output=True, encoding="utf-8", timeout=40)
        except (subprocess.TimeoutExpired, ConnectionError, FileNotFoundError) as exc:
            # The executable can temporarily disappear during an Orca update.
            raise OrcaDisconnected(operation) from exc
        try:
            response = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            if (connection_lost(result.stderr or '') or connection_lost(result.stdout)
                    or (not result.stdout.strip() and not (result.stderr or '').strip())):
                raise OrcaDisconnected(operation) from exc
            raise RuntimeError(f'Orca {operation} returned invalid JSON') from exc
        if (args[:2] == ('agent', 'wait') and response.get('ok') is True
                and (result.returncode, (response.get('result') or {}).get('status')) in
                ((2, 'timed_out'), (1, 'unproven'))):
            return response['result']
        if result.returncode or response.get("ok") is not True:
            error = response.get('error') or {}
            message = error.get('message', 'failed') if isinstance(error, dict) else str(error)
            if connection_lost(str(error)) or connection_lost(result.stderr or ''):
                raise OrcaDisconnected(operation)
            raise RuntimeError(f"Orca {operation} request={response.get('id')} {message}")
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


def delivery_condition(marker):
    return (f'唯一结束条件：本单 done 已写入本机调度库，以下命令成功返回 receipt_id 即完成。'
            f'用 "{sys.executable}" -B -X utf8 "{RECEIPT_CLI.as_posix()}" --tag {marker} '
            f'{CHAT_REF} {HANDOFF_REF} --body-file <UTF-8文件> 。不依赖 Orca 消息，不调用 reply。')


def handoff(root, job, mode, marker):
    goals = {
        'plan': ('只读方案验证。核查文档、Git 历史和目标版本覆盖，独立复核后仅请真人确认方案。'
                 '禁止实施、构建、复现、回写和外发。'),
        'resolve': (f'按 {EXPERIMENT_POLICY} 调查，告知目标制定员将主动实验和证据纳入判据。'
                    '授权本单取证、读构建日志、下载同版辅助文件和包体、解压、安装、启动、复现、临时插桩、构建和测试。'
                    '静态分析后主动执行可区分假设的最小实验，整包受阻就试更小的对照。仅缺历史写入栈不能结束。'
                    '用基线实验或源码因果链确认当前可达路径的相关缺陷，能验证修正时直接修复，无须唯一还原历史事故，不等待真人审批。'
                    '独立评审和必测须通过同一候选。'
                    '授权在本单专用 Git 分支提交、推送并创建草稿 MR，核实目标和提交后以 verified 回传 mrs 链接。'
                    '实验后仍无可修复证据或确实受阻则 done / unresolved，不等补证。'
                    'verified 和 unresolved 的回执须附协议规定的 investigation，校验失败按提示补齐实际证据。'
                    '禁止合入、发布、部署、P4 提交和工单回写。'),
    }
    goal = (f"仅处理 T3 #{job['issue']} 第 {job['generation']} 轮，项目5029、类型19、待修复14、"
            f"指派人ID {job['owner']}、退回 {job['reverts']} 次。{goals[mode]}"
            f'用 "{sys.executable}" -B -X utf8 "{JNPM_CLI}" call 静默核单，'
            f'按 "{(JNPM_CLI.parents[1] / "SKILL.md").as_posix()}" 只读核对字段、正文和必要评论。')
    if mode == 'resolve' and job.get('previous_tag'):
        goal += (f"本轮是用户指定的重查。先只读核对相关仓库本地 codex/{job['issue']}-* 分支有无本单候选。"
                 '已有候选仅作证据，保留原分支，不直接推送。核实当前基线和实加载产物，优先验证上轮未覆盖的路径。')
    if mode == 'resolve' and job.get('dumps'):
        goal += ('本轮补查原始 Minidump。逐事件只读核对下列本机原件的 SHA256、客户端时间和异常线程，'
                 '用转储复核原结论，记录实际覆盖和缺口。不得删除或外发原件。'
                 + json.dumps(job['dumps'], ensure_ascii=False))
    missing = ('无有效提案时只读说明缺口并以 unresolved 结束。' if mode == 'resolve'
               else '无有效提案时保持只读，说明阻塞。')
    prompt = (f'/goal JNPM V{PROTOCOL} [{mode}] {delivery_condition(marker)}'
            f'执行要求：仅在本 Chat 处理，唯一工作区 {root.as_posix()}。先读并遵守 {RULES.as_posix()}。'
            f'{goal}第一句直接说准备查什么。'
            f'执行前须委托只读原生子代理 unity_goal_setter 拟定目标。不得代拟。{missing}'
            '核实后将 Task Goal v1 和判据（AC1 起）存入内部记录，按最新版逐项留证。'
            '按协议验收或明确终止后先给用户一次结论，'
            f'按协议保存一次本地回执，文件前缀为 {marker}。结果不明只用相同内容重试本地命令。')
    spec = dict(delivery='local', goal=prompt)
    if mode == 'resolve':
        spec['investigation_policy'] = EXPERIMENT_POLICY
    return spec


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


def validate_investigation(proof, result):
    """Enforce the evidence envelope, not the truth of the Bot's engineering claims."""
    formats = {
        'experiment': {'hypothesis', 'action', 'observation', 'control', 'evidence'},
        'blocked': {'attempt', 'blocker', 'fallback', 'evidence'},
        'excluded': {'reason', 'evidence'},
    }
    if not isinstance(proof, dict) or not isinstance(proof.get('kind'), str):
        raise ValueError('experiment-v1 requires investigation.kind and evidence; see orca-host.md')
    kind = proof['kind']
    if kind not in formats or (result == 'verified' and kind != 'experiment'):
        raise ValueError('expected experiment, blocked or excluded; verified requires experiment')
    fields = formats[kind] | {'kind'}
    if result == 'verified':
        fields.add('regression')
    if set(proof) != fields or any(not isinstance(v, str) or not v.strip() for v in proof.values()):
        raise ValueError(f'investigation.{kind} requires nonempty fields: {", ".join(sorted(fields))}')
    if kind == 'excluded' and proof['reason'] not in ('already_fixed', 'not_applicable', 'owner_stop'):
        raise ValueError('excluded requires already_fixed, not_applicable or owner_stop with evidence')


def validate_receipt(data, run):
    if not isinstance(data, dict):
        raise ValueError('expected a receipt object')
    result = data.get('result')
    if data.get('status') != 'done':
        raise ValueError('invalid completion envelope')
    if result not in (SUCCESS[run['mode']], *TERMINATIONS):
        raise ValueError('receipt exceeds or misses goal')
    needs_mrs = run['protocol'] == '2.4' and result == 'verified'
    fields = {'status', 'result', 'summary'}
    # Bind to the saved Goal. Never change the receipt contract of an in-flight repair.
    if run.get('investigation_policy') == EXPERIMENT_POLICY and result in ('verified', 'unresolved'):
        validate_investigation(data.get('investigation'), result)
        fields.add('investigation')
    if needs_mrs:
        fields.add('mrs')
    if set(data) != fields:
        raise ValueError('invalid completion envelope')
    if not isinstance(data.get('summary'), str) or not data['summary'].strip():
        raise ValueError('missing completion summary')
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
        validate_receipt(data, run)
        receipt = dict(data, message_id=msg['id'])
        if final and receipt != final:
            raise ValueError('conflicting completion receipts')
        final = receipt
    return final


def local_receipt(db, run):
    row = db.execute('SELECT * FROM receipts WHERE tag=?', (run['tag'],)).fetchone()
    if not row:
        return None
    if (row['chat'], row['message']) != (run['chat'], run['message']):
        raise ValueError('wrong local receipt binding')
    data = json.loads(row['payload'], object_pairs_hook=unique_object)
    validate_receipt(data, run)
    return dict(data, source='local', receipt_id=row['id'], recorded_at=row['created'])


def monitors_failure(run):
    return (run.get('delivery') == 'local' and run['mode'] == 'resolve'
            and run['protocol'] == '2.4' and run['status'] == 'running' and bool(run.get('goal_request')))


def failed_turn(turn):
    return (turn.get('status'), turn.get('turn'), turn.get('outcome')) == ('done', 'own', 'failure')


class Host:
    def __init__(self, directory, root, call, name=BOT):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / 'orca-host.sqlite'
        self.root, self.call, self.name = root, call, name
        self.selector = 'path:' + str(root)
        with transaction(self.path) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS handoffs(
                tag TEXT PRIMARY KEY, active INTEGER UNIQUE, revision INTEGER NOT NULL, data TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS receipts(
                tag TEXT PRIMARY KEY REFERENCES handoffs(tag), chat TEXT NOT NULL, message TEXT NOT NULL,
                id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
            db.execute('''CREATE TABLE IF NOT EXISTS reinvestigations(
                job_key TEXT PRIMARY KEY, original_tag TEXT NOT NULL UNIQUE REFERENCES handoffs(tag),
                dumps TEXT NOT NULL)''')

    def requeue(self, loop, evidence):
        """Operator-requested retries keyed by the previous handoff. Preserve its report."""
        if loop.root != self.root:
            raise ValueError('workspace changed')
        result = []
        with transaction(self.path) as db:
            db.execute('ATTACH DATABASE ? AS q', (str(loop.path),))
            for tag, dumps in evidence.items():
                row = db.execute('SELECT data FROM handoffs WHERE tag=? AND active IS NULL', (tag,)).fetchone()
                old = json.loads(row[0]) if row else {}
                if (not isinstance(dumps, list) or old.get('mode') != 'resolve' or old['status'] != 'done'
                        or old['receipt']['result'] != 'unresolved' or old['job']['owner'] != loop.owner
                        or old['workspace'] != str(self.root) or old['name'] != self.name):
                    raise ValueError('expected an unresolved repair for this account and a list of optional dumps')
                job = old['job']
                changed = db.execute("""UPDATE q.jobs SET current=0 WHERE key=? AND chat=? AND issue=?
                                        AND state='done' AND current=1""", (job['key'], tag, job['issue']))
                if not changed.rowcount:
                    raise ValueError('original job withdrawn or already retried')
                key = uuid.uuid4().hex
                db.execute("""INSERT INTO q.jobs(issue,reverts,generation,priority,key,state)
                              SELECT issue,reverts,generation+1,priority,?,'pending' FROM q.jobs WHERE key=?""",
                           (key, job['key']))
                db.execute('INSERT INTO reinvestigations VALUES(?,?,?)', (key, tag, json.dumps(dumps)))
                result.append(job['issue'])
        return result

    def current(self):
        with transaction(self.path) as db:
            row = db.execute('SELECT data FROM handoffs WHERE active=1').fetchone()
            return json.loads(row[0]) if row else None

    def receipt(self, run):
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            return local_receipt(db, run)

    def status(self):
        with transaction(self.path) as db:
            row = db.execute('SELECT active,data FROM handoffs ORDER BY active=1 DESC, rowid DESC LIMIT 1').fetchone()
            if not row:
                return {'status': 'idle'}
            return dict(view(json.loads(row['data']), active=bool(row['active'])), occupied=bool(row['active']))

    def save(self, run, *, bind_loop=None):
        with transaction(self.path) as db:
            if run['status'] == 'closing' and run.get('delivery') == 'local':
                # Serialize the closing checkpoint with the Bot's final receipt write.
                expected = run.get('bot_receipt', run['receipt'])
                if local_receipt(db, run) != expected:
                    return False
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
            return True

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
            retry = db.execute('SELECT original_tag,dumps FROM reinvestigations WHERE job_key=?',
                               (job['key'],)).fetchone()
            if retry:
                if mode != 'resolve':
                    raise ValueError('reinvestigation requires resolve')
                job.update(previous_tag=retry['original_tag'], dumps=json.loads(retry['dumps']))
            tag = f'JNPM-{issue}-{uuid.uuid4().hex}'
            run = dict(tag=tag, mode=mode, job=job, workspace=str(self.root), bot=bot, name=self.name,
                       protocol=PROTOCOL, prompt=bootstrap(self.root, mode, tag), chat=None, message=None,
                       **handoff(self.root, job, mode, tag),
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
        if run.get('delivery') == 'local':
            run['goal'] = run['goal'].replace(CHAT_REF, '--chat ' + run['chat'])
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

    def _failure_stopped(self, run, closed):
        # A failed turn may leave background agents working. A closed tab can have no places.
        session = self._session(run, 1)
        if session.get('state') not in (None, 'done'):
            return False
        info = self.call('agent', 'show', PREFIX + run['chat'])
        if (info.get('orcaSessionId'), info.get('kind')) != (run['chat'], 'chat'):
            raise ValueError('wrong agent session')
        places = info['places']
        if not places:
            return closed
        for place in places:
            if (place.get('orcaSessionId'), place.get('agent')) != (run['chat'], 'claude'):
                raise ValueError('wrong agent place')
            if place.get('state') != 'done' or place.get('mainAgentState') != 'done':
                return False
        return True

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
            chat = single([c for c in chats if c['id'] == run['chat'] and not c.get('home')], 'bot chat')
            if not chat:
                raise ValueError('cannot verify dedicated Bot chat')

            durable = run.get('delivery') == 'local'

            def inspect():
                if durable:
                    return self.receipt(run)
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
                if len(matches) != 1 and not (durable and final and not matches):
                    raise ValueError('Goal delivery uncertain; reconcile original Chat, never resend')
                run.update(status='running', goal_reconciled=True)
                self.save(run)
            turn = None
            if monitors_failure(run) and not termination_request:
                request = run.get('continuation_request') or run['goal_request']
                checked = self.call('agent', 'wait', request, '--timeout', '1')
                if request == run['goal_request']:
                    turn = checked
                if failed_turn(checked):
                    if (checked.get('requestId'), checked.get('orcaSessionId')) != (request, run['chat']):
                        raise ValueError('wrong failed turn or Chat')
                    if not self._failure_stopped(run, chat.get('closed') is True):
                        return view(run)
                    failure = dict(status='done', result='unresolved', source='orca_failed_turn',
                                   request_id=request, recorded_at=datetime.now(timezone.utc).isoformat(),
                                   summary='Orca 确认模型回合异常退出，调查或交付未完成。保留已有证据和工作区改动。')
                    run.update(status='closing', receipt=failure, bot_receipt=final)
                    if not self.save(run):
                        return view(run)
                    return self._close(run, loop)
            if not final:
                return view(run)
            # done can arrive while the session's Goal Stop hook is still evaluating.
            state = self._session(run, 1).get('state')
            # Cleared history can omit state. Only a confirmed own turn can substitute.
            if state != 'done' and not (durable and state is None and run.get('goal_request')):
                return view(run)
            if 'goal_request' in run:
                if turn is None:
                    turn = self.call('agent', 'wait', run['goal_request'], '--timeout', '1')
                # Orca may expire its send receipt independently of the transcript.
                expired = (durable and state == 'done' and turn.get('status') == 'unproven'
                           and turn.get('reason') == 'receipt_unavailable'
                           and not run.get('continuation_request'))
                if (turn.get('requestId') != run['goal_request']
                        or turn.get('orcaSessionId', run['chat'] if expired else None) != run['chat']):
                    raise ValueError('wrong Goal turn or Chat')
                if turn.get('status') == 'timed_out':
                    return view(run)
                outcome = (turn.get('status'), turn.get('turn'), turn.get('outcome'))
                if (outcome == ('done', 'own', 'failure') and run.get('continuation_request')
                        and run['mode'] == 'resolve'):
                    # Only a separately requested continuation already bound to this Chat
                    # can finish a failed Goal. A disconnect never sends a continuation.
                    request = run['continuation_request']
                    resumed = self.call('agent', 'wait', request, '--timeout', '1')
                    if (resumed.get('requestId'), resumed.get('orcaSessionId')) != (request, run['chat']):
                        raise ValueError('wrong continuation turn or Chat')
                    if resumed.get('status') == 'timed_out':
                        return view(run)
                    if (resumed.get('status'), resumed.get('turn'), resumed.get('outcome')) != (
                            'done', 'own', 'success'):
                        raise ValueError('unverified continuation turn; keep workspace occupied')
                elif (outcome == ('done', 'own', 'failure') and termination_request and expected_tag
                        and run['mode'] == 'resolve' and final['result'] == 'unresolved'):
                    # A paused Goal may have failed before the owner explicitly ended the
                    # investigation in a later turn. Keep both request IDs for the audit.
                    ended = self.call('agent', 'wait', termination_request, '--timeout', '1')
                    if (ended.get('requestId'), ended.get('orcaSessionId'), ended.get('status'),
                            ended.get('turn'), ended.get('outcome')) != (
                            termination_request, run['chat'], 'done', 'own', 'success'):
                        raise ValueError('unverified termination turn; keep workspace occupied')
                    run['termination_request'] = termination_request
                elif expired:
                    run['turn_evidence'] = 'local_receipt_and_finished_session'
                elif outcome != ('done', 'own', 'success'):
                    raise ValueError('unverified Goal turn; keep workspace occupied')
            elif not run.get('goal_reconciled'):
                raise ValueError('missing Goal delivery')
            if inspect() != final:
                raise ValueError('activity during settlement')
            run.update(receipt=final, status='closing')
            if not self.save(run):
                return view(run)
        return self._close(run, loop)

    def _close(self, run, loop):
        job = run['job']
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


def await_final(host, loop, result, timeout=None, notify=None, *, deadline=None):
    """Wait for completion only. An explicit process deadline never cancels a job."""
    if timeout is not None:
        deadline = time.monotonic() + number(timeout)
    seen = set()
    next_check = None
    if result['status'] == 'running' and notify:
        notify(result)
    while result['status'] == 'running':
        current = host.current()
        if not current or current['tag'] != result['tag']:
            raise ValueError('another collector changed the lane')
        remaining = 20 if deadline is None else deadline - time.monotonic()
        if remaining <= 0:
            return dict(result, timed_out=True, occupied=True)
        if current.get('delivery') == 'local':
            # Check local receipts frequently. A failed model may never write one.
            now = time.monotonic()
            if next_check is None:
                next_check = now + TURN_CHECK_SECONDS
            if host.receipt(current) or (monitors_failure(current) and now >= next_check):
                result = host.collect(loop, expected_tag=current['tag'])
                next_check = now + TURN_CHECK_SECONDS
            if result['status'] == 'running':
                time.sleep(min(2, remaining))
            continue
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


def dispatch_one(host, loop, mode, issue, run, timeout, notify):
    """On disconnect resume the durable handoff, never replay a CLI mutation."""
    delay = 2
    deadline = None if timeout is None else time.monotonic() + number(timeout)
    tag = run['tag'] if run else None
    while True:
        try:
            if run:
                result = host.collect(loop, expected_tag=tag, launch=True)
            else:
                result = host.start(mode, loop, issue)
            if delay > 2:
                notify(dict(status='orca_reconnected', issue=result.get('issue')))
            if result['status'] != 'running':
                return result
            tag = result['tag']
            return await_final(host, loop, result, notify=notify, deadline=deadline)
        except OrcaDisconnected as exc:
            run = host.current()
            if tag and (not run or run['tag'] != tag):
                raise ValueError('handoff changed while disconnected') from exc
            if run:
                tag = run['tag']
            remaining = delay if deadline is None else min(delay, deadline - time.monotonic())
            if remaining > 0:
                notify(dict(status='orca_disconnected', operation=str(exc), retry_in_seconds=remaining,
                            issue=run['job']['issue'] if run else issue))
                time.sleep(remaining)
            if deadline is not None and time.monotonic() >= deadline:
                state = view(run, active=True) if run else {'status': 'idle'}
                return dict(state, timed_out=True, occupied=bool(run))
            delay = min(60, delay * 2)


def resolve_continuously(host, loop, timeout, notify):
    """Resume a bound repair or claim the latest head. Only settlement permits another send."""
    run = host.current()
    if run and run['mode'] != 'resolve':
        raise ValueError('workspace occupied by another mode; use bot wait')
    while True:
        final = dispatch_one(host, loop, 'resolve', None, run, timeout, notify)
        run = None
        if final.get('timed_out'):
            return final
        if final['status'] == 'idle':
            notify(final)
            time.sleep(IDLE_SECONDS)
            continue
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
        if args.action == 'collect':
            return host.collect(loop, expected_tag=run['tag'])
        return dispatch_one(host, loop, args.action, args.issue, run, args.timeout, notify)
