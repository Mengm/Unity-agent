"""Rebuild local, human-readable reports from committed SQLite records."""
from collections import Counter
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time


def save(path, content):
    if path.suffix == ".json":
        content = json.dumps(content, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    f = NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False)
    temp = Path(f.name)
    try:
        with f:
            f.write(content)
        # Windows readers can briefly prevent replacement. Never truncate the old report.
        for delay in (0.05, 0.1, 0.2, 0.4):
            try:
                temp.replace(path)
                return
            except PermissionError:
                time.sleep(delay)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def markdown(issue, report):
    lines = [f"# JNPM #{issue} · 只读调查", "", report["conclusion"], "",
             f"根因：{report['root_cause']} · 分类：{report['classification']} · "
             f"{report['rounds']} 轮 · 停止原因：{report['stop_reason']}", "",
             f"版本：{report['version']}", "", f"假设：{report['hypothesis']}"]
    for label, key in [("证据", "evidence"), ("反证或矛盾", "contradictions"), ("缺口", "gaps")]:
        lines.extend(["", f"## {label}", ""])
        lines.extend(f"- {item}" for item in report[key] or ["无记录"])
    lines.extend(["", "## 独立复核", ""])
    lines.extend([f"- {r['verdict']}：{r['notes']}" for r in report["reviews"]] or ["未复核"])
    lines.extend(["", "## 下一步", "", report["next_steps"], ""])
    return "\n".join(lines)


def export(directory, summary, items):
    folder = directory / "investigations" / summary["batch"]
    folder.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    lines = [f"# JNPM 调查批次 {summary['batch']}", "", "仅本地调查，未修改 JNPM。", ""]
    for job, item in zip(items, summary["items"], strict=True):
        if job["state"] != "done":
            lines.append(f"- #{job['issue']}：{job['state']}")
            continue
        target = folder / job["key"]
        target.mkdir(exist_ok=True)
        report = json.loads(job["report"])
        report.update(issue=job["issue"], key=job["key"], generation=job["generation"],
                      batch=job["batch"], history=json.loads(job["history"]))
        save(target / "report.json", report)
        save(target / "report.md", markdown(job["issue"], report))
        counts[report["classification"]] += 1
        item.update(classification=report["classification"], root_cause=report["root_cause"],
                    report=f"{job['key']}/report.md")
        lines.append(f"- [#{job['issue']}]({item['report']})：{item['classification']} / "
                     f"{item['root_cause']} — {report['conclusion']}；下一步：{report['next_steps']}")
    summary["counts"] = dict(counts)
    lines.extend(["", f"已调查 {sum(counts.values())}/{len(items)}，批次结束：{summary['finished']}", ""])
    save(folder / "summary.md", "\n".join(lines))
    save(folder / "summary.json", summary)
    return folder
