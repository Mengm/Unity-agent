"""Check, install or repair Windows junctions for the four Unity clients."""

import argparse
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys

import install_bot_skill

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents/skills"
USER_SKILLS = ("bytedance-auth", "bytedance-codebase", "find-local-skill", "goal-setter")
CODEX_SKILLS = (
    "auto-goal", "jnpm-close-fix", "t3-batch-audit", "t3-proof-replay",
    "tai-camera-validate", "tai-validate", "verification-harness",
)
RETIRED = {"unity-squad", "unity-squad-core", "unity-crash-squad", "unity-performance-squad",
           "unity-bugfix-squad", "unity-engine-squad"}


def linked(path):
    return os.path.lexists(path) and bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def matches(path, target):
    return linked(path) and path.is_dir() and path.resolve() == target and (
        path.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
    )


def file_matches(path, target):
    return (linked(path) and path.is_symlink() and path.is_file()
            and path.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_SYMLINK
            and path.resolve() == target.resolve())


def codex_skill(target):
    return target.parent == SKILLS and target.name in CODEX_SKILLS


def same_link(path, target):
    if codex_skill(target):
        return path.is_symlink() and path.is_dir() and path.resolve() == target
    return matches(path, target) if target.is_dir() else file_matches(path, target)


def clients(home):
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser().absolute()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude").expanduser().absolute()
    gemini = home / ".gemini"
    return codex, claude, gemini


def skill_dirs(home):
    _, claude, gemini = clients(home)
    return home / ".agents/skills", claude / "skills", gemini / "config/skills"


def claude_agents(home):
    """Link only the verified Claude roster, never the project or user skill directories."""
    import generate_agents as gen

    source = ROOT / ".claude/agents"
    expected = {name + ".md": gen.render(meta, body, "claude", False)
                for name, (meta, body) in gen.read_roles().items()}
    expected.update(gen.claude_readonly(name) for name in gen.CLAUDE_READONLY)
    if not source.is_dir() or source.resolve() != source:
        raise ValueError(f"Missing or redirected Claude agents: {source}")
    extra = {entry.name for entry in source.iterdir()} - expected.keys()
    if extra:
        raise ValueError(f"Unexpected files in Claude agent directory: {sorted(extra)}")
    for name, content in expected.items():
        path = source / name
        if linked(path) or not path.is_file() or path.read_text(encoding="utf-8-sig") != content:
            raise ValueError(f"Missing or outdated role: {path}. Run scripts/generate_agents.py first.")
    _, claude, _ = clients(home)
    print(f"Verified {len(expected)} project roles in {source}. Target: {claude / 'agents'}")
    return [(claude / "agents", source)]


def profiles(home):
    """User-level instruction files for each client, linked back to this repository."""
    codex, claude, gemini = clients(home)
    return [
        (claude / "CLAUDE.md", ROOT / ".claude/CLAUDE.md"),
        (codex / "AGENTS.md", ROOT / ".codex/AGENTS.md"),
        (gemini / "GEMINI.md", ROOT / ".gemini/GEMINI.md"),
        (gemini / "config/GEMINI.md", ROOT / "antigravity/GEMINI.md"),
    ]


def layout(home):
    codex, claude, gemini = clients(home)
    for client, dest in ((".codex", codex), (".claude", claude), (".gemini", gemini),
                         ("antigravity", gemini / "config")):
        yield dest / "agents", ROOT / client / "agents"
    yield ROOT / ".claude/skills", SKILLS
    yield from profiles(home)
    for name in CODEX_SKILLS:
        if not (SKILLS / name / "SKILL.md").is_file():
            raise ValueError(f"Missing required skill: {name}")
        yield codex / "skills" / name, SKILLS / name
    for name in USER_SKILLS:
        if not (SKILLS / name / "SKILL.md").is_file():
            raise ValueError(f"Missing required skill: {name}")
        for dest in skill_dirs(home):
            yield dest / name, SKILLS / name


def owned_skill_link(dst, src):
    # Retired source directories may already be absent after a Git update.
    if src.name not in RETIRED:
        return matches(dst, src) and (src / "SKILL.md").is_file()
    if not linked(dst) or dst.lstat().st_reparse_tag != stat.IO_REPARSE_TAG_MOUNT_POINT:
        return False
    return Path(os.readlink(dst).removeprefix("\\\\?\\")) == src


def obsolete(home, pairs):
    """Only retire same-name junctions owned by this checkout, including old Codex aliases."""
    keep = {dst for dst, _ in pairs}
    codex, _, _ = clients(home)
    for folder in dict.fromkeys((*skill_dirs(home), codex / "skills")):
        if not folder.is_relative_to(home) or folder.is_relative_to(ROOT) or folder.resolve() != folder:
            raise ValueError(f"Unsafe or redirected skill directory: {folder}")
        if folder.is_dir():
            for dst in sorted(folder.iterdir()):
                src = SKILLS / dst.name
                if dst not in keep and owned_skill_link(dst, src):
                    yield dst, src


