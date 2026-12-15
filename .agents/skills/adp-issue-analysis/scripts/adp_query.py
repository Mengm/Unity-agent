"""Read-only ADP metadata lookup. No download URL requests or redirects."""
import argparse
from http.client import HTTPSConnection, HTTPException
import json
from pathlib import Path
import re
import runpy
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit

HOST = "api.jn.bytedance.net"
APPS = "/adp/v1/open-api/projects/apps"
UI = "/adp/projects/t3/apps"
FIELDS = {
    "project": "projectKey", "platform": "platformName", "platform_id": "platformId",
    "app_version": "appVersion", "package_version": "packageVersion",
    "hotfix_version": "hotfixVersion", "build_metadata": "buildMetadata",
    "patch_version": "patchVersion",
}


class Failure(Exception):
    def __init__(self, status="tool_error", message="Invalid ADP metadata"):
        self.status = status
        self.message = message


def token():
    helper = Path(__file__).resolve().parents[2] / "jnpm-cli/scripts/workflow_tokens.py"
    try:
        return runpy.run_path(str(helper))["read_token"]("adp")
    except RuntimeError:
        raise Failure("permission_denied", "ADP credential unavailable. Check setup and dependencies.") from None


def get_payload(path, credential):
    connection = HTTPSConnection(HOST, timeout=20)
    try:
        connection.request("GET", path, headers={"PRIVATE-TOKEN": credential})
        response = connection.getresponse()
        if response.status in (401, 403):
            raise Failure("permission_denied", "ADP access denied")
        if response.status in (404, 405) and path.startswith(APPS + "?"):
            raise Failure("unsupported", "ADP OpenAPI list route unavailable")
        if response.status != 200:
            raise Failure(message=f"ADP HTTP {response.status}")
        body = json.load(response)
    finally:
        connection.close()
    if not isinstance(body, dict):
        raise Failure()
    code = str(body.get("errorCode"))
    # ADP can reject PRIVATE-TOKEN authentication inside an HTTP 200 envelope.
    if code in ("401", "403", "2005"):
        raise Failure("permission_denied", "ADP access denied")
    if code != "0" or not isinstance(body.get("payload"), dict):
        raise Failure(message="ADP rejected request or returned an invalid payload")
    return body["payload"]


def positive(value):
    if not re.fullmatch(r"[1-9][0-9]{0,17}", str(value)):
        raise ValueError("Expected a positive numeric ID or page")
    return int(value)


def parse_ui(url, detail):
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc != "workflow.jn.bytedance.net" or parts.fragment
            or any(c.isspace() for c in url)):
        raise ValueError("Invalid ADP URL")
    if detail:
        if not parts.path.startswith(UI + "/") or parts.query:
            raise ValueError("Expected an ADP app detail URL")
        return positive(parts.path[len(UI) + 1:])
    if parts.path != UI:
        raise ValueError("Expected an ADP search URL")
    pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True, errors="strict")
    params = dict(pairs)
    if len(params) != len(pairs) or set(params) - {"query", "page"} or not params.get("query"):
        raise ValueError("Only query and optional page are supported")
    return params["query"], positive(params.get("page", 1))


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("detail", "files"):
        sub = commands.add_parser(command, allow_abbrev=False)
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("--app-id", type=positive)
        source.add_argument("--url")
    sub = commands.add_parser("search", allow_abbrev=False)
    source = sub.add_mutually_exclusive_group()
    source.add_argument("--query")
    source.add_argument("--url")
    sub.add_argument("--project", choices=["t3"], default="t3")
    sub.add_argument("--page", type=positive)
    sub.add_argument("--page-size", type=int, choices=range(1, 51), default=10, metavar="1-50")
    sub.add_argument("--max-pages", type=int, choices=range(1, 11), default=3, metavar="1-10")
    filter_names = [*FIELDS, "adp_version", "file_name"]
    for field in filter_names:
        if field != "project":
            sub.add_argument("--" + field.replace("_", "-"))
    args = parser.parse_args(argv)
    try:
        if args.command != "search":
            if args.url is not None:
                args.app_id = parse_ui(args.url, True)
            return args
        if args.url is not None:
            if args.page is not None:
                parser.error("Use the page in the URL or --page separately")
            args.query, args.page = parse_ui(args.url, False)
        args.page = args.page or 1
        if args.platform_id is not None:
            positive(args.platform_id)
        if args.adp_version is not None and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.adp_version):
            parser.error("Expected an ADP display version major.minor.patch")
        args.filters = {k: vars(args)[k] for k in filter_names if vars(args)[k] is not None}
        if args.query is None and args.filters.keys() <= {"project", "platform", "platform_id"}:
            parser.error("Supply a query, version, build identifier or filename")
        for value in [args.query, *args.filters.values()]:
            if value is not None and (not value.strip() or len(value) > 256 or
                                      re.search(r"[\x00-\x1f\x7f]|://", value)):
                parser.error("Invalid search term")
    except ValueError:
        parser.error("Invalid ADP URL, page or platform ID")
    return args


