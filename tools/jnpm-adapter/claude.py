"""Read-only JNPM queue scan shared with the Orca dispatcher."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess

from adapter import number, workspace_root
from preview import JNPM_CLI, preview, readonly_call


def workspace():
    override = os.environ.get("JNPM_LOOP_WORKSPACE")
    root = Path(override) if override else workspace_root()
    if not root.is_absolute():
        raise ValueError("JNPM_LOOP_WORKSPACE must be absolute")
    root = root.resolve(strict=True)
    if not (root / "Project-T3").is_dir():
        raise ValueError("missing Project-T3 workspace")
    for required in (root / "AGENTS.md", JNPM_CLI):
        if not required.is_file():
            raise ValueError(f"missing workspace entry: {required}")
    return root


class Loop:
    def __init__(self, directory, root, call):
        # Match preview's canonical database path even for Windows short names.
        self.directory = Path(directory).resolve()
        self.root = root
        self.call = call
        self.owner = number(call(["call", "getCurrentUser"])["data"]["id"])
        self.path = self.directory / f"jnpm-5029-{self.owner}.sqlite"

    def scan(self):
        snapshot = preview(self.call, self.directory, summary=True)
        if Path(snapshot["database"]) != self.path:
            raise ValueError("JNPM account changed")
        return snapshot


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读预览本机 JNPM 队列，不派单、不回写")
    parser.add_argument("command", choices=["scan"])
    parser.parse_args(argv)
    root = workspace()
    return Loop(Path.home() / ".unity-agent/jnpm-loop", root,
                lambda args: readonly_call(args, workspace=root)).scan()


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, OverflowError,
            subprocess.SubprocessError) as exc:
        raise SystemExit(f"JNPM loop stopped: {exc}") from exc
