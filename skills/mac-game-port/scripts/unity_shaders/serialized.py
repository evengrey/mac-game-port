"""Patch individual objects in a Unity SerializedFile (format 22) without re-laying out the file.

Replaced objects are appended at the end of the data section and only their object-table
entry plus the header's file size change, so every other byte stays identical."""
import struct


def _header(data):
    if len(data) < 48:
        raise ValueError("Truncated serialized header")
    version = struct.unpack_from(">I", data, 8)[0]
    if version != 22:
        raise ValueError("unsupported SerializedFile version %d" % version)
    meta_size, file_size, data_offset = struct.unpack_from(">IQQ", data, 20)
    if file_size != len(data) or not 48 + meta_size <= data_offset <= file_size:
        raise ValueError("Invalid serialized file bounds")
    return meta_size, file_size, data_offset


def patch_objects(data, objects):
    """objects: list of (path_id, type_id, old_rel_start, old_size, new_bytes)."""
    data = bytearray(data)
    meta_size, file_size, data_offset = _header(data)
    meta_end = 48 + meta_size
    for path_id, type_id, start, size, new in objects:
        entry = struct.pack("<qqIi", path_id, start, size, type_id)
        pos = data.find(entry, 48, meta_end)
        if pos < 0 or data.find(entry, pos + 1, meta_end) >= 0:
            raise ValueError("object table entry for %d not found uniquely" % path_id)
        while len(data) % 16:
            data.append(0)
        rel = len(data) - data_offset
        data += new
        struct.pack_into("<qqIi", data, pos, path_id, rel, len(new), type_id)
    while len(data) % 16:
        data.append(0)
    struct.pack_into(">Q", data, 24, len(data))
    return bytes(data)


def check_bundle(raw):
    """Check UnityFS sizes before handing the in-memory bundle to UnityPy."""
    import lz4.block

    pos = 12
    for _ in range(2):
        end = raw.find(b"\0", pos, pos + 256)
        if end < 0:
            raise ValueError("Truncated UnityFS version")
        pos = end + 1
    if pos + 20 > len(raw):
        raise ValueError("Truncated UnityFS header")
    size, packed, length, flags = struct.unpack_from(">QIII", raw, pos)
    pos += 20
    if struct.unpack_from(">I", raw, 8)[0] >= 7:
        pos = (pos + 15) & ~15
    if size != len(raw) or not 0 < packed <= size - pos or not 24 <= length <= 16 << 20:
        raise ValueError("Invalid UnityFS file or directory size")
    info = raw[-packed:] if flags & 128 else raw[pos:pos + packed]
    mode = flags & 63
    if mode in (2, 3):
        info = lz4.block.decompress(info, uncompressed_size=length)
    elif mode:
        raise ValueError("Expected raw or LZ4 UnityFS directory")
    if len(info) != length:
        raise ValueError("Wrong UnityFS directory length")
    count, = struct.unpack_from(">I", info, 16)
    end = 20 + count * 10
    if end + 4 > length:
        raise ValueError("Truncated UnityFS block table")
    total = stored = 0
    for expanded, compressed, _ in struct.iter_unpack(">IIH", info[20:end]):
        total += expanded
        stored += compressed
    if total > 1 << 30 or stored > size - pos - packed:
        raise ValueError("Oversized UnityFS blocks")
    nodes, = struct.unpack_from(">I", info, end)
    pos = end + 4
    for _ in range(nodes):
        if pos + 20 >= length:
            raise ValueError("Truncated UnityFS node")
        start, size = struct.unpack_from(">QQ", info, pos)
        end = info.find(b"\0", pos + 20)
        if end < 0 or start + size > total:
            raise ValueError("Invalid UnityFS node bounds")
        pos = end + 1
