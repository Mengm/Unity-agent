"""Dispatch leases and receipts. Engineering decisions belong to the Unity Squad session."""
import json
from pathlib import Path
import time
import uuid

from adapter import number, transaction
from claude_worker import material, ROOT
from session_tools import fingerprint, scope_for, snapshot
import session_worker

IDENTITY = ('task_key', 'issue_id', 'generation', 'attempt_id', 'session_id')
PAUSED = ('needs_input', 'needs_approval', 'blocked', 'failed')


def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS squad_attempts(
        id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES jobs(key), session TEXT NOT NULL,
        goal TEXT NOT NULL, workspace TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT,
        started INTEGER NOT NULL, finished INTEGER)''')
    db.execute('CREATE INDEX IF NOT EXISTS squad_by_task ON squad_attempts(task)')


def workspace_id(loop):
    return dict(workspace=str(loop.root), project=str(loop.project), host=str(ROOT),
                repos={k: str((loop.root / k).resolve(strict=True)) for k in ('jnunity', 'jnunity-packages')})


def latest(db, key):
    return db.execute('SELECT * FROM squad_attempts WHERE task=? ORDER BY rowid DESC LIMIT 1', (key,)).fetchone()


def status(loop, issue=None):
    if not loop.path.exists():
        return []
    with transaction(loop.path) as db:
        initialize(db)
        rows = db.execute('''SELECT a.*, j.issue,j.generation,j.current FROM squad_attempts a JOIN jobs j ON j.key=a.task
            WHERE (? IS NULL OR j.issue=?) AND a.rowid IN (SELECT max(rowid) FROM squad_attempts GROUP BY task)
            ORDER BY a.rowid DESC''', (issue, issue))
        results = []
        for row in rows:
            item = dict(issue=row['issue'], generation=row['generation'], session=row['session'],
                        attempt=row['id'], status=row['status'], current=bool(row['current']))
            if row['receipt']:
                item.update(json.loads(row['receipt']))
                item['status'] = row['status']  # a later handoff supersedes the archived receipt
            results.append(item)
        return results


def import_investigation(db, row, workspace):
    if not row or not row['current'] or row['state'] != 'done' or not row['report']:
        raise ValueError('not a completed current investigation')
    old = db.execute('''SELECT b.* FROM investigations i JOIN loop_batches b USING(batch)
                        WHERE i.key=? AND i.turn IS NULL AND b.finished=1''', (row['key'],)).fetchone()
    report = json.loads(row['report'])
    if (not old or report.get('session') != row['chat'] or Path(old['workspace']) != Path(workspace['workspace'])
            or Path(old['project']) != Path(workspace['project'])):
        raise ValueError('original investigation identity or workspace mismatch')
    db.execute('''CREATE TABLE IF NOT EXISTS squad_imports(
        task TEXT PRIMARY KEY REFERENCES jobs(key), batch TEXT NOT NULL, report TEXT NOT NULL)''')
    db.execute('INSERT INTO squad_imports VALUES(?,?,?)', (row['key'], old['batch'], row['report']))
    return {'status': 'investigated', 'summary': report['conclusion'], 'next_action': report['next_steps']}


def claim(loop, issue, goal, resume, stopped, keys=None, *, from_investigation=False):
    workspace = workspace_id(loop)
    loop.scan()
    with transaction(loop.path) as db:
        initialize(db)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='loop_batches'").fetchone():
            if db.execute('SELECT 1 FROM loop_batches WHERE finished=0').fetchone():
                raise ValueError('legacy batch still owns the queue')
        active = db.execute("SELECT * FROM jobs WHERE state NOT IN ('pending','done','withdrawn')").fetchone()
        if active and not stopped:
            raise ValueError('in-flight or unknown task: reconcile first')
        if resume:
            row = db.execute('SELECT * FROM jobs WHERE chat=? AND issue=?', (resume, number(issue))).fetchone()
            prior = latest(db, row['key']) if row else None
            if from_investigation and not prior and not stopped:
                previous = import_investigation(db, row, workspace)
                goal = 'resolve_bug'
            elif not prior or from_investigation:
                raise ValueError('no matching session for account and issue')
            elif json.loads(prior['workspace']) != workspace:
                raise ValueError('session workspace changed')
            if stopped:
                if (not active or active['key'] != row['key'] or prior['id'] != stopped or
                        prior['status'] not in ('running', 'unknown')):
                    raise ValueError('stale reconciliation attempt')
                db.execute("UPDATE squad_attempts SET status='interrupted',finished=? WHERE id=?", (time.time(), stopped))
                if not row['current']:
                    db.execute("UPDATE jobs SET state='withdrawn' WHERE key=?", (row['key'],))
                    return {'status': 'withdrawn'}
            elif prior and (prior['status'] not in PAUSED or row['state'] != 'pending' or not row['current']):
                raise ValueError('not a paused current session')
            if prior:
                goal = prior['goal']
                previous = json.loads(prior['receipt']) if prior['receipt'] else None
        else:
            if stopped:
                raise ValueError('reconcile requires an existing session')
            row = db.execute('''SELECT * FROM jobs WHERE current=1 AND state='pending' AND chat IS NULL
                                AND (? IS NULL OR issue=?) ORDER BY priority,id LIMIT 1''', (issue, issue)).fetchone()
            if not row or (keys is not None and row['key'] not in keys):
                if issue is not None:
                    raise ValueError('requested issue no longer pending; no substitution')
                return {'status': 'empty'}
            previous = None
        session = resume or str(uuid.uuid4())
        attempt = uuid.uuid4().hex
        db.execute("UPDATE jobs SET state='dispatching',chat=? WHERE key=?", (session, row['key']))
        db.execute("INSERT INTO squad_attempts VALUES(?,?,?,?,?,'running',NULL,?,NULL)",
                   (attempt, row['key'], session, goal, json.dumps(workspace), int(time.time())))
        return dict(task_key=row['key'], issue_id=row['issue'], generation=row['generation'],
                    attempt_id=attempt, session_id=session, goal=goal, previous=previous,
                    revertTimes=row['reverts'], **workspace)


def settle(loop, task, receipt):
    key = task['task_key']
    with transaction(loop.path) as db:
        prior = latest(db, key)
        row = db.execute('SELECT * FROM jobs WHERE key=?', (key,)).fetchone()
        if (not prior or prior['id'] != task['attempt_id'] or prior['status'] != 'running' or
                row['state'] != 'dispatching' or row['chat'] != task['session_id']):
            raise ValueError('attempt lost ownership')
        if receipt is None:
            state, outcome = 'unknown', 'unknown'
        elif not row['current']:
            state, outcome = 'withdrawn', 'withdrawn'
            receipt = {'status': outcome}
        else:
            outcome = receipt['status']
            # A paused task retains its chat: it is not a fresh pending queue entry.
            state = 'done' if outcome == 'completed' else 'pending'
        payload = json.dumps(receipt, ensure_ascii=False) if receipt else None
        db.execute('UPDATE jobs SET state=?,report=? WHERE key=?', (state, payload, key))
        db.execute('UPDATE squad_attempts SET status=?,receipt=?,finished=? WHERE id=?',
                   (outcome, payload, int(time.time()), prior['id']))
    return receipt


def artifact_hash(path):
    return fingerprint(path.read_text(encoding='utf-8'))


def authorize(task, folder, approved):
    previous = task['previous']
    task['capability'] = 'read_only'
    if approved is None:
        return
    if not previous or previous.get('status') != 'needs_approval' or not task['scope']:
        raise ValueError('no pending approval for this scope')
    plan = Path(previous['artifact'])
    if plan.resolve(strict=True) != folder.parent / previous['attempt_id'] / 'report.md':
        raise ValueError('invalid plan location')
    content = plan.read_text(encoding='utf-8')
    expected = approval_id(task, fingerprint(content), previous['attempt_id'])
    if not approved or approved != previous.get('approval') or approved != expected:
        raise ValueError('approval does not match plan, evidence, scope or baseline')
    task.update(capability='approved_scope', approval=approved, approved_plan=content)


def approval_id(task, content_hash, attempt):
    return fingerprint([task['session_id'], task['task_key'], attempt, task['scope'], task['repos'],
                        task['issue_snapshot'], content_hash])


def archive(task, folder, reply):
    if (not isinstance(reply, dict) or any(task[k] != reply.get(k) for k in IDENTITY) or
            type(reply['generation']) is not int or type(reply['issue_id']) is not int):
        raise ValueError('mismatched session receipt')
    outcome = reply.get('status')
    if outcome not in (*PAUSED, 'completed'):
        raise ValueError('invalid status')
    for field in ('summary', 'next_action', 'report'):
        if not isinstance(reply.get(field), str) or not reply[field].strip():
            raise ValueError(f'missing {field}')
    receipt = {k: reply[k] for k in (*IDENTITY, 'status', 'summary', 'next_action')}
    receipt['goal'] = task['goal']
    if outcome == 'needs_approval' and task['goal'] != 'resolve_bug':
        raise ValueError('investigation does not request implementation approval')
    if outcome == 'completed' and task['goal'] == 'resolve_bug':
        if task['capability'] != 'approved_scope':
            raise ValueError('read-only proposal cannot complete a repair')
        scope = task['scope']
        candidate = snapshot(scope)
        if candidate == scope['baseline'] or reply.get('candidate') != candidate:
            raise ValueError('missing or stale repair candidate')
        if scope['products'] and (folder / 'generated').read_text(encoding='ascii') != candidate:
            raise ValueError('generated resources do not match candidate')
        evidence = json.loads((folder / f'{candidate}.json').read_text(encoding='utf-8'))
        baseline = folder / (scope['baseline'] + '.json')
        if baseline.is_file() and json.loads(baseline.read_text(encoding='utf-8'))['build'] == evidence['build']:
            raise ValueError('candidate still runs the baseline build')
        if (evidence['candidate'] != candidate or evidence['build'] != reply.get('build') or
                any(evidence['checks'].get(k) != 'PASS' for k in scope['required'])):
            raise ValueError('unverified build or missing required checks')
        for key in ('review', 'test'):
            proof = reply.get(key)
            if (not isinstance(proof, dict) or proof.get('candidate') != candidate or
                    proof.get('build') != evidence['build'] or proof.get('verdict') != 'PASS' or
                    not isinstance(proof.get('evidence'), str) or not proof['evidence'].strip()):
                raise ValueError(f'missing or stale {key}')
            receipt[key] = proof
        receipt.update(candidate=candidate, build=evidence['build'])
    # No model-supplied path is ever opened. Materialize only under this attempt.
    path = folder / 'report.md'
    with path.open('x', encoding='utf-8') as f:
        f.write(reply['report'])
    receipt['artifact'] = str(path)
    if outcome == 'needs_approval' and task['scope']:
        receipt['approval'] = approval_id(task, artifact_hash(path), task['attempt_id'])
    return receipt


def dispatch(loop, exe, *, issue=None, goal='investigate', resume=None, approved=None,
             scope=None, evidence=None, stopped=None, timeout=1800, keys=None, from_investigation=False):
    if from_investigation and (not resume or stopped or approved is not None):
        raise ValueError('V1 continuation must be read-only and use the original session')
    if (goal not in ('investigate', 'resolve_bug') or ((approved or stopped) and not resume) or
            (not resume and goal == 'investigate' and scope) or (resume and not issue)):
        raise ValueError('invalid task request')
    extra = evidence.read_text(encoding='utf-8-sig') if evidence else ''
    if len(extra) > 32000:
        raise ValueError('provide a smaller sanitized evidence excerpt')
    manifest = scope_for(loop.root, scope)
    task = claim(loop, issue, goal, resume, stopped, keys, from_investigation=from_investigation)
    if 'status' in task:
        return task
    folder = loop.directory / 'sessions' / task['task_key'] / task['attempt_id']
    launched = False
    try:
        folder.mkdir(parents=True, exist_ok=False)
        details = material(loop.root, dict(issue=task['issue_id'], owner=loop.owner, revertTimes=task['revertTimes']))
        task.update(scope=manifest, excerpts=details, evidence=extra, issue_snapshot=fingerprint([details, extra]),
                    reconciling=bool(stopped))
        authorize(task, folder, approved)
        launched = True
        reply = session_worker.run(exe, task, folder, bool(resume), timeout)
        loop.scan()
        if workspace_id(loop) != {k: task[k] for k in ('workspace', 'project', 'repos', 'host')}:
            raise ValueError('workspace changed during execution')
        receipt = archive(task, folder, reply)
        return settle(loop, task, receipt)
    except (Exception, KeyboardInterrupt) as exc:
        if launched:
            settle(loop, task, None)
        else:
            # No process was started. Restore the preceding approval and queue state exactly.
            with transaction(loop.path) as db:
                if latest(db, task['task_key'])['id'] == task['attempt_id']:
                    db.execute('DELETE FROM squad_attempts WHERE id=?', (task['attempt_id'],))
                    state = 'unknown' if stopped else 'pending'
                    if from_investigation:
                        db.execute('DELETE FROM squad_imports WHERE task=?', (task['task_key'],))
                        state = 'done'
                    if stopped:
                        db.execute("UPDATE squad_attempts SET status='unknown' WHERE id=?", (stopped,))
                    db.execute('UPDATE jobs SET state=?,chat=? WHERE key=?', (state, resume, task['task_key']))
        raise RuntimeError(f"#{task['issue_id']} session={task['session_id']} attempt={task['attempt_id']}: {exc}") from exc
