"""Read complete JNPM snapshots using the supplied CLI transport."""
import json

from adapter import number, parse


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
