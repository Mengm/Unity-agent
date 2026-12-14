"""Dispatch JNPM tickets to the local Orca Claude Bot."""
import argparse
import json
import sqlite3
import subprocess
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('command', choices=['bot'], help='see bot --help for actions')
    parser.add_argument('args', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    from orca_host import main as hosted
    return hosted(args.args)


if __name__ == '__main__':
    try:
        if sys.argv[1:2] in (['legacy-once'], ['legacy-fix']):
            from legacy_dispatcher import legacy_main
            output = legacy_main()
        else:
            output = main()
        print(json.dumps(output, ensure_ascii=False, indent=2))
        if output.get('timed_out'):
            raise SystemExit(3)
        status = output.get('status')
        if sys.argv[1:3] != ['bot', 'status']:
            if status in ('needs_input', 'needs_approval', 'needs_tool_permission', 'needs_report'):
                raise SystemExit(3)
            if status in ('failed', 'blocked', 'withdrawn'):
                raise SystemExit(2)
        if 'state' in output and output['state'] != 'locally_verified':
            raise SystemExit(3 if output['state'] == 'needs_approval' else 2)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, OverflowError,
            RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f'Dispatcher stopped: {exc}') from exc
