"""Read Material and Shader fields from little-endian Unity SerializedFile v22."""

import argparse
import json
import re
import struct
import sys
from pathlib import Path


class Reader:
    def __init__(self, data, pos, limit):
        if not 0 <= pos <= limit <= len(data):
            raise ValueError("Invalid serialized data range")
        self.data, self.pos, self.limit = data, pos, limit

    def take(self, size):
        if not 0 <= size <= self.limit - self.pos:
            raise ValueError(f"Read outside serialized data at offset {self.pos}")
        start = self.pos
        self.pos += size
        return self.data[start:self.pos]

    def values(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))

    def number(self, fmt):
        return self.values(fmt)[0]

    def count(self):
        value = self.number("i")
        if not 0 <= value <= 10_000_000:
            raise ValueError("Invalid serialized count")
        return value

    def cstring(self):
        end = self.data.index(0, self.pos, self.limit)
        return self.take(end - self.pos + 1)[:-1].decode("utf-8")

    def align(self):
        self.take((-self.pos) % 4)

    def string(self):
        text = self.take(self.number("i")).decode("utf-8", errors="replace")
        self.align()
        return text


def common_table(path):
    names = re.findall(r"^COMMON_STRING_ENTRY\([^,]+,\s*([^\)]+)\)",
                       path.read_text(encoding="utf-8-sig"), re.M)
    if not names:
        raise ValueError("No entries found in matching engine CommonStrings.h")
    return b"".join(name.strip().encode() + b"\0" for name in names)


def read_type(reader, common):
    class_id, _, script_index = reader.values("iBh")
    if class_id == 114 or script_index >= 0:
        reader.take(16)
    reader.take(16)
    count, string_size = reader.values("ii")
    if count <= 0 or string_size < 0:
        raise ValueError("Invalid Type Tree table")
    raw = [reader.values("HBBIIiiiQ") for _ in range(count)]
    local = reader.take(string_size)
    reader.take(4 * reader.count())

    def lookup(offset):
        data = common if offset & 0x80000000 else local
        offset &= 0x7FFFFFFF
        return data[offset:data.index(0, offset)].decode("utf-8")

    stack = []
    root = None
    for _, level, flags, type_offset, name_offset, size, _, meta, _ in raw:
        node = dict(type=lookup(type_offset), name=lookup(name_offset),
                    size=size, flags=flags, meta=meta, children=[])
        if level > len(stack):
            raise ValueError("Invalid Type Tree depth")
        stack = stack[:level]
        if stack:
            stack[-1]["children"].append(node)
        elif root is None:
            root = node
        else:
            raise ValueError("Multiple Type Tree roots")
        stack.append(node)
    return class_id, root


PRIMITIVES = {
    "bool": "B", "char": "B", "SInt8": "b", "UInt8": "B", "short": "h",
    "SInt16": "h", "UInt16": "H", "unsigned short": "H", "int": "i",
    "SInt32": "i", "UInt32": "I", "unsigned int": "I", "long long": "q",
    "SInt64": "q", "UInt64": "Q", "unsigned long long": "Q", "float": "f", "double": "d",
}


def read_node(reader, node):
    kind = node["type"]
    children = node["children"]
    if kind == "string":
        value = reader.string()
    elif kind in PRIMITIVES:
        value = reader.number(PRIMITIVES[kind])
    elif node["flags"] & 1 or kind == "Array":
        count = reader.count()
        element = children[1]
        if element["size"] == 1 and not element["children"]:
            reader.take(count)
            value = {"byte_count": count}
        else:
            value = [read_node(reader, element) for _ in range(count)]
    elif children:
        value = {child["name"]: read_node(reader, child) for child in children}
    elif node["size"] >= 0:
        reader.take(node["size"])
        value = None
    else:
        raise ValueError(f"Unsupported Type Tree field: {node['name']} ({kind})")
    if node["meta"] & 0x4000:
        reader.align()
    return value


def inspect(path, common, class_id, path_id, field):
    data = path.read_bytes()
    if len(data) < 48 or struct.unpack_from(">I", data, 8)[0] != 22 or data[16]:
        raise ValueError("Expected little-endian Unity SerializedFile v22")
    _, size, data_offset = struct.unpack_from(">IQQ", data, 20)
    if size != len(data):
        raise ValueError("Serialized file length mismatch")
    reader = Reader(data, 48, data_offset)
    unity = reader.cstring()
    platform = reader.number("i")
    if not reader.number("B"):
        raise ValueError("Serialized file has no embedded Type Tree")
    types = [read_type(reader, common) for _ in range(reader.count())]
    objects = []
    for _ in range(reader.count()):
        reader.align()
        pid, offset, length, type_index = reader.values("qQIi")
        if not 0 <= type_index < len(types):
            raise ValueError("Invalid serialized object type index")
        objects.append((pid, data_offset + offset, length, type_index))
    for _ in range(reader.count()):
        reader.take(4)
        reader.align()
        reader.take(8)
    externals = []
    for index in range(reader.count()):
        reader.cstring()
        guid = reader.take(16).hex()
        external_type = reader.number("i")
        externals.append(dict(file_id=index + 1, path=reader.cstring(), guid=guid, type=external_type))
    results = []
    field_path = field.split(".") if field else None
    for pid, offset, length, type_index in objects:
        kind, root = types[type_index]
        if kind not in (21, 48) or (class_id is not None and kind != class_id):
            continue
        if path_id is not None and pid != path_id:
            continue
        object_reader = Reader(data, offset, offset + length)
        values = {}
        stopped = False
        for node in root["children"]:
            values[node["name"]] = read_node(object_reader, node)
            if kind == 48 and node["name"] == "m_ParsedForm":
                stopped = True
                break
        if not stopped and object_reader.pos != object_reader.limit:
            raise ValueError(f"Object {pid} did not consume its declared byte range")
        if field_path:
            value = values
            for name in field_path:
                if not isinstance(value, dict) or name not in value:
                    raise ValueError(f"Object {pid} does not expose field {field}")
                value = value[name]
            values = {field: value}
        results.append(dict(path_id=pid, class_id=kind, offset=offset, size=length,
                            parsed_end=object_reader.pos, partial=stopped, fields=values))
    if not results:
        raise ValueError("No matching Material or Shader object found")
    return dict(path=str(path.resolve()), unity=unity, platform=platform,
                externals=externals, objects=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--common-strings", required=True, type=Path)
    parser.add_argument("--class-id", type=int, choices=(21, 48))
    parser.add_argument("--path-id", type=int)
    parser.add_argument("--field", help="Dotted serialized field path")
    args = parser.parse_args()
    result = inspect(args.file, common_table(args.common_strings), args.class_id,
                     args.path_id, args.field)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, IndexError, struct.error) as error:
        sys.exit(f"SerializedFile: {error}")