def scalar(value):
    if type(value) in (str, int) and re.fullmatch(r"[\w.+:@ -]{1,200}", str(value)):
        return str(value)
    return None


def attributes(app, name):
    for attr in app.get("customAttributes") or []:
        if isinstance(attr, dict) and attr.get("name") == name and isinstance(attr.get("values"), list):
            yield from attr["values"]


def alfred_links(*apps):
    links = set()
    for app in apps:
        for raw in [app.get("alfred_build_url"), *attributes(app, "alfred_build_url")]:
            if not isinstance(raw, str):
                continue
            clean = re.split(r"[?#]", raw.strip(), 1)[0]
            if re.fullmatch(r"https://(?:workflow\.jn|jn-workflow)\.bytedance\.net"
                            r"/alfred/(?:projects/t3/)?jobs/t3/[\w./%-]+", clean):
                links.add(clean)
    return sorted(links)


def alfred_identity(links):
    if len(links) == 1:
        path = urlsplit(links[0]).path
        match = re.fullmatch(r"/alfred/(?:projects/t3/)?jobs(/t3/[\w./-]+?)/-/builds?/([0-9]+)/?", path)
        if match and not {".", "..", ""}.intersection(match[1][1:].split("/")):
            return {"job_path": match[1], "build_id": match[2]}
    return None


def project_key(app):
    project = app.get("project")
    nested = project.get("name") if isinstance(project, dict) else project
    names = set()
    for value in (app.get("projectKey"), nested):
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise Failure()
            names.add(value.casefold())
    if len(names) > 1:
        raise Failure(message="Conflicting ADP project names")
    return next(iter(names), None)


def platform_key(value):
    name = value.casefold()
    return "windows" if name in ("windowsplayer", "standalonewindows64") else name


def fields(app):
    data = {key: scalar(app.get(src)) for key, src in FIELDS.items()}
    data["project"] = project_key(app)
    if data["project"] and data["project"] != "t3":
        raise Failure(message="ADP returned a different project")
    platform = app.get("platform")
    if isinstance(platform, dict):
        data["platform_id"] = data["platform_id"] or scalar(platform.get("id"))
        data["platform_name"] = scalar(platform.get("name"))
        data["platform"] = data["platform"] or scalar(platform.get("fullName")) or data["platform_name"]
    else:
        data["platform"] = data["platform"] or scalar(platform)
        data["platform_name"] = None
    parts = [scalar(app.get(key)) for key in ("majorVersion", "minorVersion", "patchVersion")]
    data["adp_version"] = ".".join(parts) if all(parts) else None
    data["build_time"] = scalar(app.get("buildTime")) or next(
        (scalar(v) for v in attributes(app, "build_time") if scalar(v)), None)
    for key, name in (("project_cl", "stream_changelist_id"), ("unity_cl", "stream_unity_changelist_id"),
                      ("resource_cl", "stream_res_changelist_id"), ("branch", "stream_name")):
        values = {scalar(v) for v in attributes(app, name)}
        value = next(iter(values)) if len(values) == 1 else None
        data[key] = value if key == "branch" or (value and value.isdecimal()) else None
    return data


