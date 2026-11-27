#!/usr/bin/env python
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def resolve_lark_cli() -> str:
    for candidate in ("lark-cli", "lark-cli.cmd", "lark-cli.ps1"):
        path = shutil.which(candidate)
        if path:
            return path
    raise FileNotFoundError("lark-cli not found on PATH")


def run_command(cmd: list[str], cwd: Path | None = None) -> dict:
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(cwd) if cwd else None)
    payload = {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    if proc.returncode != 0:
        raise RuntimeError(json.dumps(payload, ensure_ascii=False))
    return payload


def build_publish_command(lark_cli: str, args: argparse.Namespace, markdown_file: Path) -> tuple[list[str], Path]:
    cwd = markdown_file.parent
    markdown_arg = "@./" + markdown_file.name

    if args.mode == "create":
        cmd = [
            lark_cli,
            "docs",
            "+create",
            "--title",
            args.title,
            "--markdown",
            markdown_arg,
        ]
    else:
        if not args.doc:
            raise ValueError("--doc is required when mode is not create")
        cmd = [
            lark_cli,
            "docs",
            "+update",
            "--doc",
            args.doc,
            "--mode",
            args.mode,
            "--new-title",
            args.title,
            "--markdown",
            markdown_arg,
        ]

    return cmd, cwd


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or update a Feishu/Lark document using lark-cli.")
    parser.add_argument("--title", required=True, help="Document title")
    parser.add_argument("--markdown-file", required=True, help="Local markdown file path")
    parser.add_argument("--doc", help="Existing document URL or token for updates")
    parser.add_argument(
        "--mode",
        default="replace_all",
        choices=["create", "append", "overwrite", "replace_range", "replace_all", "insert_before", "insert_after", "delete_range"],
        help="Create a new doc or update mode for an existing doc",
    )
    args = parser.parse_args()

    markdown_file = Path(args.markdown_file).resolve()
    if not markdown_file.exists():
        print(json.dumps({"ok": False, "error": f"Markdown file not found: {markdown_file}"}), file=sys.stderr)
        return 1

    lark_cli = resolve_lark_cli()
    try:
        cmd, cwd = build_publish_command(lark_cli, args, markdown_file)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    try:
        result = run_command(cmd, cwd=cwd)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(result["stdout"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
