"""Read-only Orca lookup across the selected T3 workspace and this checkout."""
import argparse
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace


def lookup(workspace, scope, mode, terms):
    shared = Path(__file__).resolve().parents[2] / ".agents/skills"
    project = workspace / "Project-T3/.claude/skills"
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
    return [hit for _, hit in hits[:1 if exact else 3]]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("scope", choices=["t3", "shared"])
    search = parser.add_mutually_exclusive_group(required=True)
    search.add_argument("--name")
    search.add_argument("--keywords", nargs="+")
    args = parser.parse_args()
    terms = args.keywords or [args.name]
    if not args.workspace.is_absolute() or len(terms) > 4 or not all(t.strip() for t in terms):
        parser.error("Expected an absolute workspace and one name or 1-4 keywords")
    try:
        hits = lookup(args.workspace, args.scope, "--keywords" if args.keywords else "--name", terms)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    print(json.dumps(hits, ensure_ascii=False))


if __name__ == "__main__":
    main()
