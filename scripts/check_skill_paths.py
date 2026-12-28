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


def check_readme_index(root):
    readme = root / "README.md"
    if not readme.is_file():
        return []
    problems = []
    text = readme.read_text(encoding="utf-8-sig")
    installed = {p.parent.name for p in root.glob("*/SKILL.md")}
    listed = set(re.findall(r"\]\(([\w.-]+)/SKILL\.md\)", text))
    if listed != installed:
        missing = sorted(installed - listed)
        extra = sorted(listed - installed)
        if missing:
            problems.append(f"README.md missing skills: {', '.join(missing)}")
        if extra:
            problems.append(f"README.md lists absent skills: {', '.join(extra)}")
    summary = re.findall(r"^\| \[[^\]]+\]\(#([\w-]+)\) \| (\d+) \|$", text, re.M)
    headline = re.search(r"共 \*\*(\d+) 个 skill，(\d+) 类用途\*\*", text)
    if headline:
        declared_total, declared_cats = int(headline.group(1)), int(headline.group(2))
        if declared_total != len(installed):
            problems.append(f"README.md headline skill count {declared_total} != actual {len(installed)}")
        if summary and declared_cats != len(summary):
            problems.append(f"README.md headline category count {declared_cats} != table rows {len(summary)}")
    if summary:
        sections = {}
        for part in re.split(r"\n(?=<a id=\")", text):
            m = re.match(r'<a id="([\w-]+)"></a>', part)
            if m:
                sections[m.group(1)] = re.findall(r"^\| \[([\w.-]+)\]\(\1/SKILL\.md\) \|", part, re.M)
        table_sum = 0
        for cat, count_str in summary:
            declared = int(count_str)
            table_sum += declared
            actual = len(sections.get(cat, []))
            if declared != actual:
                problems.append(f"README.md category #{cat} count {declared} != actual {actual}")
        if table_sum != len(installed):
            problems.append(f"README.md category sum {table_sum} != actual {len(installed)}")
    return problems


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
    problems.extend(check_readme_index(root))
    return problems


def raise_error(error):
    raise error


if __name__ == "__main__":
    errors = check()
    if errors:
        sys.exit("\n".join(errors))
    print(f"Path checks passed for {len(list(SKILLS.glob('*/SKILL.md')))} skills.")
