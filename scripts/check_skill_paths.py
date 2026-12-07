"""Detect machine-specific paths and broken parent links without printing file contents."""

import os
import re
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / ".agents" / "skills"
IGNORE_DIRS = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache"}
# Avoid URLs, regex escapes such as \d:\d, and non-filesystem API routes.
LOCAL = re.compile(
    r"(?<![\w\\])[A-Za-z]:(?:\\|/(?!/))"
    r"|(?<![\w/])/(?:Users|home|Volumes|mnt)/[\w.-]+/"
    r"|(?<![\\\w])\\\\[\w.-]+\\(?!\\)[\w$.-]+"
)
LEGACY = re.compile(r"""(?:~|[$%][\w:{}]+%?)[\\/]\.(?:claude|codex)[\\/]skills[\\/][\w-]+[\\/](?:scripts|bin)[\\/]""", re.I)
PARENT_LINK = re.compile(r"\]\((\.\./[^)#\s]+)(?:#[^)]*)?\)")


def check(root=SKILLS):
    problems = []
    if not any(root.glob("*/SKILL.md")):
        return ["No skill entries found"]
    for directory, dirs, names in os.walk(root, onerror=raise_error):
        dirs[:] = sorted(set(dirs) - IGNORE_DIRS)
        for name in sorted(names):
            path = Path(directory) / name
            if name == "cookies.json" or name.endswith(".cookie.txt") or path.suffix.lower() in {
                ".pyc", ".exe", ".dll", ".zip", ".png", ".jpg", ".pdf",
            }:
                continue
            relative = path.relative_to(root).as_posix()
            for number, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
                location = f"{relative}:{number}"
                if LOCAL.search(line):
                    problems.append(f"{location} machine-specific path")
                if LEGACY.search(line):
                    problems.append(f"{location} resolve the script from its SKILL.md")
                if path.suffix.lower() == ".md":
                    for target in PARENT_LINK.findall(line):
                        if not (path.parent / target).exists():
                            problems.append(f"{location} broken parent link: {target}")
    return problems


def raise_error(error):
    raise error


if __name__ == "__main__":
    errors = check()
    if errors:
        sys.exit("\n".join(errors))
    print(f"Path checks passed for {len(list(SKILLS.glob('*/SKILL.md')))} skills.")
