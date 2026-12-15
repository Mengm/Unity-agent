"""Freeze and recheck a Git candidate's authorized sources and build outputs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(root, candidate, sources, artifacts):
    root = root.resolve(strict=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), "--literal-pathspecs", *args])

    if git("rev-parse", "--show-prefix").strip() or not candidate.strip():
        raise ValueError("Use the Git repository root and a nonempty candidate ID")
    files = {}
    for source in sources:
        path = root / source
        relative = path.resolve(strict=True).relative_to(root).as_posix()
        if path.is_symlink() or relative != Path(source).as_posix() or relative in files:
            raise ValueError(f"Expected distinct relative source paths: {source}")
        files[relative] = digest(path)
    outputs = {str(Path(p).resolve(strict=True)): digest(Path(p)) for p in artifacts}
    if not files or not outputs:
        raise ValueError("Sources and artifacts are required")
    diff = git("diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD", "--", *sorted(files))
    return {"candidate": candidate, "baseline": git("rev-parse", "HEAD").decode().strip(),
            "tracked_diff_sha256": hashlib.sha256(diff).hexdigest(),
            "files": files, "artifacts": outputs}


def verify(root, manifest):
    raw = manifest.read_bytes()
    data = json.loads(raw)
    current = snapshot(root, data["candidate"], data["files"], data["artifacts"])
    if data != current:
        raise ValueError("Candidate changed: check baseline, source files, diff and build outputs")
    return hashlib.sha256(raw).hexdigest(), current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--create", metavar="ID")
    parser.add_argument("--source", action="append")
    parser.add_argument("--artifact", action="append")
    args = parser.parse_args()
    if args.create is not None:
        if args.manifest.resolve().is_relative_to(args.root.resolve()):
            parser.error("Keep the manifest outside the checkout")
        data = snapshot(args.root, args.create, args.source or [], args.artifact or [])
        with args.manifest.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False, sort_keys=True)
    elif args.source or args.artifact:
        parser.error("Verification uses paths from the original manifest")
    print(verify(args.root, args.manifest)[0])


if __name__ == "__main__":
    main()
