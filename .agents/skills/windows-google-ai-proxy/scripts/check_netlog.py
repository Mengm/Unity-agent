"""Check per-request Chrome proxy decisions without printing URLs or headers."""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


def read_routes(netlog, hosts):
    events = netlog["events"]
    event_codes = netlog["constants"]["logEventTypes"]
    job_starts = {
        event_codes[name] for name in ("HTTP_STREAM_JOB_CONTROLLER", "URL_REQUEST_START_JOB")
        if name in event_codes
    }
    resolved = event_codes["PROXY_RESOLUTION_SERVICE_RESOLVED_PROXY_LIST"]
    routes = {host: set() for host in hosts}
    current_host = {}
    for event in events:
        code = event["type"]
        if code != resolved and code not in job_starts:
            continue
        source = event["source"]["id"]
        params = event.get("params", {})
        if code in job_starts:
            if "url" in params:
                current_host[source] = urlsplit(params["url"]).hostname
        else:
            host = current_host.get(source)
            if host in routes and "proxy_info" in params:
                routes[host].add(params["proxy_info"])
    return routes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("netlog", type=Path)
    parser.add_argument("--relay", required=True, metavar="HOST:PORT")
    parser.add_argument("--proxy-host", default="gemini.google.com")
    parser.add_argument("--direct-host", action="append", default=[])
    args = parser.parse_args()
    proxy_host = args.proxy_host.lower()
    expected = {host.lower(): "DIRECT" for host in args.direct_host}
    if proxy_host in expected:
        parser.error("a host cannot be both proxied and direct")
    expected[proxy_host] = "PROXY " + args.relay
    try:
        with args.netlog.open(encoding="utf-8-sig") as stream:
            routes = read_routes(json.load(stream), expected)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"Cannot read Chrome NetLog: {error}", file=sys.stderr)
        return 2
    for host, decisions in routes.items():
        print(f"{host}: {', '.join(sorted(decisions)) or 'no decision observed'}")
    return 0 if all(routes[host] == {rule} for host, rule in expected.items()) else 1


if __name__ == "__main__":
    sys.exit(main())
