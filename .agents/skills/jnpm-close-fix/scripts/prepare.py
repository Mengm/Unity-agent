"""Read Codebase MR metadata and render one JNPM comment. Never writes to JNPM."""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys

MR = re.compile(r"https://code\.byted\.org/([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)/merge_requests/([1-9]\d*)/?")
CL = re.compile(r"https://(?:workflow\.jn|jn-workflow)\.bytedance\.net/p4lab/change-requests/[1-9]\d*/?")


def lookup(url, issue):
    match = MR.fullmatch(url)
    if not match:
        raise ValueError("请使用 Codebase MR 详情页的完整链接")
    repo, number = match.groups()
    cli = shutil.which("bytedcli.cmd" if os.name == "nt" else "bytedcli")
    if not cli:
        raise ValueError("找不到 bytedcli，请通过 Codebase 页面核对")
    proc = subprocess.run([cli, "--json", "codebase", "mr", "get", number, "-R", repo],
                          capture_output=True, timeout=60)
    if proc.returncode:
        raise ValueError(f"无法读取 {url}，请核对登录或通过 Codebase 页面核对")
    data = json.loads(proc.stdout.decode("utf-8-sig"))["data"]
    mr = data["merge_request"]
    if mr["URL"].rstrip("/") != url.rstrip("/") or str(mr["Number"]) != number:
        raise ValueError("Codebase 返回的 MR 与请求不符")
    text = (mr.get("Title") or "") + "\n" + (mr.get("Description") or "")
    mentioned = bool(re.search(rf"(?:#|/projects/issues/){issue}(?!\d)", text))
    return dict(url=mr["URL"], number=number, title=mr["Title"], status=mr["Status"],
                target=mr["TargetBranchName"], merged_at=mr.get("MergedAt"),
                merge_commit=mr.get("MergeCommitId"), mentions_issue=mentioned)


def render(issue, mrs, principle, verification, release=None):
    notes = []
    parts = [principle.strip()]
    for mr in mrs:
        if not mr["mentions_issue"]:
            notes.append(f'MR !{mr["number"]} 未明示 #{issue}，需依据变更内容或同源修复记录核实关联')
        if mr["status"] == "merged":
            status = "已合入 " + mr["target"]
        else:
            status = "未合入（" + mr["status"] + "）"
            notes.append(f'MR !{mr["number"]} 未合入，核对工作流和用户指定的完成条件')
        parts.append((f'MR !{mr["number"]}', mr["url"], status + "。"))
    if release:
        number, url = release
        if not re.fullmatch("[1-9][0-9]*", number) or not CL.fullmatch(url):
            raise ValueError("发布记录需要实际 CL 号和对应的 P4Lab 详情链接")
        parts.append(("发布 CL " + number, url, "。"))
    parts.append(verification.strip())
    if not parts[0] or not parts[-1]:
        raise ValueError("需提供修复原理及实际验证情况")
    plain, rich = [], []
    for item in parts:
        if isinstance(item, str):
            plain.append(item)
            rich.append(html.escape(item))
        else:
            label, url, tail = item
            plain.append(f"{label}（{url}）{tail}")
            rich.append(f'<a href="{html.escape(url)}">{label}</a>{html.escape(tail)}')
    return {"issue_id": issue, "mrs": mrs, "review": notes, "text": "".join(plain),
            "html": "<p>" + "".join(rich) + "</p>"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue", required=True, type=int)
    parser.add_argument("--mr", required=True, action="append", help="完整详情链接，可重复")
    parser.add_argument("--principle", required=True, help="触发条件、故障原因及修复行为")
    parser.add_argument("--verification", required=True, help="实际结果、范围和限制")
    parser.add_argument("--release", nargs=2, metavar=("CL", "P4LAB_URL"))
    args = parser.parse_args()
    if args.issue < 1:
        parser.error("工单号必须为正整数")
    try:
        links = dict.fromkeys(u.rstrip("/") for u in args.mr)
        mrs = [lookup(url, args.issue) for url in links]
        result = render(args.issue, mrs, args.principle, args.verification, args.release)
    except (KeyError, TypeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
