"""JNPM/Orca boundary. Callers supply their own CLI transport and trusted receipt store.

The real JNPM preview has no Orca transport. Each runner takes an argv list
(without executable) and returns the decoded --json response.
"""
import json

from adapter import Receipt, number, parse


def search_issues(call, owner, revision, *, ranks=None):
    """Read all pages before publishing a snapshot. Only searchIssues is allowed."""
    number(owner)
    number(revision)
    rows = []
    seen = set()
    total = None
    while True:
        args = dict(assignees=str(owner), type_ids="19", state_ids="14",
                    limit=50, offset=len(rows))
        response = call(["call", "searchIssues", "--args-json", json.dumps(args)])
        if response["ok"] is not True:
            raise ValueError("JNPM query failed")
        page = response["data"]
        count = number(page["total"], 0)
        if total is not None and count != total:
            raise ValueError("JNPM result changed during scan")
        total = count
        batch = page["entities"]
        if not isinstance(batch, list) or len(rows) + len(batch) > total:
            raise ValueError("invalid JNPM page")
        for row in batch:
            issue = number(row["id"])
            if issue in seen:
                raise ValueError("overlapping JNPM pages")
            seen.add(issue)
            # Only the preview receives a display title. Queue.scan stores no free-form text.
            priority = row.get("priority")
            if isinstance(priority, dict):
                if ranks is None:
                    raise ValueError("JNPM priority requires a project ranking")
                priority = priority["id"]
            if ranks is not None and priority is not None:
                priority = ranks[number(priority)]
            reverts = row.get("revertTimes")
            rows.append(dict(id=issue, project=row["project"], type=row["type"],
                             assignee=row["assignee"], state=row["state"],
                             title=row.get("title", ""),
                             revertTimes=0 if reverts is None else number(reverts, 0),
                             priority=priority if priority is not None else 999999))
        if len(rows) == total:
            snapshot = dict(assignee=owner, revision=revision, total=total, entities=rows)
            parse(snapshot)
            return snapshot
        if not batch:
            raise ValueError("incomplete JNPM query")


class OrcaBot:
    """Single handoff with read-only reconciliation. Never infer success from a turn."""
    channel = "orca"

    def __init__(self, call, lookup):
        self.call = call
        self.lookup = lookup

    def send(self, key, issue, prompt):
        # This is the sole creation path. The queue already persisted the key before entering.
        self.call(["orchestration", "send", "--environment", "local",
                   "--to", "bot:Unity任务协调官", "--chat", "new", "--type", "handoff",
                   "--subject", f"JNPM-{issue}-{key}", "--body", prompt, "--json"])
        return decode_receipt(self.lookup(key))

    def recover(self, key, issue, prompt):
        return decode_receipt(self.lookup(key))

    def read(self, key, chat):
        return decode_receipt(self.lookup(key))


def decode_receipt(data):
    """Translate a trusted coordinator/child audit snapshot, not arbitrary chat prose."""
    if data is None:
        return None
    children = data.get("children")
    settled = (data.get("final") is True and data.get("published") is True
               and data.get("children_complete") is True
               and isinstance(children, list) and all(s == "done" for s in children))
    return Receipt(data["key"], number(data["issue"]), data["chat"],
                   data.get("report", ""), settled)
