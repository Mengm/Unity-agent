"""Shared goal-state contract for coding agents in one workspace.

File: <workspace>/.claude/state.json

  next      What to do next. Non-empty means "keep going".
  wait_for  null | human_test | human_approve | external. Non-null means HUMAN_WAIT.
  request   One sentence for the human: what they must do, and what resumes after.
  updated   ISO-8601 timestamp written by this script.
  iterations  Stop-hook blocks in the current run (bounded by max_iterations).

Usage:
  python goal_state.py show [--dir PATH]
  python goal_state.py next "<下一步>" [--dir PATH]
  python goal_state.py wait human_test|human_approve|external "<需要人做的事>" [--dir PATH]
  python goal_state.py clear [--dir PATH]
"""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

KINDS = ("human_test", "human_approve", "external")
DEFAULT_MAX_ITERATIONS = 25


def state_path(folder):
    return Path(folder) / ".claude" / "state.json"


def load(folder):
    path = state_path(folder)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Goal state must be a JSON object: {path}")
    return data


def save(folder, data):
    path = state_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(data)
    data["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)
    return data


def validate(data):
    wait_for = data.get("wait_for")
    if wait_for not in (None, *KINDS):
        raise ValueError(f"Unknown wait_for: {wait_for!r}. Use one of {KINDS} or null")
    if wait_for and not (data.get("request") or "").strip():
        raise ValueError("wait_for requires a non-empty request for the human")
    return data


def blocking(data):
    """True when the agent should continue instead of stopping."""
    return bool(data) and not data.get("wait_for") and bool((data.get("next") or "").strip())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", default=".", help="Workspace root (default: current directory)")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("show")
    nxt = sub.add_parser("next")
    nxt.add_argument("text")
    wait = sub.add_parser("wait")
    wait.add_argument("kind", choices=KINDS)
    wait.add_argument("request")
    sub.add_parser("clear")
    args = parser.parse_args(argv)
    folder = Path(args.dir).resolve()

    if args.action == "show":
        print(json.dumps(load(folder) or {}, ensure_ascii=False, indent=2))
        return 0
    if args.action == "clear":
        path = state_path(folder)
        if path.exists():
            path.unlink()
        return 0
    current = load(folder) or {}
    if args.action == "next":
        data = dict(current, next=args.text.strip(), wait_for=None, request="", iterations=0)
    else:
        data = dict(current, next="", wait_for=args.kind, request=args.request.strip(), iterations=0)
    data.setdefault("max_iterations", DEFAULT_MAX_ITERATIONS)
    print(json.dumps(save(folder, validate(data)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
