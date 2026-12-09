"""Local Orca precheck. Exit 0 for new work, 1 for none, 2 for a failed scan."""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = (Path(__file__).resolve().parents[1] / "T3-FullStack" / "Project-T3").resolve()
CLI = PROJECT / ".claude/skills/jnpm-cli/scripts/jnpm_cli.py"


def today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def query(owner):
    issues = {}
    while True:
        args = dict(assignees=str(owner), type_ids="19", state_ids="14",
                    limit=50, offset=len(issues))
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(CLI), "call", "searchIssues",
             "--args-json", json.dumps(args)], cwd=PROJECT, capture_output=True,
            check=True, timeout=50)
        response = json.loads(result.stdout)
        if response["ok"] is not True:
            raise ValueError("JNPM query failed")
        page = response["data"]
        for row in page["entities"]:
            key = str(int(row["id"]))
            if key in issues or [row[k]["id"] for k in ("project", "type", "state", "assignee")] != [5029, 19, 14, owner]:
                raise ValueError("Unexpected JNPM page")
            issues[key] = int(row.get("revertTimes") or 0)
        if len(issues) == page["total"]:
            return issues
        if not page["entities"] or len(issues) > page["total"]:
            raise ValueError("Incomplete JNPM page")


def main(args):
    if not args or not args[0].isdigit() or int(args[0]) <= 0:
        raise ValueError("Expected assignee ID followed by optional ack ISSUE_ID")
    owner, args = int(args[0]), args[1:]
    root = Path.home() / "orca" / "jnpm-daily" / str(owner)
    root.mkdir(parents=True, exist_ok=True)
    pending = root / "pending.json"
    ledger = root / "accepted.json"
    accepted = json.loads(ledger.read_bytes()) if ledger.exists() else {}
    if args:
        if len(args) != 2 or args[0] != "ack" or not args[1].isdigit():
            raise ValueError("Expected ack ISSUE_ID")
        batch = json.loads(pending.read_bytes())
        if batch["date"] != today():
            raise ValueError("Expired batch")
        accepted[args[1]] = batch["issues"][args[1]]
        save(ledger, accepted)
        return 0

    current = query(owner)
    known = {k: v for k, v in current.items() if accepted.get(k) == v}
    new = {k: v for k, v in current.items() if k not in known}
    if known != accepted:
        save(ledger, known)
    save(pending, {"date": today(), "issues": new})
    print(f"JNPM pending={len(current)} new={len(new)}")
    return 0 if new else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:
        print("JNPM precheck failed:", type(exc).__name__, file=sys.stderr)
        sys.exit(2)
