"""Rebuild the portable Unity squads components, integrity manifest and release ZIP."""

import hashlib
import stat
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo


ENGINE = "unity-engine-squad"
MANIFEST = ENGINE + "/MANIFEST.sha256"
COMPONENTS = ENGINE + "/assets/components.zip"
TEAMS = ("engine", "bugfix", "crash", "performance")


SPECIALISTS = {
    "unity-plan-researcher": ("unity-source-research", "rdc-cli"),
    "unity-reviewer": ("unity-plan-review", "unity-code-review", "codebase-design"),
}
# Keep the portable package narrow. Never collect local caches or unlisted files.
ACP_FILES = {
    "unity-source-research": ("SKILL.md",),
    "unity-plan-review": ("SKILL.md",),
    "unity-code-review": ("SKILL.md", *("references/p4-review/" + n + ".md" for n in
                         ("csharp-checklist", "flowchart-data-checklist", "lua-checklist", "review-principles"))),
    "rdc-cli": ("SKILL.md", "references/commands-quick-ref.md"),
    "codebase-design": ("SKILL.md", "DEEPENING.md", "DESIGN-IT-TWICE.md", "agents/openai.yaml"),
}


def archive(files):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as output:
        for name, data in sorted(files.items()):
            item = ZipInfo(name)  # Fixed timestamp for reproducible builds.
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            output.writestr(item, data, compress_type=ZIP_DEFLATED)
    return buffer.getvalue()


def components(path, roles, render):
    # Preserve only non-role resources. Never use packaged agents as generation input.
    files = {}
    try:
        with ZipFile(path) as previous:
            for item in previous.infolist():
                name = item.filename
                if name.startswith(("codex/agents/", "claude/agents/", "agy/agents/", "agy/skills/")):
                    continue
                valid = name.startswith(("agy/", "source/")) or name == "codex/unity-squad.config.toml"
                if (not valid or name in files or ".." in name.split("/") or "\\" in name
                        or ":" in name or item.is_dir() or stat.S_ISLNK(item.external_attr >> 16)):
                    raise ValueError(f"Unexpected component: {name}")
                files[name] = previous.read(item)
    except BadZipFile as error:
        raise ValueError(f"Invalid components archive: {path}") from error
    for name, (meta, body) in roles.items():
        for client, suffix in (("codex", "toml"), ("claude", "md")):
            content = render(meta, body, client, user=False, portable=True)
            files[f"{client}/agents/{name}.{suffix}"] = content.encode("utf-8")
    skills = path.parents[2]
    for name in SPECIALISTS:
        src = skills.parent / "agents/antigravity" / (name + ".md")
        files[f"agy/agents/{name}.md"] = src.read_text(encoding="utf-8-sig").encode()
    for name, entries in ACP_FILES.items():
        for entry in entries:
            src = skills / name / entry
            if src.resolve() != src.absolute():
                raise ValueError(f"Linked ACP source: {src}")
            files[f"agy/skills/{name}/{entry}"] = src.read_text(encoding="utf-8-sig").encode()
    return archive(files)


def outputs(root, roles, render, release):
    # The manifest is the distribution allowlist. Never scan user data, caches or runs.
    manifest = root / MANIFEST
    assets = root / COMPONENTS
    files = {}
    entries = {f"unity-{team}-squad" for team in TEAMS}
    allowed = entries | {"unity-squad-core"}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        _, name = line.split("  ", 1)
        path = root / name
        if (name.split("/")[0] not in allowed or name in files or name == MANIFEST
                or "\\" in name or ":" in name or path.resolve() != path.absolute()
                or not path.resolve().is_relative_to(root)):
            raise ValueError(f"Invalid distribution entry: {name}")
        files[name] = components(assets, roles, render) if name == COMPONENTS else path.read_bytes()
    required = {f"{team}/{entry}" for team in entries for entry in ("SKILL.md", "agents/openai.yaml", "workflow.json", "references/workflow.md")}
    required.update("unity-squad-core/scripts/"+name+".py" for name in ("squad", "workflow", "candidate", "lifecycle", "runtime", "acp", "antigravity", "memory_check", "orca_dispatch", "bot_bridge"))
    required.update({"unity-squad-core/references/contracts.md","unity-squad-core/references/orca.md", ENGINE+"/scripts/squad.py"})
    missing = (required | {COMPONENTS, ENGINE + "/scripts/setup.py"}) - files.keys()
    if missing:
        raise ValueError(f"Missing distribution entries: {sorted(missing)}")
    files[MANIFEST] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    yield assets, files[COMPONENTS]
    yield manifest, files[MANIFEST]
    if release is not None:
        path = Path(release).expanduser().absolute()
        if path.suffix.lower() != ".zip" or path.resolve().is_relative_to(root):
            raise ValueError("Choose a release ZIP outside the skills directory")
        yield path, archive(files)
