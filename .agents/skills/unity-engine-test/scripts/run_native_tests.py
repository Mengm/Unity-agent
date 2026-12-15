"""Run one authorized NativeTests suite in a fresh, separate workspace."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from parse_native_results import add_filter, parse
from verify_candidate import digest, verify


def run(args):
    root = args.root.resolve(strict=True)
    out = args.out.resolve()
    editor = args.editor.resolve(strict=True)
    candidate, data = verify(root, args.manifest)
    if str(editor) not in data["artifacts"]:
        raise ValueError("Editor missing from the verified candidate")
    if out.is_relative_to(root) or out.is_relative_to(editor.parent):
        raise ValueError("Choose a new output directory outside the checkout and runtime")
    if (args.timeout < 1 or args.repeat < 1 or not args.case.strip()
            or not args.suite.strip() or args.suite.startswith("-") or not args.expect):
        raise ValueError("Provide case, suite, required test names and positive counts")
    out.mkdir(parents=True, exist_ok=False)
    env = os.environ.copy()
    for key in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "HOME", "USERPROFILE"):
        (out / key).mkdir()
        env[key] = str(out / key)
    project = out / "project"
    project.mkdir()
    (out / "compiled").mkdir()
    log = out / "console.log"
    command = [str(editor), "-runNativeTests", args.suite, "-nativeTestsCategory", "Unit",
               "-automated", "-batchmode", "-nographics", "-dontReportPerformanceData",
               "-disable-assembly-updater", "-compiledScriptPath", str(out / "compiled"),
               "-projectPath", str(project), "-logFile", str(out / "native.log"),
               "-executioncount", str(args.repeat)]
    report = {"case": args.case, "candidate_sha256": candidate, "expected": args.expect,
              "editor": str(editor), "command": command, "evidence": str(log)}
    with log.open("xb") as stream:
        try:
            with subprocess.Popen(command, cwd=project, env=env, stdin=subprocess.DEVNULL,
                                  stdout=stream, stderr=subprocess.STDOUT) as process:
                try:
                    code = process.wait(timeout=args.timeout)
                except BaseException:
                    process.kill()
                    process.wait()
                    raise
        except subprocess.TimeoutExpired:
            report.update(status="INCONCLUSIVE", issues=["timeout; check child processes before retry"])
        except OSError as exc:
            report.update(status="BLOCKED", issues=[str(exc)])
        else:
            report.update(parse(log, code, args.suite, args.repeat, args.expect, process.pid))
    report["log_sha256"] = digest(log)
    try:
        if verify(root, args.manifest)[0] != candidate:
            raise ValueError("Manifest changed")
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        report.update(status="INCONCLUSIVE", issues=[f"Candidate recheck failed: {exc}"])
    (out / "result.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "manifest", "editor", "out"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--case", required=True)
    cli.add_argument("--timeout", type=int, default=300)
    add_filter(cli)
    result = run(cli.parse_args())
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