def file_metadata(app):
    files = app.get("files")
    if files is None:
        return [], []
    if not isinstance(files, list):
        raise Failure()
    result, deleted_packages = [], []
    for item in files:
        if not isinstance(item, dict):
            raise Failure()
        deleted = str(item.get("isDeleted", False)).casefold()
        if deleted not in ("false", "0", "true", "1"):
            raise Failure(message="Invalid ADP file deletion flag")
        name = item.get("fullName")
        if not isinstance(name, str) or not re.fullmatch(r"[^\\/:?&#\x00-\x1f]{1,255}", name):
            raise Failure(message="Invalid ADP filename")
        if deleted in ("true", "1"):
            if name.lower().endswith((".zip", ".apk")):
                deleted_packages.append(name)
        else:
            result.append(dict(id=scalar(item.get("id")), full_name=name, size=scalar(item.get("size"))))
    return result, deleted_packages


def pc_packages(data, files, deleted):
    """Only T3 PC archives with a version and build identifier, never auxiliary ZIPs."""
    if not data["adp_version"] or not data["build_metadata"]:
        return None
    version = re.escape(data["adp_version"] + "." + data["build_metadata"])
    pattern = re.compile(r"t3_.+_v" + version + r"_.+\.zip", re.IGNORECASE)
    return {"active": [f["full_name"] for f in files if pattern.fullmatch(f["full_name"])],
            "deleted": [name for name in deleted if pattern.fullmatch(name)]}


def candidate(summary, detail, filters):
    app_id = positive(summary.get("id"))
    if positive(detail.get("id")) != app_id:
        raise Failure(message="Unexpected app ID")
    data = fields(summary)
    conflicts = []
    for key, value in fields(detail).items():
        if value is not None:
            if data[key] is not None and data[key] != value:
                conflicts.append(key)
            data[key] = value
    files, deleted_packages = file_metadata(detail)
    links = alfred_links(summary, detail)
    matched, unknown, different = [], [], []
    for key, wanted in filters.items():
        value = data.get(key)
        if key == "file_name":
            names = [f["full_name"] for f in files]
            if names.count(wanted) > 1:
                conflicts.append(key)
            value = wanted if wanted in names else ("" if detail.get("files") is not None else None)
        if key in conflicts or value is None:
            unknown.append(key)
        elif value == wanted or (key == "platform" and platform_key(value) == platform_key(wanted)):
            matched.append(key)
        else:
            different.append(key)
    platform = platform_key(data["platform"] or filters.get("platform", ""))
    extension = {"windows": ".zip", "android": ".apk"}.get(platform)
    pc = pc_packages(data, files, deleted_packages) if platform == "windows" else None
    if not files or (extension and not any(f["full_name"].lower().endswith(extension) for f in files)):
        unknown.append("files")
    elif pc is not None and len(pc["active"]) != 1:
        unknown.append("pc_package")
    if len(links) > 1:
        conflicts.append("alfred_build_url")
    # The ADP display version is a clue, never a substitute for a reported app version.
    hints = {}
    if data["adp_version"] and "adp_version" not in conflicts:
        for key in ("app_version", "package_version"):
            if key in filters:
                hints[key] = data["adp_version"] == filters[key]
    return dict(app_id=app_id, **data, files=files, deleted_packages=deleted_packages,
                pc_packages=pc, files_reported=detail.get("files") is not None,
                matched_fields=matched, unverified_fields=unknown,
                differing_fields=different, conflicting_fields=conflicts,
                adp_version_matches_hint=hints.get("app_version"),
                adp_version_matches_package_hint=hints.get("package_version"),
                alfred_identity=alfred_identity(links),
                alfred_build_url=links[0] if len(links) == 1 else None, alfred_build_urls=links)


