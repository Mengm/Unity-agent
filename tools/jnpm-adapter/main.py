"""Offline queue commands and an isolated, read-only JNPM preview."""
import argparse
import json
import sqlite3
from pathlib import Path
import subprocess

from adapter import Queue
from mock_bot import MockBot


def main():
    parser = argparse.ArgumentParser(description="JNPM 只读预览或本地模拟队列，不投递 Orca")
    parser.add_argument("--state", type=Path, help="状态目录，dry-run 默认 ~/orca/jnpm-adapter")
    parser.add_argument("--summary", action="store_true", help="dry-run 输出扫描统计和稳定任务键")
    parser.add_argument("command", choices=["dry-run", "scan", "step", "run", "status"])
    parser.add_argument("snapshot", type=Path, nargs="?")
    args = parser.parse_args()
    if (args.command == "scan") != (args.snapshot is not None):
        parser.error("only scan requires a snapshot")
    if args.summary and args.command != "dry-run":
        parser.error("--summary requires dry-run")
    try:
        if args.command == "dry-run":
            from preview import preview, readonly_call
            directory = args.state or Path.home() / "orca" / "jnpm-adapter"
            result = preview(readonly_call, directory, summary=args.summary)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.state is None:
            parser.error("mock commands require --state")
        args.state.mkdir(parents=True, exist_ok=True)
        queue = Queue(args.state / "queue.sqlite")
        result = {"mode": "mock"}
        if args.command == "scan":
            result["added"] = queue.scan(json.loads(args.snapshot.read_text(encoding="utf-8-sig")))
        elif args.command in ("step", "run"):
            bot = MockBot(args.state / "mock.sqlite")
            while True:
                state = queue.step(bot)
                if args.command == "step" or state in ("idle", "blocked"):
                    result["result"] = state
                    break
        result["jobs"] = queue.jobs()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result.get("result") == "blocked" else 0
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, OverflowError,
            subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
