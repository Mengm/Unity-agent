"""Trace T3 ADP packages to platform-specific engine uploads, read-only."""
import argparse
from fnmatch import fnmatchcase
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import quote

SPEC = importlib.util.spec_from_file_location("adp_query", Path(__file__).resolve().with_name("adp_query.py"))
adp_query = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adp_query)
ALFRED = Path(__file__).resolve().parents[2] / "alfred-issue-analysis/scripts/alfred-get.ps1"
# The target Player and the machine uploading its binaries need not be the same OS.
TARGETS = {
    "StandaloneWindows64": ("windows", "WindowsStandaloneSupport/Variations/win64_player_*/UnityPlayer.dll"),
    "Android": ("windows", "AndroidPlayer/Variations/*/*/Libs/*/libunity.so"),
    "iOS": ("mac", "iOSSupport/Trampoline/Libraries/libiPhone-lib*.a"),
    "StandaloneOSX": ("mac", "MacStandaloneSupport/Variations/macos_*_player_*/UnityPlayer.app/Contents/MacOS/UnityPlayer"),
    "StandaloneLinux64": ("linux", "LinuxStandaloneSupport/Variations/linux64_player_*/UnityPlayer.so"),
}
EDITORS = {"windows": "WindowsEditor/Unity.exe", "mac": "MacEditor/Unity.app/Contents/MacOS/Unity",
           "linux": "LinuxEditor/Unity"}
STREAM = r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*"
SHA = r"([0-9a-f]{40})\b"
UPLOAD = re.compile(r"git branch:([\w./-]+), git revision:" + SHA +
                    r", Build: jenkins-jne-unity_build-((?:windows|mac|linux)_\d+)-(\d+)\b")


def require(condition, reason, status="ambiguous"):
    if not condition:
        raise adp_query.Failure(status, reason)


def run(args):
    try:
        return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=75)
    except (OSError, subprocess.TimeoutExpired):
        raise adp_query.Failure("tool_error", f"{args[0]} unavailable or timed out") from None


def alfred(path):
    shell = "pwsh" if shutil.which("pwsh") else "powershell.exe"
    response = run([shell, "-NoProfile", "-NonInteractive", "-File", str(ALFRED), "-Path", path])
    if response.returncode:
        if "HTTP 404" in response.stderr and path.endswith("/raw-log"):
            return None
        if re.search(r"HTTP (401|403)|credentials set alfred|Invalid Alfred credential", response.stderr):
            raise adp_query.Failure("permission_denied", "Check Alfred credentials and access")
        raise adp_query.Failure("tool_error", "Alfred request failed")
    return response.stdout


def p4(*args):
    response = run(["p4", "-Mj", "-ztag", *args])
    rows = [json.loads(line) for line in response.stdout.splitlines() if line.strip()]
    if response.returncode or not rows or any("severity" in row for row in rows):
        denied = re.search(r"password|permission|login|session has expired|access denied",
                           response.stderr + response.stdout, re.I)
        raise adp_query.Failure("permission_denied" if denied else "tool_error", f"P4 {args[0]} failed")
    return rows


def build(job, number):
    path = f"/v1/jobs/{quote(job, safe='')}/builds/{number}"
    record = json.loads(alfred(path))["payload"]
    require(record["job"]["name"] == job and str(record["buildId"]) == number
            and record["status"] == "SUCCEEDED", "Unexpected Alfred job, build ID or status")
    return path, record["payload"]


def stage(path, payload, name, result):
    matches = [item for item in payload["__STAGES__"] if item["text"] == name]
    require(len(matches) == 1 and matches[0]["status"] == "SUCCESS", f"Missing or conflicting stage: {name}")
    node = adp_query.positive(matches[0]["id"])
    result["stage_nodes"][name] = node
    log = alfred(f"{path}/nodes/{node}/raw-log")
    if log is None:
        result["missing_logs"].append(name)
    else:
        require(log.strip(), f"Empty stage log: {name}")
    return log


def historical_stream(branch, project_cl):
    source = f"//T3/{branch}"
    rows = p4("stream", "-o", f"{source}@{project_cl}")
    require(len(rows) == 1 and rows[0]["Stream"] == source, "Unresolved historical stream")
    paths = [v for k, v in rows[0].items() if k.startswith("Paths") and re.search(r"\sunity/", v)]
    # Both import and writable import+ name the same depot source for read-only history.
    match = len(paths) == 1 and re.fullmatch(rf"import\+?\s+unity/\.\.\.\s+//UnityBuild/({STREAM})/\.\.\.", paths[0])
    require(match, "Unresolved or pinned historical unity import")
    return match[1]


