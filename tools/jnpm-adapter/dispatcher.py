"""Dispatch JNPM tickets to the local Orca Claude Bot."""
import argparse
import json
import sqlite3
import subprocess


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('command', choices=['bot'], help='see bot --help for actions')
    parser.add_argument('args', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    from orca_host import main as hosted
    return hosted(args.args)


if __name__ == '__main__':
    try:
        output = main()
        print(json.dumps(output, ensure_ascii=False, indent=2))
        if output.get('timed_out'):
            raise SystemExit(3)
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, OverflowError,
            RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f'Dispatcher stopped: {exc}') from exc
