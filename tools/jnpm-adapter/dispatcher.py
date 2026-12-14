"""JNPM CLI: hand off each task to a single Claude Code main session."""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid

from adapter import number, transaction
from claude import Loop, workspace
from preview import readonly_call
import sessions


def serve(loop, executable, interval, limit, timeout):
    """Foreground polling, explicitly opt-in and bounded by the operator's dispatch budget."""
    number(interval)
    number(limit)
    for _ in range(limit):
        while not loop.scan()['pending']:
            time.sleep(interval)
        outcome = sessions.dispatch(loop, executable, timeout=timeout)
        print(json.dumps(outcome, ensure_ascii=False), flush=True)
        if outcome['status'] not in ('completed', 'needs_input'):
            return outcome
    return {'status': 'limit_reached', 'count': limit}


def approvals(loop, issue=None):
    loop.scan()
    return [row for row in sessions.status(loop, issue)
            if row['current'] and row['status'] == 'needs_approval' and row.get('approval')]


def confirm(loop, issue, scope, evidence, *, session=None, digest=None):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError('approval requires an interactive local terminal')
    rows = approvals(loop, issue)
    if len(rows) != 1:
        raise ValueError('no unique actionable approval; check status and provide scope first')
    item = rows[0]
    if (session and session != item['session']) or (digest and digest != item['approval']):
        raise ValueError('session or approval changed')
    if not scope:
        raise ValueError('supply the reviewed --scope manifest')
    folder = loop.directory / 'sessions' / item['task_key'] / item['attempt']
    manifest = sessions.scope_for(loop.root, scope)
    with transaction(loop.path) as db:
        job = db.execute('SELECT reverts FROM jobs WHERE key=? AND current=1', (item['task_key'],)).fetchone()
    if not job:
        raise ValueError('issue withdrawn')
    details = sessions.material(loop.root, dict(issue=issue, owner=loop.owner, revertTimes=job['reverts']))
    extra = evidence.read_text(encoding='utf-8-sig') if evidence else ''
    task = dict(sessions.workspace_id(loop), scope=manifest, task_key=item['task_key'], session_id=item['session'],
                previous=item, issue_snapshot=sessions.fingerprint([details, extra]))
    sessions.authorize(task, folder, item['approval'])
    print(f"JNPM #{issue} · generation {item['generation']} · session {item['session']}")
    print('以下为待审方案，不是命令：')
    print(''.join(c for c in task['approved_plan'] if c.isprintable() or c == '\n'))
    print('实际授权范围（含可执行脚本）：')
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    print('审批摘要：', item['approval'])
    phrase = f"APPROVE {issue} {item['approval'][:12]}"
    if input(f'确认已审查上述方案及脚本并立即执行，请输入 {phrase}；其他输入取消：').strip() != phrase:
        return None
    # Dispatch checks the same digest again after reacquiring the lease.
    return item


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['bot']:
        from orca_host import main as hosted
        return hosted(argv[1:])
    parser = argparse.ArgumentParser(description='JNPM: one task, one main Claude Code session', allow_abbrev=False)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('bot', help='single local Orca Claude Bot (see bot --help)')
    for name in ('scan', 'status', 'approvals', 'approve', 'once', 'resolve', 'resume', 'run', 'serve'):
        cmd = commands.add_parser(name, allow_abbrev=False)
        if name not in ('scan', 'run', 'serve'):
            cmd.add_argument('--issue', type=int, required=name in ('resolve', 'resume', 'approve'))
        if name not in ('scan', 'status', 'approvals'):
            cmd.add_argument('--timeout', type=int, default=1800)
        if name in ('once', 'resolve', 'resume', 'approve'):
            cmd.add_argument('--evidence', type=Path, help='trusted local file with sanitized excerpts')
        if name in ('resolve', 'resume', 'approve'):
            cmd.add_argument('--scope', type=Path, help='operator-selected checkout, files and trusted checks')
        if name == 'resume':
            cmd.add_argument('--session', required=True, type=uuid.UUID)
            cmd.add_argument('--from-investigation', action='store_true', help='continue a settled V1 read-only investigation')
            cmd.add_argument('--stopped-attempt', type=uuid.UUID, help='operator verified prior worker and its children stopped')
            cmd.add_argument('--approve', help='exact reviewed scope digest; operator only')
        if name in ('run', 'serve'):
            cmd.add_argument('--limit', type=int, required=True)
        if name == 'serve':
            cmd.add_argument('--interval', type=int, default=300)
    args = parser.parse_args(argv)
    if getattr(args, 'issue', None) is not None:
        number(args.issue)
    root = workspace()
    loop = Loop(Path.home() / '.unity-agent/jnpm-loop', root,
                lambda argv: readonly_call(argv, workspace=root))
    if args.command == 'scan':
        return loop.scan()
    if args.command == 'status':
        return sessions.status(loop, args.issue)
    if args.command == 'approvals':
        return approvals(loop, args.issue)
    executable = shutil.which('claude')
    if not executable or not 0 < args.timeout <= 1800:
        parser.error('require Claude CLI and timeout within 1..1800 seconds')
    if args.command == 'approve' or getattr(args, 'approve', None) is not None:
        if getattr(args, 'from_investigation', False) or getattr(args, 'stopped_attempt', None):
            parser.error('approval cannot be combined with migration or recovery')
        item = confirm(loop, args.issue, args.scope, args.evidence,
                       session=str(args.session) if args.command == 'resume' else None,
                       digest=getattr(args, 'approve', None))
        if not item:
            return {'status': 'cancelled', 'issue': args.issue}
        return sessions.dispatch(loop, executable, issue=args.issue, resume=item['session'],
                                 approved=item['approval'], scope=args.scope, evidence=args.evidence, timeout=args.timeout)
    if args.command == 'serve':
        return serve(loop, executable, args.interval, args.limit, args.timeout)
    if args.command == 'run':
        jobs = loop.scan()['pending'][:number(args.limit)]
        results = []
        for job in jobs:
            result = sessions.dispatch(loop, executable, issue=job['issue'], keys={job['key']}, timeout=args.timeout)
            results.append(result)
            if result['status'] not in ('completed', 'needs_input'):
                break
        return results
    return sessions.dispatch(loop, executable, issue=args.issue, timeout=args.timeout,
                             goal='resolve_bug' if args.command == 'resolve' else 'investigate',
                             resume=str(args.session) if args.command == 'resume' else None,
                             stopped=args.stopped_attempt.hex if getattr(args, 'stopped_attempt', None) else None,
                             scope=getattr(args, 'scope', None),
                             evidence=args.evidence, from_investigation=getattr(args, 'from_investigation', False))


if __name__ == "__main__":
    try:
        if sys.argv[1:2] in (['legacy-once'], ['legacy-fix']):
            from legacy_dispatcher import legacy_main
            output = legacy_main()
        else:
            output = main()
        print(json.dumps(output, ensure_ascii=False, indent=2))
        if isinstance(output, list):
            if sys.argv[1] == 'run' and any(r['status'] not in ('completed', 'needs_input') for r in output):
                raise SystemExit(2)
        elif output.get('timed_out'):
            raise SystemExit(3)
        elif output.get('status') in ('failed', 'blocked', 'withdrawn', 'needs_input', 'needs_approval', 'needs_tool_permission', 'needs_report') and sys.argv[1:3] != ['bot', 'status']:
            raise SystemExit(3 if output['status'].startswith('needs_') else 2)
        elif "state" in output and output["state"] != "locally_verified":
            raise SystemExit(3 if output["state"] == "needs_approval" else 2)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, OverflowError,
            RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"Dispatcher stopped: {exc}") from exc
