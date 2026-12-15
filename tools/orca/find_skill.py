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
    if not exact and not 1 <= len(f["keywords"](terms)) <= 4:
        raise ValueError("Expected 1-4 keywords")
    args = SimpleNamespace(name=terms[0] if exact else None, keywords=[] if exact else terms,
                           limit=1 if exact else 3)
    fallback = project if scope == "t3" else None
    rules = f["read_codex_rules"]((fallback or shared).parents[1])
    hits = f["find_skills"](shared, excluded, rules, args, fallback=fallback)
    for hit in hits:
        hit["path"] = Path(hit["path"]).as_posix()
        hit["description"] = hit["description"][:180]
    return hits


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