def inspect(home, pairs):
    seen = set()
    for dst, src in pairs:
        if dst in seen:
            raise ValueError(f"Duplicate destination: {dst}")
        seen.add(dst)
        if not (src.is_dir() or src.is_file()) or src.resolve() != src or not src.is_relative_to(ROOT):
            raise ValueError(f"Missing or redirected source: {src}")
        if dst.parent.resolve() != dst.parent or (dst != ROOT / ".claude/skills" and
                (not dst.is_relative_to(home) or dst.is_relative_to(ROOT))):
            raise ValueError(f"Unsafe or redirected destination: {dst}")
        if same_link(dst, src):
            continue
        exists = os.path.lexists(dst)
        if exists and not linked(dst):
            if src.is_dir():
                if not dst.is_dir() or dst == ROOT / ".claude/skills":
                    raise ValueError(f"Unexpected object: {dst}")
                if dst.name == "agents":
                    unknown = {p.name for p in dst.iterdir()} - {p.name for p in src.iterdir()}
                    if unknown:
                        raise ValueError(f"Preserve unrelated agents in {dst}: {sorted(unknown)}")
            elif not dst.is_file():
                raise ValueError(f"Unexpected object: {dst}")
        yield dst, src, exists


def install(home, plan, retire=()):
    from _winapi import CreateJunction
    backup = home / ("Unity-agent-links-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    if os.path.lexists(backup) or backup.resolve() != backup:
        raise ValueError(f"Unsafe backup: {backup}")
    done = []
    moved = []
    try:
        validated = []
        for dst, src in retire:
            if (dst.parent.resolve() != dst.parent or not dst.is_relative_to(home)
                    or dst.is_relative_to(ROOT) or not owned_skill_link(dst, src)):
                raise ValueError(f"Junction changed: {dst}")
            validated.append((dst, src, os.readlink(dst)))
        retiring = {dst for dst, _, _ in validated}
        # A link pointing at another retiring link must move first, while the target still resolves.
        validated.sort(key=lambda item: Path(item[2].removeprefix("\\\\?\\")) in retiring, reverse=True)
        for dst, src, target in validated:
            if os.readlink(dst) != target:
                raise ValueError(f"Junction changed: {dst}")
            saved = backup / dst.relative_to(home)
            saved.parent.mkdir(parents=True, exist_ok=True)
            if saved.parent.resolve() != saved.parent:
                raise ValueError(f"Redirected backup: {saved}")
            dst.rename(saved)
            moved.append((dst, saved))
            if os.readlink(saved) != target:
                raise ValueError(f"Failed backup verification: {saved}")
        for dst, src, exists in plan:
            if list(inspect(home, [(dst, src)])) != [(dst, src, exists)]:
                raise ValueError(f"Destination changed: {dst}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            saved = None
            if exists:
                saved = backup / dst.relative_to(home)
                saved.parent.mkdir(parents=True, exist_ok=True)
                if saved.parent.resolve() != saved.parent:
                    raise ValueError(f"Redirected backup: {saved}")
                dst.rename(saved)
            done.append((dst, src, saved))
            if codex_skill(src):
                os.symlink(src, dst, target_is_directory=True)
            elif src.is_dir():
                CreateJunction(str(src), str(dst))
            else:
                os.symlink(str(src), str(dst))
            if not same_link(dst, src):
                raise ValueError(f"Failed verification: {dst}")
    except BaseException:
        for dst, src, saved in reversed(done):
            if same_link(dst, src):
                if src.is_dir():
                    dst.rmdir()  # Unlink the directory link only. Never recurse into its target.
                else:
                    dst.unlink()
            if saved and not os.path.lexists(dst):
                saved.rename(dst)
        for dst, saved in reversed(moved):
            if not os.path.lexists(dst):
                saved.rename(dst)
        raise
    if backup.exists():
        print("Backups:", backup)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--install", "--repair", action="store_true")
    modes.add_argument("--check-bot", action="store_true", help="Check the live Orca Bot and its finder")
    parser.add_argument("--claude-agents", action="store_true", help="Only link the Claude Code custom agents")
    parser.add_argument("--with-bot", action="store_true", help="Also configure the existing Orca Bot in Claude-only mode")
    parser.add_argument("--adopt", action="store_true", help="Back up reviewed conflicts before linking")
    args = parser.parse_args(argv)
    if os.name != "nt":
        parser.error("Windows junctions require Windows")
    if args.claude_agents and args.adopt:
        parser.error("Claude-only setup does not replace existing directories")
    home = Path.home().resolve()
    if args.check_bot:
        install_bot_skill.plan(home, check_bot=True)
        return 0
    pairs = claude_agents(home) if args.claude_agents else list(layout(home))
    plan = list(inspect(home, pairs))
    retire = [] if args.claude_agents else list(obsolete(home, pairs))
    conflicts = [dst for dst, _, exists in plan if exists]
    print(f"{len(pairs)} links, {len(plan)} to change, {len(conflicts)} conflicts, {len(retire)} to archive")
    bot = install_bot_skill.plan(home) if args.with_bot or not args.claude_agents else None
    if not args.install:
        for dst, src, exists in plan:
            print("Conflict" if exists else "Missing", dst, "->", src)
        for dst, src in retire:
            print("Archive", dst, "->", src)
        return int(args.check and bool(plan or retire or (bot and bot.state() != "Current")))
    if conflicts and args.claude_agents:
        raise ValueError(f"Existing Claude agents left unchanged. Review and back up {conflicts[0]} first.")
    if conflicts and not args.adopt:
        raise ValueError("Review --dry-run before using --adopt: " + ", ".join(map(str, conflicts)))
    install(home, plan, retire)
    if list(inspect(home, pairs)) or (not args.claude_agents and list(obsolete(home, pairs))):
        raise ValueError("Post-install verification failed")
    if bot:
        bot.install()
    print("Verified Claude Code agent junction." if args.claude_agents else "Verified all four clients.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError, sqlite3.Error, subprocess.SubprocessError, KeyError, TypeError) as error:
        sys.exit(str(error))
