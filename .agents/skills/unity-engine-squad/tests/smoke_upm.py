"""Opt-in CLI integration smoke. Real Editor and UPM, synthetic review actors and project."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1]/"scripts/squad.py"
sys.path.insert(0, str(SCRIPT.parent))
import squad

PACKAGE = "com.example.squad-smoke"
PROBE = '''using System.IO;
using UnityEditor.PackageManager;
using UnityEngine;
public static class VerifySmoke {
    public static void Run() {
        foreach (var p in PackageInfo.GetAllRegisteredPackages()) {
            if (p.name == "com.example.squad-smoke") {
                File.WriteAllText(Path.Combine(Application.dataPath, "../resolved.txt"), p.resolvedPath);
                Debug.Log("SMOKE UPM " + p.resolvedPath);
                return;
            }
        }
        throw new System.Exception("Missing smoke package");
    }
}
'''


def call(*args, fail=None):
    proc = subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)],
                          capture_output=True, timeout=90)
    if fail and proc.returncode and fail in proc.stderr.decode(errors="replace"):
        print("Expected block:", fail, flush=True)
        return
    if proc.returncode or fail:
        raise RuntimeError(f"Unexpected {args[0]} result: {proc.returncode} {proc.stderr!r}")
    return json.loads(proc.stdout)


def smoke(root, editor, version, revision):
    project = root/"Project"
    assets = project/"Assets/Editor"
    assets.mkdir(parents=True)
    settings = project/"ProjectSettings"
    settings.mkdir()
    info = f"m_EditorVersion: {version}\n"
    if revision:
        info += f"m_EditorVersionWithRevision: {version} ({revision})\n"
    (settings/"ProjectVersion.txt").write_text(info, encoding="utf-8")
    (assets/"VerifySmoke.cs").write_text(PROBE, encoding="utf-8")
    old = project/"PackageRepo"/PACKAGE
    new = root/"GitPackages"/PACKAGE
    for folder, label in ((old, "original"), (new, "reviewed")):
        folder.mkdir(parents=True)
        definition = dict(name=PACKAGE, version="1.0.0", displayName=label)
        (folder/"package.json").write_text(json.dumps(definition), encoding="utf-8")
        (folder/"marker.txt").write_text(label, encoding="utf-8")
    manifest = project/"Packages/manifest.json"
    manifest.parent.mkdir()
    data = dict(scopedRegistries=[], dependencies={PACKAGE: "file:"+old.as_posix()}, testables=[])
    manifest.write_text(json.dumps(data, indent=2), encoding="utf-8")
    workspace = root/"workspace.json"
    spec = dict(upm=dict(manifest=str(manifest), packages={PACKAGE: str(new)}), artifacts=[str(editor)])
    workspace.write_text(json.dumps(spec), encoding="utf-8")
    plan, diff = root/"plan.md", root/"changes.patch"
    plan.write_text("Verify UPM switch in an isolated project", encoding="utf-8")
    diff.write_text("-original\n+reviewed\n", encoding="utf-8")

    def unity(stage, expected):
        evidence = project/"resolved.txt"
        evidence.unlink(missing_ok=True)
        log = root/(stage+".log")
        proc = subprocess.run([str(editor), "-batchmode", "-nographics", "-quit", "-projectPath", str(project),
                               "-logFile", str(log), "-executeMethod", "VerifySmoke.Run"],
                              env=env, cwd=root, timeout=240, stdout=subprocess.DEVNULL)
        if proc.returncode or not evidence.exists():
            lines = log.read_text(errors="replace").splitlines() if log.exists() else []
            raise RuntimeError(f"Editor failed at {stage} ({proc.returncode})\n" + "\n".join(lines[-15:]))
        actual = Path(evidence.read_text(encoding="utf-8-sig"))
        print(stage, "Unity resolved", actual, flush=True)
        if not actual.samefile(expected):
            raise RuntimeError("Unexpected Unity package directory")
        return actual, log

    def step(action, *args, **kwargs):
        return call(action, "--run", run, *args, **kwargs)

    def review(phase, *args):
        reply = dict(conversation_id="offline-fixture", verdict="pass", report="synthetic review only")
        argv = ["squad.py", phase, "--run", run, "--root", str(root), *map(str, args)]
        with patch.object(squad, "invoke", return_value=reply), patch.object(sys, "argv", argv):
            return squad.main()

    def submit(job, case, actual, log):
        report = root/(case+".json")
        data = dict(cases={case: dict(status="pass", evidence=str(log))}, environment="temporary Unity project",
                    command="VerifySmoke.Run", exit_code=0, uncovered=[], resolved_packages={PACKAGE: str(actual)})
        report.write_text(json.dumps(data), encoding="utf-8")
        return step("test-result", "--agent-id", "tester", "--assignment-id", job["assignment_id"], "--report", report)

    env = os.environ.copy()
    if os.name == "nt":
        # Some CLI hosts omit Windows special-folder variables used by the 2022 UPM server.
        env.setdefault("ALLUSERSPROFILE", os.environ["ProgramData"])
        env.setdefault("PUBLIC", str(Path.home().parent/"Public"))
        env.setdefault("SYSTEMDRIVE", Path.home().drive)
        env.setdefault("WINDIR", os.environ["SystemRoot"])
    unity("before", old)
    run = call("new", "--base", root, "--workspace", workspace, "--task", "UPM Editor smoke")["run"]
    review("research", "--brief", plan)
    args = ["--author-note", plan, "--author-position", "agree"]
    sha = review("plan-review", "--author-id", "planner", "--plan", plan, *args)["plan_sha"]
    step("approve", "--plan-sha", sha, "--reply", "offline fixture")
    step("develop")
    reviewed = review("code-review", "--author-id", "developer", "--changes", diff, *args)
    step("test", "--changes", diff, fail="prepare-test")
    job = step("prepare-test", "--mode", "environment", "--scope", "Switch only the disposable smoke package",
               "--agent-id", "tester")["dispatch"]
    step("switch-upm", "--agent-id", "tester", "--assignment-id", job["assignment_id"])
    step("check", fail="packages-lock source mismatch")
    state = submit(job, "environment", *unity("after", new))
    if state["review_id"] != reviewed["review_id"] or not state["acp_code_pass"]:
        raise RuntimeError("Environment preparation lost the original review")
    job = step("test", "--changes", diff, "--agent-id", "tester")["dispatch"]
    actual, log = unity("formal", new)
    if (actual/"marker.txt").read_text(encoding="utf-8") != "reviewed":
        raise RuntimeError("Unexpected package content")
    submit(job, "default", actual, log)
    step("accept", "--agent-id", "owner", "--summary", "Verified actual path, marker and lock")
    if step("finish", "--summary", "Isolated UPM smoke")["phase"] != "completed":
        raise RuntimeError("Task not completed")
    print("PASS real Unity switch, verify, accept, finish")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--revision", help="Short build hash for source-built Editors")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="squad-upm-") as directory:
        smoke(Path(directory), args.editor.resolve(strict=True), args.version, args.revision)
