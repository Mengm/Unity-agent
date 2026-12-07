"""Read-only fingerprints for the inputs selected for a squad review."""
import hashlib
import json
from pathlib import Path
import subprocess


def fingerprint(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def file_state(path):
    path = Path(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"path": str(path.resolve(strict=True)), "sha256": digest.hexdigest()}


def load(path):
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict) or not spec or spec.keys() - {"git", "p4", "artifacts", "upm"}:
        raise ValueError("Expected workspace JSON with git, p4, artifacts or upm.")
    return spec


def absolute(value):
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("Workspace paths must be absolute.")
    return Path(value).resolve(strict=True)


def scoped(root, paths):
    if not isinstance(paths, list) or not paths:
        raise ValueError("Expected a nonempty list of scoped paths.")
    for item in paths:
        if (not isinstance(item, str) or not item.strip() or Path(item).anchor
                or ".." in Path(item).parts or not (root/item).resolve().is_relative_to(root)):
            raise ValueError("Use paths within the selected workspace.")
    return paths


def command(root, args):
    result = subprocess.run(args, cwd=root, capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise ValueError(f"{args[0]} failed in {root} (exit {result.returncode}). Check workspace and login.")
    return result.stdout


def git_state(entry, temporary=()):
    root = absolute(entry["root"])
    paths = scoped(root, entry.get("paths", ["."]))

    def git(*args):
        return command(root, ["git", "--no-optional-locks", "--literal-pathspecs", *args])

    def revision():
        return git("rev-parse", "HEAD").decode().strip()

    head = revision()
    branch = git("rev-parse", "--abbrev-ref", "HEAD").decode().strip()
    # Hash concrete file bytes as well as index entries. Untracked files have no Git blob.
    index = git("diff", "--cached", "--raw", "--no-abbrev", "--no-ext-diff", "--no-renames", "-z", "HEAD", "--", *paths)
    names = git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", "HEAD", "--", *paths)
    names += git("ls-files", "--others", "--exclude-standard", "-z", "--", *paths)
    changes = {}
    for key in sorted(set(names.decode("utf-8").split("\0")) - {""}):
        path = root/key
        if path.resolve() in temporary:
            continue  # The normalized manifest is checked separately. Never ignore the index.
        if path.is_symlink():
            changes[key] = {"link": str(path.readlink())}
        elif path.is_dir():
            raise ValueError(f"Track the changed submodule separately: {key}")
        else:
            changes[key] = file_state(path) if path.exists() else None
    if head != revision():
        raise ValueError("Git HEAD moved during candidate capture. Retry.")
    return dict(root=str(root), head=head, branch=branch, paths=paths,
                index_sha=hashlib.sha256(index).hexdigest(), changes=changes)


def p4_state(entry):
    root = absolute(entry["root"])
    files = scoped(root, entry["files"])
    if entry.keys() - {"root", "client", "port", "user", "files"}:
        raise ValueError("Unsupported P4 setting. Use the local ticket store for login.")
    if any("..." in name or any(c in name for c in "*#@%") for name in files):
        raise ValueError("Use individual P4 file names without wildcards or revision suffixes.")
    prefix = ["p4", "-p", entry["port"], "-u", entry["user"], "-c", entry["client"], "-ztag", "-Mj"]

    def query(*args):
        rows = [json.loads(line) for line in command(root, prefix + list(args)).decode().splitlines()]
        if not rows or any("severity" in row for row in rows):
            raise ValueError("Cannot verify P4 mapping, have revision or pending change.")
        return rows

    info = query("info")[0]
    if info["clientName"] != entry["client"] or not root.is_relative_to(absolute(info["clientRoot"])):
        raise ValueError("P4 client/root mismatch.")
    fields = "clientFile,depotFile,haveRev,change,action"
    paths = [root/name for name in files]
    rows = query("fstat", "-T", fields, *map(str, paths))
    mapped = {Path(row["clientFile"]).resolve(): row for row in rows}
    result = {}
    for path in paths:
        row = mapped.get(path.resolve())
        if not row or not row.get("depotFile") or not (row.get("haveRev") or row.get("action") in ("add", "move/add")):
            raise ValueError(f"P4 mapping or have revision missing: {path}")
        deleted = row.get("action") in ("delete", "move/delete") and not path.exists()
        result[str(path)] = dict(row, local=None if deleted else file_state(path))
    return dict(client=info["clientName"], stream=info.get("clientStream"), files=result)


def upm_state(entry):
    manifest = absolute(entry["manifest"])
    lock = manifest.with_name("packages-lock.json")
    declared = json.loads(manifest.read_text(encoding="utf-8-sig"))["dependencies"]
    resolved = json.loads(lock.read_text(encoding="utf-8-sig"))["dependencies"]
    packages = entry["packages"]
    if not isinstance(packages, dict) or not packages:
        raise ValueError("Select the UPM package names and expected directories.")
    result = {}
    for name, target in packages.items():
        expected = absolute(target)
        definition = expected/"package.json"
        if json.loads(definition.read_text(encoding="utf-8-sig"))["name"] != name:
            raise ValueError(f"Package name mismatch: {name}")
        for origin, ref in (("manifest", declared.get(name)), ("packages-lock", resolved.get(name, {}).get("version"))):
            if not isinstance(ref, str) or not ref.startswith("file:") or (manifest.parent/ref[5:]).resolve() != expected:
                raise ValueError(f"{origin} source mismatch: {name}, expected {expected}")
        result[name] = file_state(definition)
    return result


def artifact_state(entry):
    if isinstance(entry, str):
        return file_state(absolute(entry))
    if not isinstance(entry, dict) or entry.keys() - {"path", "loaded", "configuration", "source"}:
        raise ValueError("Specify an artifact path, loaded path, configuration and source as applicable.")
    built = file_state(absolute(entry["path"]))
    if "loaded" in entry:
        loaded = file_state(absolute(entry["loaded"]))
        if loaded["sha256"] != built["sha256"]:
            raise ValueError("Loaded artifact mismatch: " + loaded["path"])
        built["loaded"] = loaded["path"]
    return built


def upm_paths(entry):
    manifest = absolute(entry["manifest"])
    if manifest.name != "manifest.json" or not isinstance(entry.get("packages"), dict) or not entry["packages"]:
        raise ValueError("Specify manifest.json and the package names to prepare.")
    return manifest, manifest.with_name("packages-lock.json")


def source_upm(entry):
    # Permit only the selected local references to change. Protect unrelated dependencies,
    # other manifest settings, the target checkout and its package definitions.
    manifest, lock = upm_paths(entry)
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    targets = {}
    for name, path in entry["packages"].items():
        definition = absolute(path)/"package.json"
        if json.loads(definition.read_text(encoding="utf-8-sig"))["name"] != name:
            raise ValueError("Package name mismatch: " + name)
        targets[name] = file_state(definition)
        data["dependencies"].pop(name, None)
    return dict(manifest=str(manifest), protected_sha=fingerprint(data), targets=targets)


def package_plan(entry):
    manifest, lock = upm_paths(entry)
    deps = json.loads(manifest.read_text(encoding="utf-8-sig"))["dependencies"]
    resolved = json.loads(lock.read_text(encoding="utf-8-sig"))["dependencies"] if lock.exists() else {}
    changes = {}
    for name, path in entry["packages"].items():
        expected = absolute(path)
        original = deps.get(name)
        matches = (isinstance(original, str) and original.startswith("file:")
                   and (manifest.parent/original[5:]).resolve() == expected)
        changes[name] = dict(before=original, target="file:" + expected.as_posix(),
                             resolved_before=resolved.get(name, {}).get("version"), switch=not matches)
    return dict(manifest=str(manifest), packages=changes)


def environment(spec):
    observed = {}
    if "upm" in spec:
        observed["upm"] = upm_state(spec["upm"])
        observed["references"] = [file_state(p) for p in upm_paths(spec["upm"])]
    if spec.get("artifacts"):
        observed["artifacts"] = [artifact_state(f) for f in spec["artifacts"]]
    return dict(observed=observed, sha=fingerprint(observed))


def verify_environment(spec, saved):
    actual = environment(spec)
    if saved and (fingerprint(saved["observed"]) != saved["sha"] or actual["sha"] != saved["sha"]):
        raise ValueError("Test environment changed (UPM or artifacts). Repeat prepare-test --mode environment.")
    return actual


def capture(spec, roots=(), *, source_only=False):
    """Keep junction paths in the spec and re-resolve them on every check."""
    spec = dict(spec or {})
    for key in ("git", "artifacts"):
        if key in spec and (not isinstance(spec[key], list) or not spec[key]):
            raise ValueError(f"Expected a nonempty {key} list.")
    for key in ("p4", "upm"):
        if key in spec and not isinstance(spec[key], dict):
            raise ValueError(f"Expected a {key} object.")
    entries = list(spec.get("git", []))
    if any(not isinstance(e, dict) or e.keys() - {"root", "paths"} for e in entries):
        raise ValueError("Use root and paths for each Git entry.")
    for path in roots:
        root = Path(path).resolve(strict=True)
        repo = root if (root/".git").exists() else None
        if repo and not any(absolute(e["root"]) == repo for e in entries):
            entries.append({"root": str(Path(path).absolute())})
        if any((root/p).is_file() for p in ("client/Packages/manifest.json", "Packages/manifest.json")):
            if not ("p4" in spec or "upm" in spec or repo):
                raise ValueError("Declare the T3 workspace scope (p4 or upm) with --workspace.")
    if entries:
        spec["git"] = entries
    observed = {}
    temporary = ()
    if source_only and "upm" in spec:
        temporary = upm_paths(spec["upm"])
        observed["upm_source"] = source_upm(spec["upm"])
    if entries:
        observed["git"] = [git_state(entry, temporary) for entry in entries]
    if "p4" in spec:
        observed["p4"] = p4_state(spec["p4"])
        for path, row in observed["p4"]["files"].items():
            if Path(path).resolve() in temporary:
                # p4 edit and local bytes can change, never the mapping, stream or have revision.
                row.pop("local", None)
                if row.get("action") == "edit":
                    row.pop("action")
                    row.pop("change", None)
    if not source_only:
        observed.update(environment(spec)["observed"])
    if not observed and not (source_only and spec.get("artifacts")):
        raise ValueError("Empty workspace scope. Supply Git roots or an explicit --workspace.")
    result = dict(spec=spec, observed=observed, sha=fingerprint([spec, observed]))
    if source_only:
        result["source_only"] = True
    return result


def verify(saved):
    if not saved:
        raise ValueError("Missing candidate snapshot. Repeat code review with the current workspace.")
    if fingerprint([saved["spec"], saved["observed"]]) != saved["sha"]:
        raise ValueError("Candidate snapshot checksum mismatch.")
    current = capture(saved["spec"], source_only=saved.get("source_only", False))
    if current["sha"] != saved["sha"]:
        changed = [key for key in current["observed"] if current["observed"][key] != saved["observed"].get(key)]
        raise ValueError("Candidate changed: " + ", ".join(changed) + ". Review the current candidate.")
