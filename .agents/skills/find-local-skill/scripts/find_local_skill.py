"""Find enabled skills in the local Unity-agent checkout."""

import argparse
import json
import os
import re
import sys
import tomllib
from pathlib import Path

try:
    import yaml
except ModuleNotFoundError as error:
    if error.name != "yaml":
        raise
    # Sandboxed interpreters may not see packages in the user site directory.
    # Use only a deliberately provisioned user location, never the workspace.
    deps = Path.home() / ".agents" / "find-local-skill-deps"
    if not (deps / "yaml" / "__init__.py").is_file():
        sys.exit(f"find-local-skill requires PyYAML in this interpreter or in {deps}.")
    sys.path.append(str(deps))
    try:
        import yaml
    finally:
        sys.path.pop()


def read_settings(path: Path) -> tuple[Path, set[str]]:
    try:
        settings = json.loads(path.read_text(encoding="utf-8-sig"))
        repository = Path(settings["repository"]).expanduser()
        excluded = settings.get("excluded_names", [])
        if not repository.is_absolute():
            raise ValueError("repository must be an absolute path")
        if not isinstance(excluded, list) or not all(isinstance(name, str) for name in excluded):
            raise ValueError("excluded_names must be a list of skill names")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"Configure the local skill repository in {path}") from error

    skill_root = (repository / ".agents" / "skills").resolve()
    if not skill_root.is_dir():
        raise ValueError(f"Skill directory not found: {skill_root}")
    return skill_root, {name.casefold() for name in excluded}


def read_codex_rules(cwd: Path) -> list[dict]:
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    configs = [codex_home / "config.toml"]
    ancestors = (cwd, *cwd.parents)
    for depth, ancestor in enumerate(ancestors):
        if (ancestor / ".git").exists():
            configs.extend(path / ".codex" / "config.toml" for path in reversed(ancestors[:depth + 1]))
            break
    else:
        configs.append(cwd / ".codex" / "config.toml")

    rules = []
    for config in configs:
        if config.is_file():
            try:
                with config.open("rb") as stream:
                    rules.extend(tomllib.load(stream).get("skills", {}).get("config", []))
            except (OSError, tomllib.TOMLDecodeError) as error:
                raise ValueError(f"Could not read skill settings in {config}") from error
    return rules


def is_enabled(name: str, path: Path, rules: list[dict]) -> bool:
    enabled = True
    for rule in rules:
        if "name" in rule:
            matches = isinstance(rule["name"], str) and rule["name"].casefold() == name.casefold()
        else:
            selector = rule.get("path")
            matches = False
            if isinstance(selector, str):
                selected = Path(selector).expanduser().resolve()
                # Old checkout paths may still appear in per-user exclusions.
                repo = path.parents[3]
                matches = selected == path or any(
                    selected == repo / host / "skills" / path.parent.name / "SKILL.md"
                    for host in (".claude", ".codex")
                )
        if matches and isinstance(rule.get("enabled"), bool):
            enabled = rule["enabled"]
    return enabled


def read_frontmatter(path: Path) -> dict:
    with path.open(encoding="utf-8-sig") as stream:
        if stream.readline().rstrip("\r\n") != "---":
            return {}
        lines = []
        for line in stream:
            if line.rstrip("\r\n") == "---":
                try:
                    return yaml.safe_load("".join(lines)) or {}
                except yaml.scanner.ScannerError as error:
                    # Some project descriptions contain literal "file: " etc.
                    # Repair only a single plain description, never policy fields.
                    mark = error.problem_mark
                    if not mark or mark.line >= len(lines):
                        raise
                    line = lines[mark.line]
                    match = re.fullmatch(r"description:[ \t]+([\w].*)", line.rstrip("\r\n"))
                    if not match or line[mark.column:mark.column + 2] != ": ":
                        raise
                    lines[mark.line] = "description: " + json.dumps(match[1]) + "\n"
                    return yaml.safe_load("".join(lines)) or {}
            lines.append(line)
    return {}


def keywords(words):
    return {part.strip().casefold() for word in words or []
            for part in re.split("[、，]", word) if part.strip()}


def implicit_allowed(metadata, path):
    if metadata.get("disable-model-invocation"):
        return False
    interface = path.parent / "agents" / "openai.yaml"
    if not interface.is_file():
        return True
    config = yaml.safe_load(interface.read_text(encoding="utf-8-sig")) or {}
    allowed = config.get("policy", {}).get("allow_implicit_invocation", True)
    if not isinstance(allowed, bool):
        raise ValueError("Invalid invocation policy")
    return allowed


def find_skills(root: Path, excluded: set[str], rules: list[dict], args: argparse.Namespace,
                fallback: Path | None = None) -> list[dict]:
    requested = args.name.removeprefix("$").casefold() if args.name else None
    terms = keywords(args.keywords)
    # Reserve names before filtering. A shadowed copy cannot supply extra keywords
    # or revive an excluded, explicit-only or unreadable shared entry.
    seen, blocked, ranked = set(), excluded | {"find-local-skill"}, []
    for priority, folder in enumerate([root, fallback] if fallback else [root]):
        base = folder.resolve(strict=True)
        for entry in sorted(base.glob("*/SKILL.md")):
            key = entry.parent.name.casefold()
            try:
                path = entry.resolve(strict=True)
                if not path.is_relative_to(base):
                    continue
                metadata = read_frontmatter(path)
                name = metadata.get("name")
                description = metadata.get("description")
                if not isinstance(name, str) or not name.strip():
                    raise ValueError
                key = name.casefold()
                if not is_enabled(name, path, rules):
                    blocked.add(key)
                if key in seen or path in seen:
                    continue
                seen.update((key, path))
                if not isinstance(description, str) or not description.strip():
                    raise ValueError
                if key in blocked or (requested and key != requested):
                    continue
                matches = 1
                if not requested:
                    text = description.casefold()
                    matches = sum(word in key or word in text for word in terms)
                    if not matches or not implicit_allowed(metadata, path):
                        continue
            except (OSError, ValueError, yaml.YAMLError, AttributeError):
                seen.add(key)
                print(f"Skipped unreadable skill metadata (coverage incomplete): {entry}", file=sys.stderr)
                continue
            # Break ties within a library using standalone identifiers. An
            # acronym embedded in another identifier still matches as before.
            tokens = set(re.findall(r"[a-z0-9_]+", key + " " + description.casefold()))
            score = (key not in terms, -matches, -sum(word in key for word in terms),
                     priority, -len(terms & tokens), name)
            hit = {"name": name, "description": description, "path": str(folder / path.relative_to(base))}
            ranked.append((score, key, hit))

    ranked.sort(key=lambda row: row[0])
    return [hit for _, key, hit in ranked if key not in blocked][:args.limit]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    search = parser.add_mutually_exclusive_group(required=True)
    search.add_argument("--name", help="Exact name explicitly requested by the user")
    search.add_argument("--keywords", nargs="+", help="Distinctive words from the requested task")
    parser.add_argument("--config", type=Path, help="Override the user settings file")
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=5, metavar="1-10")
    args = parser.parse_args()
    try:
        settings = args.config or Path.home() / ".agents" / "find-local-skill.json"
        if args.config is not None or settings.exists():
            root, excluded = read_settings(settings)
        else:
            root = Path(__file__).resolve().parents[2]
            if root.name != "skills" or root.parent.name != ".agents" or not (root.parent.parent / ".git").exists():
                raise ValueError(f"Configure the local skill repository in {settings}")
            excluded = set()
        rules = read_codex_rules(Path.cwd())
        results = find_skills(root, excluded, rules, args)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
