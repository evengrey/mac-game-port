#!/usr/bin/env python3
"""Show what a compiled Godot 4 script (.gdc) refers to, to diagnose a port.

  gdc_dump.py FILE.gdc ...            readable token listing with line numbers
  gdc_dump.py --names FILE.gdc ...    identifiers only (fast way to find plugin use)

Token formats 100 (Godot 4.3-4.4) and 101 (4.5-4.6). Only 101 has been checked on a
real game. Needs Python 3.14+ or the `zstd` command for compressed scripts.
"""
import argparse
import io
import struct
import subprocess
import sys
import tempfile

TOKENS = ("EMPTY @ ID LIT < <= > >= == != and or not && || ! & | ~ ^ << >> + - * ** / % = += -= *= **= /= %= "
          "<<= >>= &= |= ^= if elif else for while break continue pass return match when as assert await "
          "breakpoint class class_name const enum extends func in is namespace preload self signal static super "
          "trait var void yield [ ] { } ( ) , ; . .. ... : $ -> _ NEWLINE INDENT DEDENT PI TAU INF NAN").split()


LIMIT = 32 << 20


def decompress(data, size):
    try:
        from compression import zstd
    except ImportError:
        # A file for stdin avoids blocking while reading a bounded amount of stdout.
        with tempfile.TemporaryFile() as src:
            src.write(data)
            src.seek(0)
            try:
                proc = subprocess.Popen(["zstd", "-dc"], stdin=src, stdout=subprocess.PIPE)
            except FileNotFoundError:
                sys.exit("error: use zstd or Python 3.14+ with compression.zstd")
            with proc:
                result = proc.stdout.read(size + 1)
                proc.stdout.close()
                if proc.wait():
                    raise ValueError("bad compressed script")
            return result
    try:
        with zstd.open(io.BytesIO(data)) as stream:
            return stream.read(size + 1)
    except (zstd.ZstdError, EOFError) as err:
        raise ValueError("bad compressed script") from err


class Script:
    def __init__(self, data):
        if data[:4] != b"GDSC":
            raise ValueError("not a compiled GDScript file")
        self.version, size = struct.unpack("<II", data[4:12])
        if self.version not in (100, 101):
            raise ValueError("unsupported script version %d" % self.version)
        if size > LIMIT or len(data) > LIMIT:
            raise ValueError("script exceeds 32 MiB")
        self.buf = decompress(data[12:], size) if size else data[12:]
        if size and len(self.buf) != size:
            raise ValueError("wrong decompressed size")
        head = 20 if self.version == 100 else 16
        self.n_ids, self.n_consts, self.n_lines = struct.unpack("<3I", self.buf[:12])
        self.n_tokens = self._u32(head - 4)
        if self.n_tokens > 1000000 or self.n_ids + self.n_consts + self.n_lines > 500000:
            raise ValueError("script tables too large")
        self.pos = head
        self.names = [self._name() for _ in range(self.n_ids)]

    def _u32(self, at):
        return struct.unpack("<I", self.buf[at:at + 4])[0]

    def _name(self):
        n = self._u32(self.pos) * 4
        raw = self.buf[self.pos + 4:self.pos + 4 + n]
        if len(raw) != n:
            raise ValueError("truncated identifier")
        self.pos += 4 + n
        name = bytes(b ^ 0xB6 for b in raw).decode("utf-32-le")
        if not name.isprintable():
            raise ValueError("control character in identifier")
        return name

    def _constant(self):
        head = self._u32(self.pos)
        self.pos += 4
        kind, wide = head & 0xFF, head >> 16 & 1
        if kind == 0:
            return None
        if kind == 1:
            self.pos += 4
            return bool(self._u32(self.pos - 4))
        if kind in (2, 3):
            fmt = {(2, 0): "<i", (2, 1): "<q", (3, 0): "<f", (3, 1): "<d"}[(kind, wide)]
            n = struct.calcsize(fmt)
            self.pos += n
            return struct.unpack(fmt, self.buf[self.pos - n:self.pos])[0]
        if kind in (4, 21):
            n = self._u32(self.pos)
            if self.pos + 4 + n + (-n % 4) > len(self.buf):
                raise ValueError("truncated string")
            text = self.buf[self.pos + 4:self.pos + 4 + n].decode("utf-8", "replace")
            self.pos += 4 + n + (-n % 4)
            return text
        raise ValueError("constant of unsupported type %d" % kind)

    def listing(self):
        consts = [self._constant() for _ in range(self.n_consts)]
        self.pos += 16 * self.n_lines  # line and column maps
        names = [t for t in TOKENS if not (self.version == 100 and t == "...")]
        out, current = [], None
        remaining = LIMIT
        for _ in range(self.n_tokens):
            wide = self.buf[self.pos] & 0x80
            value = self._u32(self.pos) if wide else self.buf[self.pos]
            self.pos += 8 if wide else 5
            line = self._u32(self.pos - 4)
            if line != current:
                current = line
                out.append("\n%5d  " % current)
            kind = value & 0x7F
            word = names[kind] if kind < len(names) else "<%d>" % kind
            if word in ("ID", "@"):
                word = self.names[value >> 8]
            elif word == "LIT":
                word = repr(consts[value >> 8])
            elif word in ("NEWLINE", "INDENT", "DEDENT"):
                continue
            if len(word) > remaining:
                raise ValueError("listing too long")
            remaining -= len(word)
            out.append(word + " ")
        return "".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--names", action="store_true")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    failed = False
    for name in a.files:
        try:
            with open(name, "rb") as f:
                script = Script(f.read(LIMIT + 1))
            print("== %s" % name)
            print(" ".join(script.names) if a.names else script.listing())
        except (ValueError, struct.error, IndexError, OSError, subprocess.CalledProcessError) as e:
            failed = True
            print("error: %s: %s" % (name, e), file=sys.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
