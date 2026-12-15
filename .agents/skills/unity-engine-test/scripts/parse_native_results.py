"""Parse Unity NativeTests console output. A standalone replay is not a candidate run."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


def parse(path, exit_code, suite, repeat=1, expected=(), pid=None):
    if not suite.strip() or repeat < 1:
        raise ValueError("Expected a suite filter and positive repeat count")
    pending, passed, failed = Counter(), Counter(), Counter()
    issues = set()
    finished = False
    observed_pid = pid
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            line = line.strip()
            if re.fullmatch(r"[1-9][0-9]* failures?!", line):
                issues.add("console reports failures")
            if line == "All Tests Finished":
                if finished:
                    issues.add("multiple runs")
                finished = True
            if not line.startswith("##utp:"):
                continue
            try:
                event = json.loads(line[6:])
                if event["type"] != "TestStatus":
                    continue
                name = event["name"]
                if (event["version"] != 2 or not isinstance(name, str) or not name
                        or not isinstance(event["processId"], int) or finished):
                    raise ValueError
                if observed_pid is None:
                    observed_pid = event["processId"]
                if observed_pid != event["processId"]:
                    issues.add("process mismatch")
                if suite not in name:
                    issues.add("unexpected test filter")
                if event["phase"] == "Begin":
                    if pending[name]:
                        issues.add("overlapping test events")
                    pending[name] += 1
                elif event["phase"] == "End":
                    if pending[name] < 1:
                        issues.add("end without begin")
                    pending[name] -= 1
                    if event["state"] == 4:
                        passed[name] += 1
                    elif event["state"] == 5:
                        failed[name] += 1
                    else:
                        issues.add("unsupported or skipped result")
                else:
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                issues.add("malformed or unsupported event")
    if not finished or any(pending.values()):
        issues.add("incomplete run")
    counts = passed + failed
    if not counts or any(n != repeat for n in counts.values()):
        issues.add("empty or unexpected execution count")
    if set(expected) - counts.keys():
        issues.add("required cases missing")
    if exit_code != 0:
        issues.add(f"process exit {exit_code}")
    status = "FAIL" if failed else "INCONCLUSIVE" if issues else "PASS"
    return {"status": status, "suite": suite, "repeat": repeat, "exit_code": exit_code,
            "pid": observed_pid, "passed": passed.total(), "failed": failed.total(),
            "failures": dict(failed), "counts": dict(counts), "issues": sorted(issues)}


def add_filter(parser):
    parser.add_argument("--suite", required=True)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--expect", action="append", default=[], help="Required full test name, repeatable")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("log", type=Path)
    cli.add_argument("--exit-code", type=int, required=True)
    add_filter(cli)
    args = cli.parse_args()
    result = parse(args.log, args.exit_code, args.suite, args.repeat, args.expect)
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