def query_matches(entry, term):
    # The OpenAPI list ignores the web UI's query. Compare only sanitized metadata.
    fields = ("adp_version", "build_metadata", "branch", "project_cl", "unity_cl", "resource_cl",
              "app_version", "package_version", "hotfix_version")
    values = [entry[k] for k in fields] + entry["alfred_build_urls"] + entry["deleted_packages"]
    values.extend(f["full_name"] for f in entry["files"])
    return any(term.casefold() in v.casefold() for v in values if v)


def search(args, get, coverage):
    found = []
    seen = set()
    total = None
    coverage.update(start_page=args.page, page_size=args.page_size, pages_read=0,
                    start_offset=(args.page - 1) * args.page_size, rows_read=0, filter_scope="local_metadata",
                    apps_checked=0, other_projects_skipped=0, complete=False, stop="page_limit")
    for page in range(args.page, args.page + args.max_pages):
        params = {"offset": (page - 1) * args.page_size, "limit": args.page_size}
        payload = get(APPS + "?" + urlencode(params))
        items = payload.get("items")
        if not isinstance(items, list) or len(items) > args.page_size:
            raise Failure()
        coverage.update(end_page=page, pages_read=coverage["pages_read"] + 1)
        coverage["rows_read"] += len(items)
        reported = payload.get("total")
        if reported is not None:
            if not re.fullmatch("[0-9]+", str(reported)) or (total is not None and int(reported) != total):
                raise Failure(message="Invalid or unstable ADP total")
            total = int(reported)
            coverage["total_rows"] = total
        count = (page - 1) * args.page_size + len(items)
        if total is not None:
            past_total = count > total and (seen or items)
            early_end = len(items) < args.page_size and count < total
            if past_total or early_end:
                raise Failure(message="Inconsistent ADP page size or total")
        for item in items:
            if not isinstance(item, dict):
                raise Failure()
            app_id = positive(item.get("id"))
            if app_id in seen:
                raise Failure(message="Overlapping ADP pages")
            seen.add(app_id)
            if project_key(item) not in (None, args.project):
                coverage["other_projects_skipped"] += 1
                continue
            if args.platform or args.platform_id:
                meta = fields(item)
                if args.platform_id and meta["platform_id"] and args.platform_id != meta["platform_id"]:
                    continue
                if args.platform and meta["platform"] and platform_key(args.platform) != platform_key(meta["platform"]):
                    continue
            entry = candidate(item, get(f"{APPS}/{app_id}"), args.filters)
            coverage["apps_checked"] += 1
            if not entry["differing_fields"] and (not args.query or query_matches(entry, args.query)):
                found.append(entry)
        if len(items) < args.page_size or (total is not None and count >= total):
            coverage.update(complete=args.page == 1, stop="end" if args.page == 1 else "later_start")
            break

    if len(found) > 1:
        status = "ambiguous"
    elif not found:
        status = "not_found" if coverage["complete"] else "incomplete"
    else:
        item = found[0]
        identity = {"app_version", "build_metadata", "file_name"} & set(item["matched_fields"])
        verified = identity and not item["unverified_fields"] and not item["conflicting_fields"]
        status = "exact" if coverage["complete"] and verified else "partial"
    return dict(ok=True, match_status=status, candidates=found, coverage=coverage)


def execute(args):
    coverage = {}
    try:
        credential = token()

        def get(path):
            return get_payload(path, credential)

        if args.command == "search":
            return search(args, get, coverage)
        app = get(f"{APPS}/{args.app_id}")
        item = candidate({"id": args.app_id}, app, {"project": "t3"})
        if args.command == "files":
            return dict(ok=True, app_id=args.app_id, project=item["project"], files=item["files"],
                        files_reported=item["files_reported"], pc_packages=item["pc_packages"])
        return dict(ok=True, candidate=item)
    except Failure as error:
        status, message = error.status, error.message
    except (OSError, HTTPException, ValueError, TypeError, OverflowError):
        status, message = "tool_error", "ADP transport, response or local dependency error"
    coverage.update(complete=False, stop="error")
    return dict(ok=False, status=status, error=message, coverage=coverage)


def main(argv=None):
    result = execute(arguments(argv))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