def package_source(app, editor, result):
    identity = app["alfred_identity"]
    require(identity and not app["conflicting_fields"], "Need a unique ADP package build")
    job, number = identity["job_path"], identity["build_id"]
    branch, project, unity = app["branch"], app["project_cl"], app["unity_cl"]
    require(re.fullmatch(STREAM, branch or "") and job.endswith("/" + app["platform_name"])
            and project and unity, "Missing or inconsistent package platform, branch or CL")
    adp_query.positive(project)
    adp_query.positive(unity)
    result["package_build"] = identity
    path, payload = build(job, number)
    tags = "\n".join(payload["__TAGS__"])
    require(set(re.findall(r"/adp/projects/t3/apps/(\d+)\b", tags)) == {str(app["app_id"])}
            and set(re.findall(r"P4版本[:：]\s*(\d+)\b", tags)) == {project}, "Alfred package tags disagree")
    params = payload["__PARAMETERS__"]
    for key in ("buildInfo-branchName", "buildInfo-realBranchKey"):
        require(not params.get(key) or params[key] == branch, "Alfred project branch mismatch")
    override = params.get("buildInfo-engineBranchName")
    require(not params.get("buildInfo-engineVersion") and
            (override == "" or re.fullmatch(STREAM, override or "")), "Unsupported engine override", "unsupported")
    sync = stage(path, payload, "更新P4", result)
    if sync is not None:
        sync = sync.replace("\\", "/")
        require(set(re.findall(r"/p4/\.\.\.@(\d+)\b", sync)) == {project}, "Project sync CL mismatch")
        versions = set(re.findall(r"/UnityBuild/\.\.\.@(\d+)\b", sync))
        require(versions == ({unity} if override else set()), "UnityBuild sync CL mismatch")
        if override:
            require(set(re.findall(rf"//UnityBuild/({STREAM})", sync)) == {override}, "Override stream mismatch")
    log = stage(path, payload, "Unity打包", result)
    if log is not None:
        roots = re.findall(r"/([^/\s]+)/" + re.escape(editor) + r"\b", log.replace("\\", "/"))
        require(set(roots) == {"UnityBuild" if override else "unity"}, "Editor location mismatch")
    if override:
        return override, unity
    return historical_stream(branch, project), project


def copied_upload(root, paths, cl, result):
    """Follow incoming Perforce integrations only, checking every platform binary."""
    specs = {root + path: "@" + cl for path in paths}
    digests = {}
    chain = result["file_history"] = []
    for _ in range(8):
        rows = p4("filelog", "-l", "-m", "1", *(p + rev for p, rev in specs.items()))
        require(len(rows) == len(paths) and {r["depotFile"] for r in rows} == specs.keys(),
                "Incomplete file history")
        changes = {r["change0"] for r in rows}
        require(len(changes) == 1 and (not chain or int(rows[0]["change0"]) < int(chain[-1]["cl"])),
                "Mixed or cyclic platform history")
        change = changes.pop()
        require(chain or change == cl, "Unexpected platform file CL")
        chain.append(dict(stream=root.rstrip("/"), cl=change))
        sources = {}
        for row in rows:
            file = row["depotFile"]
            path = file[len(root):]
            digest = row.get("digest0")
            require(digest and digests.setdefault(path, digest) == digest, "Platform binary digest mismatch")
            if len(chain) > 1:
                require(specs[file] == "#" + row["rev0"], "Unexpected integration revision")
            incoming = [k[3:] for k, v in row.items() if k.startswith("how0,") and v.endswith(" from")]
            if incoming:
                require(len(incoming) == 1 and row["how" + incoming[0]] in ("copy from", "branch from"),
                        "Ambiguous integration source")
                source, rev = row["file" + incoming[0]], row["erev" + incoming[0]]
                require(re.fullmatch(rf"//UnityBuild/{STREAM}/" + re.escape(path), source)
                        and re.fullmatch(r"#[1-9]\d*", rev), "Unexpected integration source")
                sources[source] = rev
        if not sources:
            require(len({r["desc0"] for r in rows}) == 1, "Conflicting upload descriptions")
            return UPLOAD.findall(rows[0]["desc0"])
        roots = {"/".join(source.split("/")[:4]) + "/" for source in sources}
        require(len(roots) == 1 and len(sources) == len(paths), "Mixed integration sources")
        root, specs = roots.pop(), sources
    raise adp_query.Failure("ambiguous", "Engine file history depth exceeded")


