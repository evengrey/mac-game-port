#!/usr/bin/env python3
"""Read and rebuild Godot resource packs (.pck, or a pack embedded in an .exe).

  godot_pck.py info    GAME.pck|GAME.exe
  godot_pck.py list    GAME.pck
  godot_pck.py extract GAME.pck OUT_DIR [--match REGEX]
  godot_pck.py repack  GAME.pck OUT.pck [--add SRC=DEST ...] [--remove REGEX ...]

Pack formats 1 (Godot 3), 2 (Godot 4.0-4.4) and 3 (Godot 4.5-4.6) are handled.
Encrypted packs are reported and refused: this tool does not look for keys.
Standard library only.
"""
import argparse
import hashlib
import os
import re
import struct
import sys

MAGIC = b"GDPC"
DIR_ENCRYPTED, REL_FILEBASE, SPARSE_BUNDLE = 1, 2, 4
FILE_ENCRYPTED, FILE_REMOVAL = 1, 2
ALIGN = 32
MAX_DATA = 1 << 30  # In-memory rebuilds of small games only.
MAX_INDEX = 64 << 20


class PackError(Exception):
    pass


def check_path(path):
    if (path.count("/") > 256 or any(x in ("", ".", "..") for x in path.split("/")) or ":" in path or "\\" in path
            or any(ord(c) < 32 or ord(c) == 127 for c in path)):
        raise PackError("unsafe pack path: %r" % path)


class NotPack(PackError):
    pass


class Entry:
    def __init__(self, path, offset, size, md5, flags):
        self.path, self.offset, self.size, self.md5, self.flags = path, offset, size, md5, flags

    @property
    def clean_path(self):
        return self.path[6:] if self.path.startswith("res://") else self.path


class Pack:
    """A parsed pack. `entries` carry absolute file offsets."""

    def __init__(self, filename):
        self.filename = filename
        self.file_size = os.path.getsize(filename)
        with open(filename, "rb") as f:
            self.end = self.file_size
            self.start = self._find_start(f)
            f.seek(self.start)
            head = self._read(f, 20)
            _, self.format, self.major, self.minor, self.patch = struct.unpack("<4s4I", head)
            if self.format not in (1, 2, 3):
                raise PackError("unsupported pack format %d (custom engine build?)" % self.format)
            self.flags, file_base, directory = 0, 0, None
            if self.format >= 2:
                self.flags, file_base = struct.unpack("<IQ", self._read(f, 12))
            if self.format >= 3:
                directory = struct.unpack("<Q", self._read(f, 8))[0] + self.start
            f.seek(64, 1)  # reserved
            if self.flags & REL_FILEBASE or self.format == 3:
                file_base += self.start
            self.embedded = self.start != 0
            self.encrypted = bool(self.flags & DIR_ENCRYPTED)
            self.entries = []
            if self.flags & ~(DIR_ENCRYPTED | REL_FILEBASE):
                raise PackError("sparse bundle or unsupported pack flags")
            if self.encrypted:
                return
            if directory is not None:
                if not f.tell() <= directory <= self.end - 4:
                    raise PackError("invalid directory offset")
                f.seek(directory)
            count, = struct.unpack("<I", self._read(f, 4))
            if count > 1000000:
                raise PackError("implausible file count %d" % count)
            index = f.tell()
            seen = set()
            total = 0
            for _ in range(count):
                length, = struct.unpack("<I", self._read(f, 4))
                if length > 65536 or f.tell() + length + (36 if self.format >= 2 else 32) - index > MAX_INDEX:
                    raise PackError("implausible path length %d" % length)
                try:
                    path = self._read(f, length).rstrip(b"\0").decode("utf-8")
                except UnicodeDecodeError as err:
                    raise PackError("invalid UTF-8 path") from err
                offset, size = struct.unpack("<QQ", self._read(f, 16))
                md5 = self._read(f, 16)
                flags = struct.unpack("<I", self._read(f, 4))[0] if self.format >= 2 else 0
                if flags & ~FILE_ENCRYPTED:
                    raise PackError("removal, delta or unsupported entry flags")
                self.encrypted |= bool(flags & FILE_ENCRYPTED)
                # Embedded v1 offsets are absolute. Only v2/v3 use a file base.
                offset += file_base
                entry = Entry(path, offset, size, md5, flags)
                check_path(entry.clean_path)
                if entry.clean_path in seen:
                    raise PackError("duplicate path: %s" % path)
                seen.add(entry.clean_path)
                total += size
                if total > MAX_DATA:
                    raise PackError("pack exceeds 1 GiB payload limit")
                self.entries.append(entry)
            if f.tell() > self.end:
                raise PackError("truncated directory")
            low, high = (self.start + 104, directory) if directory else (f.tell(), self.end)
            for e in self.entries:
                if not low <= e.offset <= e.offset + e.size <= high:
                    raise PackError("entry outside data area: %s" % e.path)

    @staticmethod
    def _read(f, n):
        data = f.read(n)
        if len(data) != n:
            raise PackError("truncated pack")
        return data

    def _find_start(self, f):
        if f.read(4) == MAGIC:
            return 0
        if self.file_size < 12:
            raise NotPack("not a Godot pack")
        f.seek(self.file_size - 12)
        size, magic = struct.unpack("<Q4s", f.read(12))
        if magic == MAGIC and size <= self.file_size - 12:
            start = self.file_size - 12 - size
            f.seek(start)
            if f.read(4) == MAGIC:
                self.end -= 12
                return start
        raise NotPack("no Godot pack found in %s" % self.filename)

    @property
    def prefix(self):
        """Older engines store "res://" in every path, newer ones leave it out."""
        return "res://" if any(e.path.startswith("res://") for e in self.entries) else ""

    @property
    def version(self):
        return "%d.%d.%d" % (self.major, self.minor, self.patch)

    def read(self, entry):
        if self.encrypted:
            raise PackError("encrypted file, cannot read: %s" % entry.path)
        with open(self.filename, "rb") as f:
            f.seek(entry.offset)
            return self._read(f, entry.size)

    def find(self, path):
        path = path[6:] if path.startswith("res://") else path
        for e in self.entries:
            if e.clean_path == path:
                return e
        return None

    def files(self):
        """Ordered {path: bytes} without the res:// prefix."""
        if self.encrypted:
            raise PackError("encrypted pack; stopping")
        return {e.clean_path: self.read(e) for e in self.entries}


