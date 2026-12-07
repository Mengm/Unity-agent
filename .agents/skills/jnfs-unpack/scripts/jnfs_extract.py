"""List and extract JNFS PKMF v2 entries from an unpacked package category."""

import argparse
import ctypes
import hashlib
import json
import os
import struct
import sys
from pathlib import Path, PurePosixPath


class Reader:
    def __init__(self, data, start, end):
        self.data, self.pos, self.end = data, start, end

    def take(self, size):
        if size > self.end - self.pos:
            raise ValueError("Truncated manifest")
        start = self.pos
        self.pos += size
        return self.data[start:self.pos]

    def varint(self):
        value = 0
        for shift in range(0, 70, 7):
            byte = self.take(1)[0]
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("Invalid manifest varint")

    def string(self):
        return self.take(self.varint()).decode("utf-8")

    def table(self):
        return [self.string() for _ in range(self.varint())]

    def check_end(self):
        if self.pos != self.end:
            raise ValueError("Unexpected bytes at end of manifest section")


def read_manifest(path):
    data = path.read_bytes()
    if len(data) < 14 or data[:5] != b"PKMF\x02":
        raise ValueError("Expected PKMF v2")
    prefix_offset, table_offset = struct.unpack_from("<II", data, 5)
    if not 13 < prefix_offset <= table_offset <= len(data):
        raise ValueError("Invalid manifest table offsets")
    reader = Reader(data, prefix_offset, table_offset)
    prefixes = reader.table()
    reader.check_end()
    reader = Reader(data, table_offset, len(data))
    packages, categories = reader.table(), reader.table()
    reader.check_end()
    reader = Reader(data, 13, prefix_offset)
    offset = 0
    for _ in range(reader.varint()):
        resource_id = reader.varint()
        prefix = prefixes[reader.varint()]
        name = reader.string()
        package = packages[reader.varint()]
        md5 = reader.take(16).hex()
        category = categories[reader.varint()]
        offset = (offset + reader.varint()) & 0xFFFFFFFF
        size = reader.varint()
        yield dict(path="/".join(filter(None, (prefix, name))), resource_id=resource_id,
                   package=package, md5=md5, category=category, offset=offset, size=size)
    reader.check_end()


def read_index(path):
    data = path.read_bytes()
    file_count, data_count = struct.unpack_from(">II", data)
    if len(data) != 8 + 28 * data_count + 24 * file_count:
        raise ValueError("Unexpected JNFS index layout")
    entries = {}
    for offset in range(8, 8 + 28 * data_count, 28):
        digest, start, encoded, decoded = struct.unpack_from(">16sIII", data, offset)
        entries[digest.hex()] = (start, encoded, decoded)
    referenced = {
        data[pos + 8:pos + 24].hex()
        for pos in range(8 + 28 * data_count, len(data), 24)
    }
    return entries, referenced


class Decoder:
    def __init__(self, dll_path):
        self.dll_path = dll_path
        self.zstd = None

    def load_zstd(self):
        if self.zstd is not None:
            return self.zstd
        candidates = [self.dll_path] if self.dll_path else [
            Path(os.environ[key]) / "Git/mingw64/bin/libzstd.dll"
            for key in ("ProgramW6432", "ProgramFiles") if os.environ.get(key)
        ]
        for candidate in candidates:
            if candidate.is_file():
                # Git for Windows places dependent DLLs beside libzstd.
                with os.add_dll_directory(str(candidate.resolve().parent)):
                    lib = ctypes.CDLL(str(candidate.resolve()))
                lib.ZSTD_decompress.argtypes = [
                    ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                ]
                lib.ZSTD_decompress.restype = ctypes.c_size_t
                lib.ZSTD_isError.argtypes = [ctypes.c_size_t]
                lib.ZSTD_isError.restype = ctypes.c_uint
                lib.ZSTD_getErrorName.argtypes = [ctypes.c_size_t]
                lib.ZSTD_getErrorName.restype = ctypes.c_char_p
                self.zstd = lib
                return lib
        raise ValueError("libzstd.dll not found. Pass --zstd-dll with its full path.")

    def decompress(self, chunk, size):
        if len(chunk) < 5 or chunk[:4] != bytes.fromhex("5cf24bfa"):
            raise ValueError("Unsupported JNTE Zstd magic")
        frame = bytearray(bytes.fromhex("28b52ffd") + chunk[4:])
        descriptor = frame[4]
        single_segment = bool(descriptor & 32)
        offset = 5 + (not single_segment) + (0, 1, 2, 4)[descriptor & 3]
        width = (int(single_segment), 2, 4, 8)[descriptor >> 6]
        if offset + width > len(frame):
            raise ValueError("Truncated Zstd frame header")
        if width > 1:
            # Mirrors the JNTE engine fork's XOR on the frame content size field.
            mask = {2: 0x4A4E, 4: 0x4A4E5445, 8: 0x637C777BF26B6FC5}[width]
            value = int.from_bytes(frame[offset:offset + width], "little") ^ mask
            frame[offset:offset + width] = value.to_bytes(width, "little")
        lib = self.load_zstd()
        buffer = ctypes.create_string_buffer(size)
        result = lib.ZSTD_decompress(buffer, size, bytes(frame), len(frame))
        if lib.ZSTD_isError(result):
            raise ValueError(lib.ZSTD_getErrorName(result).decode())
        if result != size:
            raise ValueError("Decoded JNTE chunk size mismatch")
        return buffer.raw

    def decode(self, data, expected_size):
        if not data.startswith(b"JNTE"):
            if len(data) != expected_size:
                raise ValueError("Raw resource size does not match the index")
            return data
        count = struct.unpack_from(">I", data, 4)[0]
        offset = 8 + count * 9
        if offset > len(data):
            raise ValueError("Truncated JNTE chunk table")
        chunks = list(struct.iter_unpack(">BII", data[8:offset]))
        if sum(chunk[1] for chunk in chunks) != expected_size:
            raise ValueError("JNTE decoded size does not match the index")
        if offset + sum(chunk[2] for chunk in chunks) != len(data):
            raise ValueError("JNTE encoded size does not match the index")
        result = bytearray()
        for kind, decoded, encoded in chunks:
            chunk = data[offset:offset + encoded]
            offset += encoded
            if kind == 0 and encoded == decoded:
                result.extend(chunk)
            elif kind == 3:
                result.extend(self.decompress(chunk, decoded))
            else:
                raise ValueError(f"Unsupported or invalid JNTE chunk type {kind}")
        return result


