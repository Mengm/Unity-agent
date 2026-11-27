#!/usr/bin/env python
import argparse
import re
import sys
from pathlib import Path


def srt_to_plain_text(text: str) -> str:
    cues = []
    current_lines = []

    def flush_current() -> None:
        if not current_lines:
            return
        cues.append(re.sub(r"\s+", " ", " ".join(current_lines)).strip())
        current_lines.clear()

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush_current()
            continue
        if re.fullmatch(r"\d+", line):
            continue
        if "-->" in line:
            continue
        current_lines.append(line)

    flush_current()
    return "\n".join(cue for cue in cues if cue)


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert SRT subtitles to plain transcript text.")
    parser.add_argument("srt_file", help="Path to .srt file")
    parser.add_argument(
        "--output",
        help="Optional output .txt path. Defaults to same basename with .txt",
    )
    args = parser.parse_args()

    src = Path(args.srt_file).resolve()
    if not src.exists():
        print(f"Missing input file: {src}", file=sys.stderr)
        return 1

    dst = Path(args.output).resolve() if args.output else src.with_suffix(".txt")
    plain = srt_to_plain_text(src.read_text(encoding="utf-8", errors="ignore"))
    dst.write_text(plain, encoding="utf-8")
    print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
