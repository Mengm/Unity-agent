"""Inspect Granite GTS v6 stack metadata and page-file references."""

import argparse
import json
import struct
import sys
from pathlib import Path


def nodes(data, start, end):
    if not 0 <= start <= end <= len(data):
        raise ValueError("GDEX region outside the file")
    while start < end:
        if start + 8 > end:
            raise ValueError("Truncated GDEX header")
        tag, header = struct.unpack_from("<4sI", data, start)
        size = header >> 16
        payload = start + 8
        if header & 0x100:
            if payload + 4 > end:
                raise ValueError("Truncated GDEX long header")
            size |= struct.unpack_from("<I", data, payload)[0] << 16
            payload += 4
        start = payload + ((size + 3) & ~3)
        if start > end:
            raise ValueError("Truncated GDEX payload")
        yield tag, header & 255, payload, payload + size


def child(data, start, end, wanted):
    for tag, kind, first, last in nodes(data, start, end):
        if tag == wanted and kind == 1:
            return first, last
    raise ValueError(f"Missing GDEX struct {wanted!r}")


def read_text(data):
    end = next((i for i in range(0, len(data), 2) if data[i:i + 2] == b"\0\0"), len(data))
    return data[:end].decode("utf-16-le")


def inspect(path, item):
    data = path.read_bytes()
    if len(data) < 156 or data[:8] != b"GRPG\x06\0\0\0":
        raise ValueError("Expected Granite GTS v6")
    layers = struct.unpack_from("<I", data, 28)[0]
    page_count, page_offset = struct.unpack_from("<IQ", data, 132)
    metadata_size, metadata_offset = struct.unpack_from("<IQ", data, 144)
    region = child(data, metadata_offset, metadata_offset + metadata_size, b"META")
    region = child(data, *region, b"ATLS")
    region = child(data, *region, b"TXTS")
    textures = []
    for tag, kind, first, last in nodes(data, *region):
        if tag not in (b"TXTR", b"CUBE") or kind != 1:
            continue
        fields = {}
        for key, value_type, start, end in nodes(data, first, last):
            if key == b"NAME" and value_type == 2:
                fields["name"] = read_text(data[start:end])
            elif key in (b"WDTH", b"HGHT") and value_type == 3 and end - start == 4:
                fields["width" if key == b"WDTH" else "height"] = struct.unpack_from("<I", data, start)[0]
        if "name" not in fields:
            raise ValueError("Stack metadata has no name")
        textures.append(fields)
    page_record_size = 544
    if page_offset + page_count * page_record_size > len(data):
        raise ValueError("Page table outside the file")
    pages = []
    for i in range(page_count):
        offset = page_offset + i * page_record_size
        name = read_text(data[offset:offset + 512])
        size = struct.unpack_from("<Q", data, offset + 536)[0]
        pages.append(dict(name=name, size=size))
    result = dict(path=str(path.resolve()), layers=layers, texture_count=len(textures),
                  page_count=page_count)
    if item:
        item = item.casefold()
        result["item"] = item
        textures = [entry for entry in textures if entry["name"].casefold() == item]
        pages = [entry for entry in pages if entry["name"].casefold().endswith(f"-{item}.gtp")]
    return dict(result, textures=textures, pages=pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--item", help="Report only this exact stack and its named page files")
    args = parser.parse_args()
    print(json.dumps(inspect(args.file, args.item), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error) as error:
        sys.exit(f"GTS: {error}")
