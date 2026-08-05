#!/usr/bin/env python3
"""
Standalone Unity AssetDatabase snapshot CLI.

This tool reads a Unity project from disk only. It does not start or talk to the
Unity Editor. The authoritative data sources are .meta files, serialized asset
text, Library/SourceAssetDB, Library/ArtifactDB and Library/Artifacts.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

TOOL_ROOT = Path(__file__).resolve().parent
DEFAULT_DUMP_EXE = TOOL_ROOT / "bin" / "unity_lmdb_dump.exe"
CACHE_VERSION = 1
CACHE_TTL_SECONDS = 24 * 3600

GUID_RE = re.compile(r"^[0-9a-fA-F]{32}$")
META_GUID_RE = re.compile(rb"^\s*guid:\s*([0-9a-fA-F]{32})\s*$")
YAML_GUID_RE = re.compile(rb"guid:\s*([0-9a-fA-F]{32})")
B2T_GUID_RE = re.compile(r"guid:?\s+([0-9a-fA-F]{32})", re.IGNORECASE)


class AssetDbError(RuntimeError):
    def __init__(self, message: str, exit_code: int = 1, code: str = "assetdb_error"):
        super().__init__(message)
        self.exit_code = exit_code
        self.code = code


@dataclass(frozen=True)
class AssetEntry:
    guid: str
    path: str
    meta_path: str
    source_root: str
    asset_type: str
    is_dir: bool

    def to_dict(self) -> dict:
        return {
            "guid": self.guid,
            "path": self.path,
            "meta_path": self.meta_path,
            "source_root": self.source_root,
            "type": self.asset_type,
            "is_dir": self.is_dir,
        }


def eprint(*args):
    print(*args, file=sys.stderr)


def normalize_rel(path: Path, project: Path) -> str:
    try:
        return path.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def cache_dir(project: Path) -> Path:
    path = project / "Temp" / "assetdb-cli"
    path.mkdir(parents=True, exist_ok=True)
    return path


def fresh(path: Path, ttl_seconds: int = CACHE_TTL_SECONDS) -> bool:
    return path.is_file() and (time.time() - path.stat().st_mtime) < ttl_seconds


def swap_nibbles(hexstr: str) -> str:
    """Unity GUID string <-> LMDB GUID bytes rendered as hex."""
    s = hexstr.strip().lower()
    if len(s) % 2:
        raise ValueError("hex string length must be even")
    return "".join(s[i + 1] + s[i] for i in range(0, len(s), 2))


def require_project(project: Path):
    if not (project / "Assets").is_dir():
        raise AssetDbError(f"{project} 不含 Assets/，不是 Unity 工程根", code="not_unity_project")


def source_roots(project: Path) -> list[Path]:
    roots = []
    for rel in ("Assets", "Packages", "Library/PackageCache"):
        path = project / rel
        if path.is_dir():
            roots.append(path)
    return roots


def read_meta_guid(meta: Path) -> str | None:
    try:
        with meta.open("rb") as fh:
            for line in fh:
                match = META_GUID_RE.match(line.strip())
                if match:
                    return match.group(1).decode("ascii").lower()
    except OSError:
        return None
    return None


def asset_path_from_meta(meta: Path) -> Path:
    text = str(meta)
    if text.lower().endswith(".meta"):
        return Path(text[:-5])
    return meta.with_suffix("")


def entry_from_meta(project: Path, root: Path, meta: Path) -> AssetEntry | None:
    guid = read_meta_guid(meta)
    if not guid:
        return None

    asset_path = asset_path_from_meta(meta)
    rel = normalize_rel(asset_path, project)
    meta_rel = normalize_rel(meta, project)
    suffix = asset_path.suffix.lower().lstrip(".")
    asset_type = "folder" if asset_path.is_dir() else (suffix or "unknown")
    return AssetEntry(
        guid=guid,
        path=rel,
        meta_path=meta_rel,
        source_root=normalize_rel(root, project),
        asset_type=asset_type,
        is_dir=asset_path.is_dir(),
    )


def scan_meta_entries(project: Path) -> list[AssetEntry]:
    require_project(project)
    entries: list[AssetEntry] = []
    for root in source_roots(project):
        for meta in sorted(root.rglob("*.meta")):
            entry = entry_from_meta(project, root, meta)
            if entry:
                entries.append(entry)
    return entries


def index_cache_path(project: Path) -> Path:
    return cache_dir(project) / "guid-index.json"


def write_index(project: Path, entries: list[AssetEntry] | None = None) -> dict:
    entries = entries if entries is not None else scan_meta_entries(project)
    payload = {
        "version": CACHE_VERSION,
        "generated_at": int(time.time()),
        "project": str(project.resolve()),
        "entry_count": len(entries),
        "entries": [entry.to_dict() for entry in entries],
    }
    index_cache_path(project).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def load_index(project: Path, refresh: bool = False, ttl_seconds: int = CACHE_TTL_SECONDS) -> list[AssetEntry]:
    path = index_cache_path(project)
    if refresh or not fresh(path, ttl_seconds):
        payload = write_index(project)
    else:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = write_index(project)
    if payload.get("version") != CACHE_VERSION:
        payload = write_index(project)
    return [
        AssetEntry(
            guid=item["guid"],
            path=item["path"],
            meta_path=item["meta_path"],
            source_root=item.get("source_root", ""),
            asset_type=item.get("type", "unknown"),
            is_dir=bool(item.get("is_dir", False)),
        )
        for item in payload.get("entries", [])
    ]


def guid_map(entries: Iterable[AssetEntry]) -> dict[str, AssetEntry]:
    result: dict[str, AssetEntry] = {}
    for entry in entries:
        result.setdefault(entry.guid, entry)
    return result


def search_entries(
    entries: Iterable[AssetEntry],
    query: str = "",
    asset_type: str | None = None,
    folder: str | None = None,
    limit: int = 50,
) -> list[AssetEntry]:
    q = query.lower()
    wanted_type = asset_type.lower().lstrip(".") if asset_type else None
    wanted_folder = folder.replace("\\", "/").rstrip("/") if folder else None
    hits: list[AssetEntry] = []

    for entry in sorted(entries, key=lambda e: e.path.lower()):
        path_lower = entry.path.lower()
        name_lower = Path(entry.path).name.lower()
        if q and q not in path_lower and q not in name_lower and q not in entry.guid:
            continue
        if wanted_type and entry.asset_type != wanted_type:
            continue
        if wanted_folder and entry.path != wanted_folder and not entry.path.startswith(wanted_folder + "/"):
            continue
        hits.append(entry)
        if limit > 0 and len(hits) >= limit:
            break
    return hits


def duplicate_guids(entries: Iterable[AssetEntry]) -> list[dict]:
    buckets: dict[str, list[AssetEntry]] = {}
    for entry in entries:
        buckets.setdefault(entry.guid, []).append(entry)
    duplicates = []
    for guid, items in sorted(buckets.items()):
        if len(items) > 1:
            duplicates.append({"guid": guid, "paths": [item.path for item in items]})
    return duplicates


def iter_assets_requiring_meta(project: Path) -> Iterable[Path]:
    for root in source_roots(project):
        for path in sorted(root.rglob("*")):
            if path.name.endswith(".meta"):
                continue
            if path == root:
                continue
            yield path


def doctor_project(project: Path) -> dict:
    require_project(project)
    entries = scan_meta_entries(project)

    orphan_meta = []
    for root in source_roots(project):
        for meta in sorted(root.rglob("*.meta")):
            if not asset_path_from_meta(meta).exists():
                orphan_meta.append(normalize_rel(meta, project))

    missing_meta = []
    for asset in iter_assets_requiring_meta(project):
        meta = Path(str(asset) + ".meta")
        if not meta.is_file():
            missing_meta.append(normalize_rel(asset, project))

    duplicates = duplicate_guids(entries)
    return {
        "project": str(project.resolve()),
        "summary": {
            "asset_count": len(entries),
            "duplicate_guid_count": len(duplicates),
            "orphan_meta_count": len(orphan_meta),
            "missing_meta_count": len(missing_meta),
        },
        "duplicates": duplicates,
        "orphan_meta_files": orphan_meta,
        "missing_meta_assets": missing_meta,
    }


def target_to_guid(project: Path, target: str) -> tuple[str, str | None]:
    if GUID_RE.match(target):
        return target.lower(), None

    path = Path(target)
    if not path.is_absolute():
        path = project / target
    if str(path).lower().endswith(".meta"):
        path = asset_path_from_meta(path)

    meta = Path(str(path) + ".meta")
    if not meta.is_file():
        raise AssetDbError(f"找不到 .meta: {meta}", code="meta_not_found")
    guid = read_meta_guid(meta)
    if not guid:
        raise AssetDbError(f".meta 内没有 guid: {meta}", code="guid_not_found")
    return guid, normalize_rel(path, project)


def iter_dump_kv(dump_file: Path) -> Iterable[tuple[str, str]]:
    key = None
    with dump_file.open("r", encoding="ascii") as fh:
        for line in fh:
            if line.startswith("K "):
                key = line[2:].strip()
            elif line.startswith("V ") and key is not None:
                yield key, line[2:].strip()
                key = None


def current_artifact_id_from_dump(current_revisions_dump: Path, lmdb_guid: str) -> str | None:
    for _, value in iter_dump_kv(current_revisions_dump):
        if value[:32] == lmdb_guid:
            return value[-32:]
    return None


def metainfo_value_from_dump(meta_info_dump: Path, artifact_id: str) -> str | None:
    for key, value in iter_dump_kv(meta_info_dump):
        if key == artifact_id:
            return value
    return None


def run_lmdb_dump(dump_exe: Path, env_file: Path, subdb: str, out: Path):
    if not dump_exe.is_file():
        raise AssetDbError(
            f"缺少 LMDB dumper: {dump_exe}。先运行 bin/build-lmdb-dump.ps1",
            code="dump_exe_not_found",
        )
    with out.open("w", encoding="ascii") as fh:
        completed = subprocess.run(
            [str(dump_exe), str(env_file), subdb],
            stdout=fh,
            stderr=subprocess.PIPE,
            text=True,
        )
    if completed.returncode != 0:
        raise AssetDbError(
            f"dump {subdb} 失败: {completed.stderr.strip()}",
            code="lmdb_dump_failed",
        )


def ensure_artifact_dumps(
    project: Path,
    dump_exe: Path = DEFAULT_DUMP_EXE,
    refresh: bool = False,
    ttl_seconds: int = CACHE_TTL_SECONDS,
) -> tuple[Path, Path]:
    artifact_db = project / "Library" / "ArtifactDB"
    if not artifact_db.is_file():
        raise AssetDbError(f"{artifact_db} 不存在，工程可能尚未 import", code="artifact_db_not_found")

    out_dir = cache_dir(project)
    current_revisions = out_dir / "CurrentRevisions.hexdump"
    meta_info = out_dir / "ArtifactMetaInfo.hexdump"
    if refresh or not fresh(current_revisions, ttl_seconds):
        run_lmdb_dump(dump_exe, artifact_db, "CurrentRevisions", current_revisions)
    if refresh or not fresh(meta_info, ttl_seconds):
        run_lmdb_dump(dump_exe, artifact_db, "ArtifactIDToArtifactMetaInfo", meta_info)
    return current_revisions, meta_info


def content_hashes_on_disk(project: Path, value_hex: str) -> list[dict]:
    artifacts_dir = project / "Library" / "Artifacts"
    results: list[dict] = []
    seen: set[str] = set()
    byte_count = len(value_hex) // 2
    for offset in range(0, byte_count - 16 + 1):
        content_hash = value_hex[offset * 2 : offset * 2 + 32]
        if content_hash in seen:
            continue
        seen.add(content_hash)
        path = artifacts_dir / content_hash[:2] / content_hash
        if path.is_file():
            results.append(
                {
                    "content_hash": content_hash,
                    "path": str(path),
                    "size": path.stat().st_size,
                    "offset": offset,
                }
            )
    return results


def resolve_artifacts(
    project: Path,
    target: str,
    dump_exe: Path = DEFAULT_DUMP_EXE,
    refresh_lmdb: bool = False,
    ttl_seconds: int = CACHE_TTL_SECONDS,
) -> dict:
    require_project(project)
    guid, asset_path = target_to_guid(project, target)
    lmdb_guid = swap_nibbles(guid)
    current_revisions, meta_info = ensure_artifact_dumps(project, dump_exe, refresh_lmdb, ttl_seconds)

    artifact_id = current_artifact_id_from_dump(current_revisions, lmdb_guid)
    if not artifact_id:
        return {
            "target": target,
            "guid": guid,
            "asset_path": asset_path,
            "lmdb_guid": lmdb_guid,
            "artifact_id": None,
            "artifacts": [],
            "status": "no_current_revision",
        }

    value = metainfo_value_from_dump(meta_info, artifact_id)
    if not value:
        return {
            "target": target,
            "guid": guid,
            "asset_path": asset_path,
            "lmdb_guid": lmdb_guid,
            "artifact_id": artifact_id,
            "artifacts": [],
            "status": "missing_artifact_meta_info",
        }

    artifacts = content_hashes_on_disk(project, value)
    return {
        "target": target,
        "guid": guid,
        "asset_path": asset_path,
        "lmdb_guid": lmdb_guid,
        "artifact_id": artifact_id,
        "artifacts": artifacts,
        "status": "ok" if artifacts else "no_artifact_files_on_disk",
    }


def find_binary2text(project: Path, override: str | None = None) -> Path | None:
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override))
    if os.environ.get("UNITY_BINARY2TEXT"):
        candidates.append(Path(os.environ["UNITY_BINARY2TEXT"]))

    unity_source = os.environ.get("UNITY_SOURCE_ROOT")
    if unity_source:
        candidates.append(Path(unity_source) / "artifacts" / "Binary2Text" / "release_Win64_VS2019" / "binary2text.exe")
    candidates.append(Path("G:/agents-source/artifacts/Binary2Text/release_Win64_VS2019/binary2text.exe"))

    for base in ("C:/Program Files/Unity/Hub/Editor", "D:/Program Files/Unity/Hub/Editor"):
        hub = Path(base)
        if hub.is_dir():
            for exe in sorted(hub.glob("*/Editor/Data/Tools/binary2text.exe"), reverse=True):
                candidates.append(exe)

    project_drive = str(project.resolve())[:2]
    if project_drive:
        hub = Path(project_drive + "/Unity/Hub/Editor")
        if hub.is_dir():
            for exe in sorted(hub.glob("*/Editor/Data/Tools/binary2text.exe"), reverse=True):
                candidates.append(exe)

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def inspect_target(
    project: Path,
    target: str,
    bin2text: str | None = None,
    dump_exe: Path = DEFAULT_DUMP_EXE,
    refresh_lmdb: bool = False,
) -> dict:
    b2t = find_binary2text(project, bin2text)
    if not b2t:
        raise AssetDbError(
            "找不到 binary2text.exe。传 --bin2text 或设置 UNITY_BINARY2TEXT",
            code="binary2text_not_found",
        )

    resolved = resolve_artifacts(project, target, dump_exe=dump_exe, refresh_lmdb=refresh_lmdb)
    outputs = []
    base_name = Path(target).stem if not GUID_RE.match(target) else target
    for artifact in resolved["artifacts"]:
        content_hash = artifact["content_hash"]
        out = cache_dir(project) / f"{base_name}.{content_hash[:8]}.txt"
        completed = subprocess.run(
            [str(b2t), artifact["path"], str(out), "-detailed"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        outputs.append(
            {
                "content_hash": content_hash,
                "artifact_path": artifact["path"],
                "text_path": str(out) if completed.returncode == 0 else None,
                "returncode": completed.returncode,
                "stderr": completed.stderr.strip(),
            }
        )
    return {
        "target": target,
        "binary2text": str(b2t),
        "resolved": resolved,
        "outputs": outputs,
    }


def is_yaml_asset(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(5) == b"%YAML"
    except OSError:
        return False


def references_for_target(
    project: Path,
    target: str,
    bin2text: str | None = None,
    dump_exe: Path = DEFAULT_DUMP_EXE,
    refresh_lmdb: bool = False,
    refresh_index: bool = False,
) -> dict:
    require_project(project)
    entries = load_index(project, refresh=refresh_index)
    by_guid = guid_map(entries)
    self_guid, asset_path = target_to_guid(project, target)

    guids: set[str] = set()
    source = "yaml"
    text_outputs = []
    source_path = project / asset_path if asset_path else None
    if source_path and source_path.is_file() and is_yaml_asset(source_path):
        data = source_path.read_bytes()
        for match in YAML_GUID_RE.finditer(data):
            guids.add(match.group(1).decode("ascii").lower())
    else:
        source = "binary2text"
        inspected = inspect_target(project, target, bin2text, dump_exe, refresh_lmdb)
        text_outputs = inspected["outputs"]
        for item in text_outputs:
            text_path = item.get("text_path")
            if not text_path:
                continue
            text = Path(text_path).read_text(encoding="utf-8", errors="ignore")
            for match in B2T_GUID_RE.finditer(text):
                guids.add(match.group(1).lower())

    guids.discard(self_guid)
    refs = []
    for guid in sorted(guids):
        if guid.startswith("0000000"):
            refs.append({"guid": guid, "path": None, "status": "builtin"})
        elif guid in by_guid:
            refs.append({"guid": guid, "path": by_guid[guid].path, "status": "resolved"})
        else:
            refs.append({"guid": guid, "path": None, "status": "not_found"})

    return {
        "target": target,
        "guid": self_guid,
        "asset_path": asset_path,
        "source": source,
        "text_outputs": text_outputs,
        "references": refs,
        "summary": {
            "total": len(refs),
            "resolved": sum(1 for item in refs if item["status"] == "resolved"),
            "builtin": sum(1 for item in refs if item["status"] == "builtin"),
            "not_found": sum(1 for item in refs if item["status"] == "not_found"),
        },
    }


def output(payload: dict, as_json: bool):
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        human_output(payload)


def human_output(payload: dict):
    kind = payload.get("kind")
    if kind == "index":
        print(f"{payload['entry_count']} assets indexed -> {payload['cache']}")
    elif kind == "search":
        for item in payload["results"]:
            print(f"{item['guid']}\t{item['path']}\t{item['type']}")
        print(f"Summary: {payload['count']} / {payload['entry_count']} matched")
    elif kind == "doctor":
        summary = payload["summary"]
        print(
            "Summary: "
            f"{summary['asset_count']} assets, "
            f"{summary['duplicate_guid_count']} duplicate GUIDs, "
            f"{summary['orphan_meta_count']} orphan metas, "
            f"{summary['missing_meta_count']} missing metas"
        )
        for dup in payload["duplicates"]:
            print(f"DUPLICATE {dup['guid']}: {' | '.join(dup['paths'])}")
        for path in payload["orphan_meta_files"]:
            print(f"ORPHAN_META {path}")
        for path in payload["missing_meta_assets"]:
            print(f"MISSING_META {path}")
    elif kind == "resolve":
        print(f"guid: {payload['guid']}")
        print(f"artifact_id: {payload.get('artifact_id')}")
        print(f"status: {payload['status']}")
        for item in payload["artifacts"]:
            print(f"{item['content_hash']}\t{item['path']}\t{item['size']}")
    elif kind == "inspect":
        for item in payload["outputs"]:
            if item["text_path"]:
                print(item["text_path"])
            else:
                print(f"FAILED {item['artifact_path']}: {item['stderr']}", file=sys.stderr)
    elif kind == "refs":
        print(f"{payload['asset_path'] or payload['target']} references {payload['summary']['total']} assets")
        for item in payload["references"]:
            print(f"{item['guid']}\t{item['status']}\t{item['path'] or ''}")
        s = payload["summary"]
        print(f"Summary: {s['resolved']} resolved / {s['builtin']} builtin / {s['not_found']} not found")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def add_common_lmdb_args(parser: argparse.ArgumentParser):
    parser.add_argument("--dump-exe", default=str(DEFAULT_DUMP_EXE), help="unity_lmdb_dump.exe 路径")
    parser.add_argument("--refresh-lmdb", action="store_true", help="重新 dump ArtifactDB 缓存")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Standalone Unity AssetDatabase snapshot CLI")
    parser.add_argument("--json", action="store_true", help="输出 JSON，适合 Agent 调用")
    parser.add_argument("--refresh-cache", action="store_true", help="刷新 guid 索引缓存")
    parser.add_argument("--cache-ttl", type=int, default=CACHE_TTL_SECONDS, help="缓存有效秒数")

    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("index", help="扫描 .meta 并构建 guid 索引")
    p.add_argument("project")

    p = sub.add_parser("search", help="按路径/文件名/guid 搜索 asset")
    p.add_argument("project")
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--type", dest="asset_type")
    p.add_argument("--folder")
    p.add_argument("--limit", type=int, default=50)

    p = sub.add_parser("doctor", help="检查重复 guid、孤儿 .meta、缺失 .meta")
    p.add_argument("project")

    p = sub.add_parser("resolve", help="guid/asset -> Library/Artifacts 文件")
    p.add_argument("project")
    p.add_argument("target")
    add_common_lmdb_args(p)

    p = sub.add_parser("inspect", help="asset -> binary2text 文本")
    p.add_argument("project")
    p.add_argument("target")
    p.add_argument("--bin2text")
    add_common_lmdb_args(p)

    p = sub.add_parser("refs", help="查 asset 引用的外部 guid")
    p.add_argument("project")
    p.add_argument("target")
    p.add_argument("--bin2text")
    add_common_lmdb_args(p)

    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> dict:
    project = Path(args.project).resolve() if hasattr(args, "project") else None

    if args.command == "index":
        require_project(project)
        entries = scan_meta_entries(project)
        write_index(project, entries)
        return {
            "kind": "index",
            "ok": True,
            "project": str(project),
            "entry_count": len(entries),
            "cache": str(index_cache_path(project)),
        }

    if args.command == "search":
        require_project(project)
        entries = load_index(project, args.refresh_cache, args.cache_ttl)
        hits = search_entries(entries, args.query, args.asset_type, args.folder, args.limit)
        return {
            "kind": "search",
            "ok": True,
            "project": str(project),
            "query": args.query,
            "entry_count": len(entries),
            "count": len(hits),
            "results": [hit.to_dict() for hit in hits],
        }

    if args.command == "doctor":
        report = doctor_project(project)
        report["kind"] = "doctor"
        report["ok"] = True
        return report

    if args.command == "resolve":
        payload = resolve_artifacts(
            project,
            args.target,
            Path(args.dump_exe),
            args.refresh_lmdb,
            args.cache_ttl,
        )
        payload["kind"] = "resolve"
        payload["ok"] = payload["status"] == "ok"
        return payload

    if args.command == "inspect":
        payload = inspect_target(project, args.target, args.bin2text, Path(args.dump_exe), args.refresh_lmdb)
        payload["kind"] = "inspect"
        payload["ok"] = any(item.get("text_path") for item in payload["outputs"])
        return payload

    if args.command == "refs":
        payload = references_for_target(
            project,
            args.target,
            args.bin2text,
            Path(args.dump_exe),
            args.refresh_lmdb,
            args.refresh_cache,
        )
        payload["kind"] = "refs"
        payload["ok"] = True
        return payload

    raise AssetDbError(f"unknown command: {args.command}", code="unknown_command")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    try:
        payload = run(args)
        output(payload, args.json)
        return 0 if payload.get("ok", False) else 3
    except AssetDbError as exc:
        if args.json:
            print(
                json.dumps(
                    {"ok": False, "error": {"code": exc.code, "message": str(exc)}},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            eprint(f"ERROR: {exc}")
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
