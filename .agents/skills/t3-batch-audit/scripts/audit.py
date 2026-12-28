"""Local snapshots only. Does not query, publish, merge or close anything."""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from uuid import UUID

TARGET = {"jnunity": "T3/unity-2022.3.67f1", "jnunity-packages": "mainline"}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def roster(path):
    if path.suffix.lower() == ".json":
        return read(path)
    html = path.read_text(encoding="utf-8-sig")
    result = []
    for tr in re.findall(r"<tr\b[^>]*>.*?</tr>",html,re.S):
        if "data-id=" not in tr:
            continue
        attrs = dict(re.findall(r'data-(id|level|state)="([^"]+)"',tr.split(">")[0]))
        links = re.findall(r'href="codex://threads/([a-f0-9-]+)"',tr)
        check(len(links)==1, "expected one thread per row")
        result.append(dict(issue=attrs["id"],thread=links[0],level=attrs["level"]))
    return result


def audit(plan, tasks, total, parent):
    members = roster(plan)
    check(isinstance(members,list) and len(members)==total and total>0, "roster size mismatch")
    issues, threads = set(), set()
    for m in members:
        check(re.fullmatch("[1-9][0-9]*",m["issue"]) and m["level"].strip(), "invalid issue or level")
        check(str(UUID(m["thread"]))==m["thread"],"invalid thread")
        check(m["issue"] not in issues and m["thread"] not in threads,"duplicate issue or thread")
        issues.add(m["issue"])
        threads.add(m["thread"])
    index, parents = defaultdict(list), {}
    for p in tasks.glob("*/state.json"):
        data = read(p)
        if data["thread"] not in threads and p.parent.name not in parent:
            continue
        check(data["id"] == p.parent.name, "task ID mismatch")
        if data["id"] in parent:
            parents[data["id"]] = data
        if data["thread"] in threads:
            index[data["thread"]].append(data)
    warnings = []
    count = 0
    for m in members:
        records = index.get(m["thread"], [])
        count += len(records)
        if not records:
            warnings.append([m["issue"],"NO_LOCAL_GOAL"])
        for data in records:
            flags = {k:c["state"] for k,c in data["checks"].items() if c["state"]!="passed"}
            if flags or not data["checks"] or data.get("blocks") or data.get("assignments"):
                warnings.append([m["issue"],data["id"],"CHECK_RECORD",flags,
                                 list(data.get("blocks",{})),list(data.get("assignments",{}))])
    digest = hashlib.sha256(plan.read_bytes()).hexdigest()
    for key in parent:
        check(key in parents, "parent missing: "+key)
        data = parents[key]
        if data.get("blocks") or data.get("assignments"):
            warnings.append([key,"PARENT_OPEN",list(data.get("blocks",{})),list(data.get("assignments",{}))])
        if not data["checks"]:
            warnings.append([key,"NO_CHECKS"])
        found = 0
        for name,c in data["checks"].items():
            if c["state"] != "passed":
                warnings.append([key,name,c["state"]])
            for filename,old in c.get("files",{}).items():
                if Path(filename).absolute() == plan.absolute():
                    found += 1
                    if old!=digest:
                        warnings.append([key,name,"REPORT_CHANGED"])
        if not found:
            warnings.append([key,"REPORT_NOT_REGISTERED"])
    return dict(rows=total, local_threads=len(index), task_records=count,
                levels=Counter(x["level"] for x in members), exceptions=warnings,
                scope="thread metadata and selected parent report hashes only")


def delivery(plan, actual):
    expected, observed = read(plan), read(actual)
    check(isinstance(expected,list) and expected and isinstance(observed,list),"expected nonempty plan and list snapshot")
    def key(x):
        check(x["repo"] in TARGET and re.fullmatch("[1-9][0-9]*",x["issue"]), "unknown repo or issue")
        check(re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)+",x["project"]) and
              x["project"].split("/")[-1]==x["repo"],"project slug mismatch")
        check(x["source"].strip() and x["source"]!=TARGET[x["repo"]],"invalid source")
        check(re.fullmatch("[0-9a-f]{40}",x["head"]),"need full commit id")
        return x["issue"],x["repo"],x["project"],x["source"],x["head"]
    wanted = {key(x) for x in expected}
    check(len(wanted)==len(expected),"duplicate plan row")
    seen, urls, warnings = set(),set(),[]
    for row in observed:
        k = key(row)
        canonical = row["url"].rstrip("/")
        check(k not in seen and canonical not in urls,"duplicate observation")
        seen.add(k)
        urls.add(canonical)
        url = "https://code.byted.org/"+row["project"]+"/merge_requests/"
        check(re.fullmatch(re.escape(url)+r"[1-9]\d*/?",row["url"]), "unexpected MR URL")
        if k not in wanted:
            warnings.append([row["issue"],"UNPLANNED_OR_CHANGED",row["source"]])
        if row["target"]!=TARGET[row["repo"]]:
            warnings.append([row["issue"],"WRONG_TARGET",TARGET[row["repo"]]])
        if row["status"]!="merged":
            warnings.append([row["issue"],"NOT_MERGED",row["status"]])
        if row["mentions_issue"] is not True:
            warnings.append([row["issue"],"CHECK_LINK"])
    for k in sorted(wanted-seen):
        warnings.append([k[0],"MISSING",k[1],k[3]])
    return dict(rows=len(seen),exceptions=warnings,scope="MR snapshot only, no release or JNPM decision")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode",required=True)
    g = modes.add_parser("goals")
    g.add_argument("plan",type=Path)
    g.add_argument("--tasks",type=Path,default=Path.home()/".codex/auto-goal/tasks")
    g.add_argument("--total",required=True,type=int)
    g.add_argument("--parent",action="append",default=[])
    mr = modes.add_parser("mrs")
    mr.add_argument("plan",type=Path)
    mr.add_argument("actual",type=Path)
    args = vars(cli.parse_args())
    fn = audit if args.pop("mode")=="goals" else delivery
    try:
        out = fn(**args)
        out["status"] = "CHECK" if out["exceptions"] else "CONSISTENT"
        print(json.dumps(out,ensure_ascii=False))
        return int(bool(out["exceptions"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(json.dumps(dict(status="INVALID",reason=str(e)),ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
