"""Install only the dual-library finder for the configured local Orca Claude Bot."""
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "tools/orca/templates/claudecode/skills/find-local-skill"
ADAPTER = ROOT / "tools/jnpm-adapter"


def bot_home(home, name, bot_id=None):
    bots = home / ".orca/bots"
    matches = []
    for config in bots.glob("*/bot.json"):
        info = json.loads(config.read_text(encoding="utf-8-sig"))
        if info.get("name") == name:
            matches.append((config, info))
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError(f"Ambiguous Orca Bot name: {name}")
    config, info = matches[0]
    if (config.resolve() != config or info.get("agent") != "claude" or not info.get("id")
            or (bot_id is not None and info["id"] != bot_id)):
        raise ValueError(f"Expected a matching local Claude Bot: {config}")
    return config.parent


def command(workspace):
    return [Path(sys.executable).as_posix(), "-P", "-B", "-X", "utf8",
            (ROOT / "tools/orca/find_skill.py").as_posix(), "--workspace", workspace.as_posix()]


def render(workspace):
    template = (TEMPLATE / "SKILL.md").read_text(encoding="utf-8")
    if template.count("{{FINDER_COMMAND}}") != 1:
        raise ValueError(f"Invalid finder template: {TEMPLATE}")
    return {"SKILL.md": template.replace("{{FINDER_COMMAND}}", shlex.join(command(workspace))),
            "SETUP.md": (TEMPLATE / "SETUP.md").read_text(encoding="utf-8")}


def probe(workspace):
    for scope, name, root in (("shared", "jnpm-cli", ROOT / ".agents/skills"),
                              ("t3", "download-run-pc-zip", ROOT / ".agents/skills"),
                              ("t3", "issue-detail", workspace / "Project-T3/.claude/skills")):
        result = subprocess.run([*command(workspace), scope, "--name", name],
                                stdout=subprocess.PIPE, encoding="utf-8", timeout=60)
        if result.returncode:
            raise ValueError(f"Orca finder failed for {scope}")
        hits = json.loads(result.stdout)
        if len(hits) != 1 or Path(hits[0]["path"]) != root / name / "SKILL.md":
            raise ValueError(f"Expected {scope} lookup for {name} in {root}. Check paths and exclusions.")


@dataclass
class BotSkill:
    bot: Path
    files: dict[str, str]

    @property
    def target(self):
        return self.bot / "skills/find-local-skill"

    def state(self):
        dst = self.target
        if dst.resolve() != dst or dst.is_symlink():
            raise ValueError(f"Refusing redirected Bot skill: {dst}")
        if not dst.exists():
            return "Install"
        if not dst.is_dir() or any(p.name not in self.files or not p.is_file() or p.resolve() != p
                                   for p in dst.iterdir()):
            raise ValueError(f"Review unexpected files before replacing {dst}")
        if all((dst / k).is_file() and (dst / k).read_text(encoding="utf-8") == v
               for k, v in self.files.items()):
            return "Current"
        return "Back up and update"

    def install(self):
        state = self.state()
        if state == "Current":
            return
        dst = self.target
        dst.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.bot, prefix=".finder-") as temp:
            staged = Path(temp) / dst.name
            staged.mkdir()
            for key, value in self.files.items():
                (staged / key).write_text(value, encoding="utf-8", newline="\n")
            if self.state() != state:
                raise ValueError(f"Bot skill changed during install: {dst}")
            saved = None
            if dst.exists():
                saved = self.bot / ("find-local-skill-backup-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
                dst.rename(saved)
                print("Bot skill backup:", saved)
            try:
                staged.rename(dst)
                if self.state() != "Current":
                    raise ValueError(f"Bot skill verification failed: {dst}")
            except BaseException:
                if not staged.exists():
                    dst.rename(staged)
                if saved:
                    saved.rename(dst)
                raise
        print("Verified Orca Bot skill:", dst)


def plan(home, *, check_bot=False):
    # Follow the same workspace selection and Bot identity as the JNPM adapter.
    sys.path.insert(0, str(ADAPTER))
    try:
        import orca_host
    finally:
        sys.path.pop(0)
    status = orca_host.main(["check"]) if check_bot else None
    name = status["name"] if status else os.environ.get("JNPM_ORCA_BOT") or orca_host.BOT
    bot = bot_home(home, name, status["bot"] if status else None)
    if not bot:
        if check_bot or os.environ.get("JNPM_ORCA_BOT"):
            raise ValueError(f"Missing local Claude Bot {name} in ~/.orca/bots. Check JNPM_ORCA_BOT.")
        print("No local Orca Bot named", name, "- skipping finder. Set JNPM_ORCA_BOT for a custom name.")
        return None
    workspace = Path(status["workspace"]) if status else orca_host.workspace()
    skill = BotSkill(bot, render(workspace))
    if check_bot:
        if skill.state() != "Current":
            raise ValueError("Missing or outdated Bot finder. Run setup.bat --apply.")
        if (bot / ".claude/skills").resolve() != bot / "skills":
            raise ValueError(f"Check Orca-managed .claude/skills link in {bot}")
    else:
        print(skill.state(), skill.target, "for", workspace)
    probe(workspace)
    if check_bot:
        print(json.dumps(dict(status, finder=str(skill.target), lookups=["shared", "t3"]), ensure_ascii=False))
    else:
        print("Verified shared and T3 skill lookups.")
    return skill