def write_pack(out, files, fmt, version, prefix=""):
    """Write {path: bytes} as a standalone pack in the same format as the source."""
    major, minor, patch = version
    for path in files:
        check_path(path)
    names = [(p, (prefix + p).encode("utf-8")) for p in files]
    names = [(p, n + b"\0" * (-len(n) % 4)) for p, n in names]
    directory_size = 4 + sum(4 + len(n) + 32 + (4 if fmt >= 2 else 0) for _, n in names)
    if (directory_size - 4 > MAX_INDEX or len(files) > 1000000 or any(len(n) > 65536 for _, n in names)
            or sum(map(len, files.values())) > MAX_DATA):
        raise PackError("output exceeds pack limits")
    header_size = {1: 84, 2: 96, 3: 104}[fmt]
    pad = lambda n: -n % ALIGN
    if fmt == 3:
        base = header_size + pad(header_size)
    else:
        base = header_size + directory_size + pad(header_size + directory_size)

    placed, cursor = [], 0
    for p, n in names:
        cursor += pad(cursor)
        placed.append((n, cursor, files[p]))
        cursor += len(files[p])
    directory = bytearray(struct.pack("<I", len(placed)))
    for n, offset, data in placed:
        stored = offset if fmt >= 2 else base + offset
        directory += struct.pack("<I", len(n)) + n + struct.pack("<QQ", stored, len(data))
        directory += hashlib.md5(data).digest()
        if fmt >= 2:
            directory += struct.pack("<I", 0)

    with open(out, "xb") as f:
        f.write(struct.pack("<4s4I", MAGIC, fmt, major, minor, patch))
        if fmt >= 2:
            f.write(struct.pack("<IQ", REL_FILEBASE, base))
        if fmt == 3:
            f.write(struct.pack("<Q", base + cursor + pad(cursor)))
        f.write(b"\0" * 64)
        if fmt != 3:
            f.write(directory)
        f.write(b"\0" * (base - f.tell()))
        for _, offset, data in placed:
            f.write(b"\0" * (base + offset - f.tell()))
            f.write(data)
        if fmt == 3:
            f.write(b"\0" * pad(cursor))
            f.write(directory)


def extract(pack, out, match=None):
    root = os.path.realpath(out)
    n = 0
    if pack.encrypted:
        raise PackError("encrypted pack")
    for entry in pack.entries:
        path = entry.clean_path
        if match and not re.search(match, path):
            continue
        target = os.path.realpath(os.path.join(root, path))
        if not target.startswith(root + os.sep):  # packs are untrusted input
            raise PackError("unsafe path in pack: %s" % path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "xb") as f:
            f.write(pack.read(entry))
        n += 1
    return n


def add_files(files, specs):
    for spec in specs:
        src, sep, dest = spec.rpartition("=")
        if not sep or not os.path.isfile(src):
            raise PackError("--add needs SRC=DEST with a regular source file")
        dest = dest.removeprefix("res://")
        check_path(dest)
        remaining = MAX_DATA - sum(map(len, files.values())) + len(files.get(dest, b""))
        with open(src, "rb") as f:
            if os.fstat(f.fileno()).st_size > remaining:
                raise PackError("addition exceeds payload limit")
            data = f.read()
        files[dest] = data


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.required = True
    for name in ("info", "list"):
        sub.add_parser(name).add_argument("pack")
    p = sub.add_parser("extract")
    p.add_argument("pack")
    p.add_argument("out")
    p.add_argument("--match")
    p = sub.add_parser("repack")
    p.add_argument("pack")
    p.add_argument("out")
    p.add_argument("--add", action="append", default=[], metavar="SRC=DEST")
    p.add_argument("--remove", action="append", default=[], metavar="REGEX")
    a = ap.parse_args()

    pack = Pack(a.pack)
    if a.cmd == "info":
        print("Godot %s, pack format %d, %s, %s, %d files" % (
            pack.version, pack.format, "embedded in executable" if pack.embedded else "standalone",
            "ENCRYPTED" if pack.encrypted else "not encrypted", len(pack.entries)))
    elif pack.encrypted:
        raise PackError("encrypted pack")
    elif a.cmd == "list":
        for e in pack.entries:
            print("%10d %s" % (e.size, e.path))
    elif a.cmd == "extract":
        print("extracted %d files" % extract(pack, a.out, a.match))
    else:
        if os.path.exists(a.out) and os.path.samefile(a.pack, a.out):
            raise PackError("refusing to overwrite the source pack")
        files = pack.files()
        for rx in a.remove:
            gone = [k for k in files if re.search(rx, k)]
            for k in gone:
                del files[k]
            print("removed %d matching %s" % (len(gone), rx))
        add_files(files, a.add)
        write_pack(a.out, files, pack.format, (pack.major, pack.minor, pack.patch), pack.prefix)
        print("wrote %s with %d files" % (a.out, len(files)))


if __name__ == "__main__":
    try:
        main()
    except (PackError, OSError, re.error) as e:
        sys.exit("error: %s" % e)