def relative_parts(name):
    parts = name.split("/")
    if ("\\" in name or ":" in name or any(p in ("", ".", "..") for p in parts)
            or PurePosixPath(name).is_absolute() or any(p.endswith((".", " ")) for p in parts)):
        raise ValueError(f"Unsafe package path: {name!r}")
    return parts


def extract(root, out, row, indexes, decoder, limit):
    package, = relative_parts(row["package"])
    if package not in indexes:
        indexes[package] = read_index(root / (package + ".idx"))
    entries, referenced = indexes[package]
    digest = row["md5"]
    if digest not in entries or digest not in referenced:
        raise ValueError(f"Resource digest missing from index: {row['path']}")
    offset, encoded, decoded = entries[digest]
    if (offset, encoded) != (row["offset"], row["size"]):
        raise ValueError(f"Manifest and index ranges disagree: {row['path']}")
    if max(encoded, decoded) > limit:
        raise ValueError(f"Resource exceeds --max-mib: {row['path']}")
    with (root / (package + ".data")).open("rb") as stream:
        stream.seek(offset)
        data = stream.read(encoded)
    if len(data) != encoded or hashlib.md5(data, usedforsecurity=False).hexdigest() != digest:
        raise ValueError(f"Encoded bytes do not match index: {row['path']}")
    result = decoder.decode(data, decoded)
    destination = out.joinpath(*relative_parts(row["path"])).resolve()
    if not destination.is_relative_to(out):
        raise ValueError(f"Resource path escapes output directory: {row['path']}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        stream.write(result)
    return dict(row, extracted_path=str(destination), decoded_size=len(result),
                decoded_sha256=hashlib.sha256(result).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    selectors = parser.add_mutually_exclusive_group(required=True)
    selectors.add_argument("--path", action="append", help="Exact logical resource path, repeatable")
    selectors.add_argument("--prefix", help="List resource paths under this prefix")
    selectors.add_argument("--contains", help="List resource paths containing this text")
    parser.add_argument("--out", type=Path, help="Extract exact --path selections to this directory")
    parser.add_argument("--zstd-dll", type=Path)
    parser.add_argument("--max-mib", type=int, default=512, help="Maximum bytes per resource, in MiB")
    args = parser.parse_args()
    if args.out and not args.path:
        parser.error("--out requires exact --path selections")
    if args.max_mib <= 0:
        parser.error("--max-mib must be positive")
    root = args.root.resolve()
    exact = {name.replace("\\", "/").casefold() for name in (args.path or [])}
    selected = []
    for row in read_manifest(root / "data.manifest"):
        name = row["path"].casefold()
        if (name in exact or (args.prefix and name.startswith(args.prefix.casefold()))
                or (args.contains and args.contains.casefold() in name)):
            selected.append(row)
    if exact:
        found = {row["path"].casefold() for row in selected}
        if exact - found:
            raise ValueError(f"Missing exact resource paths: {sorted(exact - found)}")
        if len(selected) != len(found):
            raise ValueError("Duplicate exact resource paths in manifest")
    if args.out:
        out = args.out.resolve()
        if out.is_relative_to(root):
            raise ValueError("Choose an output directory outside the input package category")
        decoder = Decoder(args.zstd_dll)
        indexes = {}
        for row in selected:
            record = extract(root, out, row, indexes, decoder, args.max_mib << 20)
            print(json.dumps(record, ensure_ascii=False), flush=True)
    else:
        print(json.dumps(selected, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, IndexError, struct.error) as error:
        sys.exit(f"JNFS: {error}")
