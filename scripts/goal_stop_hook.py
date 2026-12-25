"""Claude Code Stop hook for the shared goal-state contract (scripts/goal_state.py).

Reads the hook payload from stdin and <cwd>/.claude/state.json:
  next non-empty, wait_for null  -> block the stop and continue from `next`
  wait_for human_test|human_approve|external -> allow the stop and show the request
  no state file                  -> allow the stop silently

The hook is a no-op for every project without .claude/state.json.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import goal_state  # noqa: E402

DEFAULT_MAX_ITERATIONS = 25


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        payload = {}
    cwd = Path(payload.get("cwd") or os.getcwd())
    try:
        data = goal_state.load(cwd)
    except (OSError, ValueError) as error:
        print(f"goal-stop-hook: {error}", file=sys.stderr)
        return 0
    if not data:
        return 0

    session = payload.get("session_id") or ""
    if data.get("session") and data.get("session") != session:
        # Another session in the same workspace owns this state.
        return 0

    if data.get("wait_for"):
        request = (data.get("request") or "").strip()
        print(json.dumps({"systemMessage": f"⏸ HUMAN_WAIT({data['wait_for']})：{request}"}, ensure_ascii=False))
        return 0

    if not goal_state.blocking(data):
        return 0

    iterations = int(data.get("iterations") or 0) + 1
    max_iterations = int(data.get("max_iterations") or DEFAULT_MAX_ITERATIONS)
    if iterations > max_iterations:
        goal_state.save(cwd, dict(data, iterations=iterations))
        print(json.dumps({"systemMessage": f"⏹ 自动续跑达到上限 {max_iterations} 次，停在：{data['next']}"}, ensure_ascii=False))
        return 0
    goal_state.save(cwd, dict(data, iterations=iterations, session=session))
    print(json.dumps({
        "decision": "block",
        "reason": f"继续执行 state.json 的 next：{data['next']}\n完成后更新 .claude/state.json（scripts/goal_state.py next/wait/clear）；遇到 HUMAN_WAIT 用 wait 写明请求。",
        "systemMessage": f"↻ 自动续跑 {iterations}/{max_iterations}：{data['next'][:80]}",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
