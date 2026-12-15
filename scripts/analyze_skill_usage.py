"""Offline Claude Code JSONL skill usage. Only print aggregate counts and skill names."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

ENTRY = re.compile(r"(?:^|/)skills/([\w.-]+)/SKILL\.md$", re.IGNORECASE)
NAME = re.compile(r"[\w.:-]+")
SCRIPT = re.compile(r"(?:^|/)skills/([\w.-]+)/scripts/", re.IGNORECASE)


def analyze(path):
    seen, outcomes = {}, {}
    invalid = 0
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                invalid += 1
                continue
            if not isinstance(row, dict) or row.get("type") not in ("assistant", "user"):
                continue
            message = row.get("message")
            blocks = message.get("content") if isinstance(message, dict) else None
            if not isinstance(blocks, list):
                continue
            for item in blocks:
                if not isinstance(item, dict):
                    continue
                if row["type"] == "user" and item.get("type") == "tool_result":
                    outcomes[item.get("tool_use_id")] = "error" if item.get("is_error") else "ok"
                if row["type"] != "assistant" or item.get("type") != "tool_use":
                    continue
                key = item.get("id")
                if not key or not isinstance(item.get("input"), dict):
                    invalid += 1
                    continue
                if key in seen:
                    continue
                tool, args = item.get("name"), item["input"]
                skill = None
                mentions = set()
                if tool == "Read":
                    match = ENTRY.search(str(args.get("file_path", "")).replace("\\", "/"))
                    if match:
                        skill = match.group(1)
                elif tool == "Skill":
                    name = args.get("skill")
                    if isinstance(name, str) and NAME.fullmatch(name):
                        skill = name
                elif tool == "Bash":
                    mentions = set(SCRIPT.findall(str(args.get("command", "")).replace("\\", "/")))
                seen[key] = (tool, skill, mentions)

    reads, calls, scripts, incomplete = Counter(), Counter(), Counter(), Counter()
    for key, (tool, name, mentions) in seen.items():
        if name:
            if outcomes.get(key) != "ok":
                incomplete[outcomes.get(key, "unknown")] += 1
            else:
                (reads if tool == "Read" else calls)[name] += 1
        scripts.update(mentions)
    loads = reads + calls
    return {"tool_calls": len(seen), "entry_reads": reads, "skill_calls": calls,
            "extra_loads": {k: v - 1 for k, v in loads.items() if v > 1},
            "script_mentions": scripts, "unconfirmed_loads": incomplete, "invalid_rows": invalid}


def report(paths):
    if len(set(p.resolve() for p in paths)) != len(paths):
        raise ValueError("Provide each session only once")
    sessions = [analyze(p) for p in paths]
    names = {name for s in sessions for kind in ("entry_reads", "skill_calls") for name in s[kind]}
    return {"distinct_entries": len(names), "sessions": sessions}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sessions", type=Path, nargs="+", help="Main JSONL then one JSONL per agent")
    print(json.dumps(report(parser.parse_args().sessions), ensure_ascii=False, indent=2, sort_keys=True))