def platform_upload(app, host, player, result):
    editor = EDITORS[host]
    stream, snapshot = package_source(app, editor, result)
    root = f"//UnityBuild/{stream}/"
    anchor = app["unity_cl"]
    result.update(engine_stream=root.rstrip("/"), snapshot_cl=snapshot)
    # The stream head can be an upload for a different OS. Resolve the files at
    # the actual package sync point, even if the relevant upload is much older.
    files = p4("files", "-e", f"{root}{editor}@{snapshot}", f"{root}{player}@{snapshot}")
    editors = {f["change"] for f in files if f["depotFile"] == root + editor}
    players = {f["depotFile"][len(root):]: f["change"] for f in files
               if fnmatchcase(f["depotFile"], root + player)}
    result.update(editor_cls=sorted(editors), player_cls=players)
    require(len(editors) == 1 and set(players.values()) == editors, "Missing or mixed Editor and Player CLs")
    cl = next(iter(editors))
    require(int(cl) <= int(anchor), "Platform files are newer than the ADP engine CL")
    history = p4("changes", "-s", "submitted", "-l", "-m", "2", f"{root}...@{anchor}")
    require(history[0]["change"] == anchor, "ADP engine CL does not belong to the resolved stream")
    uploads = [entry for entry in history if entry["change"] == cl]
    if not uploads:
        uploads = p4("changes", "-s", "submitted", "-l", "-m", "1", f"{root}...@={cl}")
    require(len(uploads) == 1 and uploads[0]["change"] == cl, "Missing platform upload")
    matches = UPLOAD.findall(uploads[0]["desc"])
    if not matches:
        matches = copied_upload(root, [editor, *players], cl, result)
    require(len(matches) == 1 and matches[0][2].startswith(host + "_"), "Unrecognized platform upload")
    result["upload_cl"] = result["file_history"][-1]["cl"] if "file_history" in result else cl
    branch, revision, job, number = matches[0]
    result["stream_history"] = []
    for entry in history:
        info = UPLOAD.search(entry["desc"])
        item = dict(cl=entry["change"])
        if info:
            item.update(job=info[3], build_id=info[4], same_revision=info[2] == revision)
        result["stream_history"].append(item)
    result.update(platform_cl=cl, git_branch=branch,
                  engine_build=dict(job_path="/jne/unity_build/" + job, build_id=number))
    return revision


def trace(app_id):
    result = dict(app_id=app_id, missing_logs=[], stage_nodes={})
    try:
        response = adp_query.execute(adp_query.arguments(["detail", "--app-id", str(app_id)]))
        if not response["ok"]:
            raise adp_query.Failure(response["status"], response["error"])
        app = response["candidate"]
        target = app["platform_name"]
        require(app["project"] == "t3" and target in TARGETS, "Unsupported T3 package platform", "unsupported")
        result.update({k: app[k] for k in ("platform_name", "adp_version", "branch", "project_cl", "unity_cl")})
        revision = platform_upload(app, *TARGETS[target], result)
        engine = result["engine_build"]
        path, payload = build(engine["job_path"], engine["build_id"])
        for name, prefix in (("更新unitysrc", r"\bGIT_REVISION="), ("提交P4 workspace", r"\bgit revision:")):
            log = stage(path, payload, name, result)
            if log is not None:
                require(set(re.findall(prefix + r"\s*" + SHA, log)) == {revision},
                        f"Missing or conflicting engine revision: {name}")
        result.update(status="p4_only" if result["missing_logs"] else "verified", git_revision=revision)
    except adp_query.Failure as exc:
        result.update(status=exc.status, error=exc.message)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        result.update(status="tool_error", error="Unexpected ADP, Alfred or P4 metadata")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--app-id", type=adp_query.positive, nargs="+", required=True)
    results = [trace(app_id) for app_id in parser.parse_args(argv).app_id]
    print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=2))
    return 0 if all(r["status"] in ("verified", "p4_only") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
