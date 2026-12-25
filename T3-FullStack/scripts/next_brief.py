"""Draft the next MR task brief from the previous report and the V4 design doc.

Usage:
  python next_brief.py --report <MRn-report.md> --doc JNFS-async-unload-T3-v4.md --next MR2 --out MR2-task-brief.md

It extracts, for MR<n+1>:
  - the "MR<n+1> ..." row of section 12 (implementation order) in the design doc;
  - the "未覆盖边界" bullets of the previous report;
  - the previous brief's headings as a skeleton (when --template is given).
The output is a reviewable draft: fill in T-items and file lists before handing it out.
"""

import argparse
import re
from pathlib import Path


def section(text, title):
    """Return the body of a markdown section whose heading starts with title."""
    lines = text.splitlines()
    out, inside = [], False
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().startswith(title)
            continue
        if inside:
            out.append(line)
    return "\n".join(out).strip()


def mr_row(doc_text, mr):
    """Return the `| MRn ... | ... | ... |` table row from section 12."""
    body = section(doc_text, "12.")
    for line in body.splitlines():
        if re.match(rf"^\|\s*{re.escape(mr)}\b", line):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 3:
                return {"stage": cells[0], "scope": cells[1], "evidence": cells[2]}
    return None


def uncovered(report_text):
    for title in ("未覆盖边界", "边界", "放量前置"):
        body = section(report_text, title)
        bullets = [ln.strip() for ln in body.splitlines() if ln.strip().startswith(("-", "*"))]
        if bullets:
            return bullets
    return []


def template_headings(template_text):
    return [ln for ln in template_text.splitlines() if re.match(r"^#{1,3} ", ln)]


def build(args):
    report = Path(args.report).read_text(encoding="utf-8-sig")
    doc = Path(args.doc).read_text(encoding="utf-8-sig")
    row = mr_row(doc, args.next)
    if not row:
        raise ValueError(f"No {args.next} row in section 12 of {args.doc}")
    gaps = uncovered(report)
    lines = [
        f"# T3 JNFS 异步卸载 V4 —— {args.next} 任务执行书（草稿）",
        "",
        "> 由 scripts/next_brief.py 从上一份 MR 报告与 V4 设计稿自动起草；交付前补齐 T 项编号、文件清单和绝对约束。",
        "",
        "## 1. 任务目标与范围边界",
        "",
        f"本任务在 {args.prev} 之后串行执行 V4 中的 **{row['stage']}**：{row['scope']}。",
        "",
        f"- 交付证据：{row['evidence']}",
        f"- 对应设计稿章节：{args.doc} 第 {args.chapter or 'TODO'} 节",
        "",
        f"### {args.prev} 报告留下的未覆盖边界",
        "",
    ]
    lines += [f"- {g.lstrip('-* ').strip()}" for g in gaps] or ["- （上一份报告没有记录未覆盖边界）"]
    lines += ["", "## 2. 拆解任务清单", "", "- T0.1 TODO", ""]
    if args.template:
        headings = template_headings(Path(args.template).read_text(encoding="utf-8-sig"))
        lines += ["## 3. 模板结构参考（来自上一份 brief）", ""] + headings
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, help="MRn-report.md")
    parser.add_argument("--doc", default="JNFS-async-unload-T3-v4.md")
    parser.add_argument("--next", required=True, help="next stage, e.g. MR2")
    parser.add_argument("--prev", default="", help="previous stage, e.g. MR1")
    parser.add_argument("--chapter", default="", help="design doc chapter for this stage")
    parser.add_argument("--template", default="", help="previous MRn-task-brief.md as heading template")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if not args.prev:
        args.prev = "MR" + str(max(int(re.sub(r"\D", "", args.next) or 0) - 1, 0))
    text = build(args)
    Path(args.out).write_text(text, encoding="utf-8")
    print(f"Wrote {args.out} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
