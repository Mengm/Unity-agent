"""Current user's persistent T3 Bug preview. No sender or acknowledgement."""
import json
import subprocess
import sys
from pathlib import Path

from adapter import Queue, number, transaction, workspace_root
from connectors import search_issues

JNPM_CLI = Path(__file__).resolve().parents[2] / ".agents/skills/jnpm-cli/scripts/jnpm.py"
ORDER = ("立刻", "紧急", "高", "普通", "低")
READS = {"getCurrentUser", "getIssuePriorities", "searchIssues"}


def readonly_call(argv, *, workspace=None):
    if (len(argv) < 2 or argv[0] != "call" or argv[1] not in READS
            or (argv[1] == "searchIssues" and (len(argv) != 4 or argv[2] != "--args-json"))
            or (argv[1] != "searchIssues" and len(argv) != 2)):
        raise ValueError("unsupported JNPM read")
    return _project_call(workspace or workspace_root(), argv)


def issue_call(workspace, method, issue, page=1):
    if method not in ("getIssue", "getIssueComments"):
        raise ValueError("unsupported JNPM issue read")
    params = {"issue_id": number(issue)}
    if method == "getIssueComments":
        params.update(page=number(page), page_size=20)
    return _project_call(workspace, ["call", method, "--args-json", json.dumps(params)])["data"]


def _project_call(workspace, argv):
    project = (workspace / "Project-T3").resolve(strict=True)
    if not JNPM_CLI.is_file():
        raise ValueError(f"Missing Unity-agent JNPM CLI: {JNPM_CLI}")
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(JNPM_CLI), *argv],
                            cwd=project, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=50)
    if result.returncode == 3:
        raise ValueError(f"JNPM {argv[1]} AUTH_OR_CONFIG_ERROR: check Unity-agent jnpm.py credentials status")
    if result.returncode:
        raise ValueError(f"JNPM {argv[1]} failed (exit {result.returncode})")
    response = json.loads(result.stdout)
    if response["ok"] is not True:
        raise ValueError(f"JNPM {argv[1]} failed")
    return response


def preview(call, directory, *, summary=False):
    owner = number(call(["call", "getCurrentUser"])["data"]["id"])
    catalog = call(["call", "getIssuePriorities"])["data"]
    ranks = {}
    for entry in catalog:
        ident = number(entry["id"])
        name = entry["fullName"]
        if name not in ORDER or ident in ranks or ORDER.index(name) in ranks.values():
            raise ValueError("unknown or ambiguous JNPM priority")
        ranks[ident] = ORDER.index(name)
    if not ranks:
        raise ValueError("missing JNPM priority catalog")
    # Establish the account and transport boundary before a job can ever be created.
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    queue = Queue(directory / f"jnpm-5029-{owner}.sqlite")
    with transaction(queue.path) as db:
        channel = f"jnpm-dry-run:5029:{owner}"
        db.execute("INSERT OR IGNORE INTO binding VALUES(1,?)", (channel,))
        if db.execute("SELECT channel FROM binding").fetchone()[0] != channel:
            raise ValueError("not this account's JNPM dry-run database")
        # Concurrent readers of the same checkpoint may only publish identical data.
        # Identical slow reads reuse the committed revision without touching the jobs.
        last = db.execute("SELECT revision FROM scan").fetchone()
        revision = last[0] + 1 if last else 1

    # Never hold a database lock during network I/O. A failed page leaves the last
    # committed snapshot intact. Offset-based pages must be refetched from zero.
    snapshot = search_issues(call, owner, revision, ranks=ranks)
    titles = {row["id"]: row["title"] for row in snapshot["entities"]}
    added, pending, revision = queue.scan(snapshot, include_pending=True)
    result = []
    for job in pending:
        rank = job["priority"]
        item = dict(issue=job["issue"], priority=ORDER[rank] if rank < len(ORDER) else "未设置",
                    title=titles[job["issue"]], revertTimes=job["reverts"])
        if summary:
            item.update(key=job["key"], generation=job["generation"])
        result.append(item)
    if summary:
        return dict(mode="dry-run", database=str(queue.path.resolve()), revision=revision,
                    matched=len(titles), added=added, reused=len(titles)-added,
                    pendingCount=len(result), pending=result)
    return result
