#!/usr/bin/env python3
"""Derive a stable /skill-evo target name from a run id or candidate path."""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path


RUN_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
PLAIN_TARGET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,132}$")
SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")
MULTI_DASH_RE = re.compile(r"-+")
HASH_LEN = 8
MAX_RUN_NAME_LEN = 128


def _is_path_like(value: str) -> bool:
    return "/" in value or "\\" in value or value.endswith(".md") or value.startswith(".")


def _normalize_plain_target(value: str) -> str:
    name = value.removesuffix("-eval")
    if not PLAIN_TARGET_RE.match(name) or not RUN_NAME_RE.match(name):
        raise ValueError(
            f"invalid target name: {value!r} "
            "(allowed: [A-Za-z0-9][A-Za-z0-9._-]{0,127}, optional -eval suffix)"
        )
    return name


def _git_root(start: Path) -> Path | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    root = result.stdout.strip()
    return Path(root).resolve() if root else None


def _repo_relative(candidate: Path, repo_root: Path | None) -> str:
    resolved = candidate.expanduser().resolve()
    root = repo_root.expanduser().resolve() if repo_root else _git_root(resolved.parent)
    if root:
        try:
            return resolved.relative_to(root).as_posix()
        except ValueError:
            pass
    return resolved.as_posix().lstrip("/")


def _slugify(text: str) -> str:
    slug = SLUG_RE.sub("-", text.lower())
    slug = MULTI_DASH_RE.sub("-", slug)
    return slug.strip(".-_") or "candidate"


def derive_target_name(value: str, repo_root: Path | None = None) -> str:
    """Return a canonical target name without the on-disk ``-eval`` suffix."""
    if not _is_path_like(value):
        return _normalize_plain_target(value)

    rel = _repo_relative(Path(value), repo_root)
    digest = hashlib.sha1(rel.encode("utf-8")).hexdigest()[:HASH_LEN]
    stem = Path(rel).stem or Path(value).stem or "candidate"
    parent = Path(rel).parent.as_posix()
    basis = f"{parent}/{stem}" if parent != "." else stem
    prefix = _slugify(basis)
    suffix = f"-{digest}"
    max_prefix_len = MAX_RUN_NAME_LEN - len(suffix)
    if len(prefix) > max_prefix_len:
        prefix = prefix[:max_prefix_len].rstrip(".-_") or "candidate"
    return f"{prefix}{suffix}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Derive a stable target name for /skill-evo."
    )
    parser.add_argument("target_or_path")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Repo root used to make candidate paths stable and machine-independent.",
    )
    args = parser.parse_args(argv)

    try:
        print(derive_target_name(args.target_or_path, args.repo_root))
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
