#!/usr/bin/env python
import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download subtitles or auto-captions for a YouTube video."
    )
    parser.add_argument("url", help="Video URL")
    parser.add_argument(
        "--outdir",
        default=".",
        help="Output directory for subtitle files",
    )
    parser.add_argument(
        "--langs",
        default="en-orig,en",
        help="Comma-separated subtitle language preference list",
    )
    parser.add_argument(
        "--sub-format",
        default="srt",
        help="Subtitle format to request, default: srt",
    )
    args = parser.parse_args()

    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    try:
        from yt_dlp import YoutubeDL
    except Exception as exc:  # pragma: no cover
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "yt_dlp_import_failed",
                    "message": str(exc),
                },
                ensure_ascii=False,
            )
        )
        return 1

    before = {p.name for p in outdir.glob("*.srt")}
    options = {
        "skip_download": True,
        "writeautomaticsub": True,
        "writesubtitles": True,
        "subtitleslangs": [lang.strip() for lang in args.langs.split(",") if lang.strip()],
        "subtitlesformat": args.sub_format,
        "outtmpl": str(outdir / "%(title)s [%(id)s].%(ext)s"),
        "quiet": True,
        "no_warnings": True,
    }

    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(args.url, download=True)

    after = sorted(p.name for p in outdir.glob("*.srt") if p.name not in before)
    result = {
        "ok": True,
        "id": info.get("id"),
        "title": info.get("title"),
        "subtitles": after,
        "output_dir": str(outdir),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
