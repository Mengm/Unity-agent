"""Download exact standalone T3 logs and manifests from ADP. Never extract or run files."""
import argparse
import hashlib
from http.client import HTTPSConnection, HTTPException
import importlib.util
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import tempfile
from urllib.parse import urlsplit

SPEC = importlib.util.spec_from_file_location("adp_query", Path(__file__).resolve().with_name("adp_query.py"))
adp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adp)

EXTENSIONS = {".log", ".json", ".manifest", ".xml", ".txt", ".csv", ".idx", ".gts", ".gtp"}


def evidence_name(name):
    path = PureWindowsPath(name)
    if (not re.fullmatch(r'[^\\/:*?"<>|&#\x00-\x1f]{1,255}', name) or path.is_reserved()
            or name != name.strip() or path.suffix.lower() not in EXTENSIONS):
        raise ValueError("Expected an exact standalone evidence filename")
    return name


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--app-id", type=adp.positive, required=True)
    parser.add_argument("--file-name", action="append", type=evidence_name, required=True)
    parser.add_argument("--file-id", type=adp.positive, help="Disambiguate a single filename")
    parser.add_argument("--output-dir", type=Path, help="Dedicated output directory (default: fresh temp directory)")
    args = parser.parse_args(argv)
    if args.file_id and len(args.file_name) != 1:
        parser.error("--file-id requires exactly one --file-name")
    if len(set(map(str.casefold, args.file_name))) != len(args.file_name):
        parser.error("Duplicate output filenames")
    return args


def select_files(detail, args):
    if adp.positive(detail.get("id")) != args.app_id or adp.project_key(detail) != "t3":
        raise adp.Failure("ambiguous", "Unexpected ADP app or project")
    active, _ = adp.file_metadata(detail)
    selected = []
    for name in args.file_name:
        matches = [f for f in active if f["full_name"] == name
                   and (args.file_id is None or f["id"] == str(args.file_id))]
        if not matches:
            raise adp.Failure("not_found", "No matching active ADP file")
        if len(matches) != 1 or sum(f["id"] == matches[0]["id"] for f in active) != 1:
            raise adp.Failure("ambiguous", "ADP file is not unique; check file ID")
        item = matches[0]
        if not re.fullmatch(r"[0-9]{1,18}", item["size"] or ""):
            raise adp.Failure(message="Missing or invalid ADP file size")
        selected.append((name, adp.positive(item["id"]), int(item["size"])))
    return selected


def fetch(url, dest, size):
    # The short-lived object URL is not an API endpoint. Use a fresh, unauthenticated connection.
    uri = urlsplit(url)
    if (uri.scheme != "https" or not uri.hostname or uri.username is not None or uri.fragment
            or "\\" in url or any(c.isspace() for c in url)):
        raise adp.Failure(message="Invalid ADP object URL")
    conn = HTTPSConnection(uri.hostname, uri.port, timeout=90)
    digest = hashlib.sha256()
    partial = None
    try:
        conn.request("GET", (uri.path or "/") + ("?" + uri.query if uri.query else ""))
        response = conn.getresponse()
        if response.status in (401, 403):
            raise adp.Failure("permission_denied", "ADP object access denied")
        if response.status != 200:
            raise adp.Failure(message=f"ADP object HTTP {response.status}")
        with tempfile.NamedTemporaryFile(dir=dest.parent, suffix=".part", delete=False) as stream:
            partial = Path(stream.name)
            while block := response.read(1024 * 1024):
                if stream.tell() + len(block) > size:
                    raise adp.Failure(message="ADP object exceeds declared size")
                stream.write(block)
                digest.update(block)
            if stream.tell() != size:
                raise adp.Failure(message="Incomplete ADP object")
        # Publish only a complete file, without replacing a racing writer's destination.
        if os.name == "nt":
            partial.rename(dest)
            partial = None
        else:
            os.link(partial, dest)
        return digest.hexdigest()
    finally:
        conn.close()
        if partial is not None:
            partial.unlink(missing_ok=True)


def execute(args):
    result = dict(ok=False, app_id=args.app_id, files=[])
    try:
        token = adp.token()
        path = f"{adp.APPS}/{args.app_id}"
        items = select_files(adp.get_payload(path, token), args)
        folder = args.output_dir or Path(tempfile.mkdtemp(prefix=f"adp-{args.app_id}-"))
        folder = folder.resolve()
        folder.mkdir(parents=True, exist_ok=True)
        for name, _, _ in items:
            if os.path.lexists(folder / name):
                raise adp.Failure("conflict", "Destination exists; reuse verified evidence or choose a fresh directory")
        for name, ident, size in items:
            obj = adp.get_payload(f"{path}/file-objects/{ident}/url", token)
            dest = folder / name
            sha = fetch(obj["url"], dest, size)
            result["files"].append(dict(id=ident, name=name, size=size, sha256=sha, path=str(dest)))
        result["ok"] = True
    except adp.Failure as exc:
        result.update(status=exc.status, error=exc.message)
    except (OSError, HTTPException, ValueError, TypeError, KeyError, OverflowError, AttributeError):
        result.update(status="tool_error", error="ADP response, transport or local file error")
    return result


def main(argv=None):
    result = execute(arguments(argv))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
