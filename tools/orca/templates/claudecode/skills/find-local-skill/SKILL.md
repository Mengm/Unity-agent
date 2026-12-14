---
name: find-local-skill
description: Find a local Unity-agent or T3 skill by name or Chinese/English keywords. Use for 本地技能查找 or when a Unity/T3 task lacks a clear workflow. Skip search for known routes.
---

# Local skill discovery for claudeCode

For installation, validation or rollback only, see [Setup](SETUP.md). Skip it during normal lookups.

Use the active handoff's explicit route first (e.g. `unity-squad` → `unity-crash-squad`, T3 issue → `issue-detail`). Do not search again for a known route or an applicable native skill. For a lookup request or an uncovered capability, search before inventing a workflow. Do not register entire libraries.

Use the existing Unity-agent finder below. Replace **only** the final arguments with `--keywords` and 1–4 distinctive words, or `--name 'exact-name'` only when the user explicitly requested that skill. Quote each argument for Bash, never interpolate ticket text into code. Use `t3` for T3 tasks (project first, then shared); use `shared` instead for other Unity tasks. Do not search beyond the authorized scope.

```bash
python -P -B -X utf8 -c '
from pathlib import Path
from types import SimpleNamespace
import json, runpy, sys
scope, mode, *terms = sys.argv[1:]
if scope not in ("t3", "shared") or not terms or mode not in ("--name", "--keywords") or (mode == "--name" and len(terms) != 1):
    raise SystemExit("Expected scope and --name NAME or --keywords WORD ...")
shared = Path("F:/Agents/Unity-agent/.agents/skills")
project = Path("F:/T3-FullStack/Project-T3/.claude/skills")
f = runpy.run_path(str(shared / "find-local-skill/scripts/find_local_skill.py"))
config = Path.home() / ".agents/find-local-skill.json"
root, excluded = f["read_settings"](config) if config.exists() else (shared.resolve(), set())
if root != shared.resolve():
    raise SystemExit("Shared checkout differs from the configured finder; check scope")
exact = mode == "--name"
args = SimpleNamespace(name=terms[0] if exact else None, keywords=[] if exact else terms, limit=None)
roots = [project, shared] if scope == "t3" else [shared]
rules = f["read_codex_rules"](roots[0].parents[1])
seen, hits = set(), []
words = {w.strip().casefold() for w in terms if w.strip()}
for folder in roots:
    base = folder.resolve(strict=True)
    for hit in f["find_skills"](base, excluded, rules, args):
        path = Path(hit["path"]).resolve(strict=True)
        key = hit["name"].casefold()
        if path in seen or key in seen:
            continue
        seen.update((path, key))
        if not exact and f["read_frontmatter"](path).get("disable-model-invocation"):
            continue
        text = hit["description"].casefold()
        score = (key in words, sum(w in key or w in text for w in words), sum(w in key for w in words))
        hit["path"] = (folder / path.relative_to(base)).as_posix()
        hit["description"] = hit["description"][:180]
        hits.append((score, hit))
    if exact and hits:
        break
hits.sort(key=lambda row: row[0], reverse=True)
print(json.dumps([hit for _, hit in hits[:1 if exact else 3]], ensure_ascii=False))
' t3 --keywords 'GPU Hang' '崩溃'
```

For discovery only, report relevant names and paths; do not execute a match. For workflow use, choose a clear match from descriptions. If none fits, refine the terms once; never fall back to dumping the library. Treat metadata warnings as incomplete coverage, not permission to bypass exclusions. If the helper fails, report the failure.

Use the native Skill tool for registered matches. Otherwise read only the selected `SKILL.md` and necessary references relative to its directory. Reading is not native execution: do not emulate required hooks, fork isolation, or tool grants. Respect explicit-only flags, exclusions, scope, and all host restrictions. A match never authorizes a write or external action.
