"""Shared fixtures and subprocess helpers for verification-harness tests."""
from argparse import Namespace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SKILLS = Path(__file__).resolve().parents[2]


def copy_skill_tree(dest_root, name, *, include=("scripts",), ignore=()):
    src = SKILLS / name
    dst = dest_root / name
    dst.mkdir(parents=True, exist_ok=True)
    for item in include:
        source = src / item
        target = dst / item
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns(*ignore))
        else:
            shutil.copy2(source, target)
    return dst


def run_cli(testcase, script, *args, cwd, env=None, code=0, timeout=30):
    merged_env = dict(os.environ, PYTHONPATH="")
    if env:
        merged_env.update(env)
    proc = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(script), *map(str, args)],
        cwd=cwd,
        env=merged_env,
        capture_output=True,
        encoding="utf-8",
        timeout=timeout,
    )
    testcase.assertEqual(proc.returncode, code, (args, proc.stderr, proc.stdout[-600:]))
    if code == 2:
        testcase.assertNotIn("Traceback", proc.stderr)
        return proc.stderr
    return json.loads(proc.stdout)


def verify_check(evaluate_fn, task, key, evidence_path, *, author="test", note="fixture"):
    return evaluate_fn(
        task,
        Namespace(action="verify", key=key, file=[str(evidence_path)], author=author, note=note),
    )


def review_check(evaluate_fn, task, key, *, reviewer="test", note="fixture", reject=False, files=()):
    return evaluate_fn(
        task,
        Namespace(action="review", key=key, reviewer=reviewer, file=list(files), reject=reject, note=note),
    )
