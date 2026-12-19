"""Generated Unity data only."""
import base64
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/mac-game-port/scripts"))
import build_unity_app as build
from unity_shaders import serialized, unityblob

VERSION = "2022.3.22f1"


def header(meta, body):
    offset = (48 + len(meta) + 15) & ~15
    raw = bytearray(offset)
    struct.pack_into(">I", raw, 8, 22)
    struct.pack_into(">IQQ", raw, 20, len(meta), offset + len(body), offset)
    raw[48:48 + len(meta)] = meta
    return bytes(raw) + body


def settings(product, apis):
    from UnityPy.helpers.Tpk import get_typetree_node
    from UnityPy.helpers.TypeTreeHelper import read_typetree, write_typetree
    from UnityPy.helpers.UnityVersion import UnityVersion
    from UnityPy.streams import EndianBinaryReader, EndianBinaryWriter

    meta = bytearray(VERSION.encode() + b"\0" + struct.pack("<iBi", 19, 0, 2))
    types = (129, 141)
    for kind in types:
        meta.extend(struct.pack("<iBh16x", kind, 0, -1))
    meta.extend(struct.pack("<i", len(types)))
    body = bytearray()
    for i, kind in enumerate(types):
        node = get_typetree_node(kind, UnityVersion.from_str(VERSION))
        tree = read_typetree(node, EndianBinaryReader(bytes(16384), endian="<"), check_read=False)
        if kind == 129:
            tree.update(productName=product, runInBackground=False)
        else:
            tree.update(m_Version=VERSION, m_GraphicsAPIs=apis)
        writer = EndianBinaryWriter(endian="<")
        write_typetree(tree, node, writer)
        body.extend(bytes(-len(body) % 8))
        meta.extend(bytes(-len(meta) % 4))
        meta.extend(struct.pack("<qqIi", i + 1, len(body), len(writer.bytes), i))
        body.extend(writer.bytes)
    return header(meta + bytes(13), body)


class Unity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def touch(self, name, data=b""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_blockers(self):
        for name, reason in (("GameAssembly.dll", "IL2CPP"), ("a/il2cpp_data/x", "IL2CPP"),
                             ("a/BattlEye.dll", "anti-cheat"), ("a/EasyAntiCheat/x", "anti-cheat")):
            path = self.touch(name)
            with self.assertRaisesRegex(ValueError, reason):
                build.inspect_game(self.root)
            path.unlink()
            if path.parent != self.root:
                path.parent.rmdir()
        with self.assertRaisesRegex(ValueError, "directory"):
            build.inspect_game(self.root)

    def test_paths(self):
        for name in ("", ".", "..", "/x", "../x", "x\\y", "x:y"):
            with self.assertRaises(ValueError):
                build.leaf(name)
        self.touch("a/level12")
        self.touch("a/level12.resS")
        self.touch("a/b/c/d/x.bundle")
        self.touch("Resources/unity_builtin_extra")
        self.touch("a.assets")
        self.assertEqual({p.name for p in build.candidates(self.root)},
                         {"level12", "x.bundle", "unity_builtin_extra", "a.assets"})

    @unittest.skipUnless(sys.platform == "darwin", "macOS exclusive rename")
    def test_publish(self):
        stage = self.root / "stage"
        stage.mkdir()
        out = self.root / "out"
        out.mkdir()
        with self.assertRaises(FileExistsError):
            build.publish(stage, out)
        self.assertTrue(stage.exists())
        out.rmdir()
        build.publish(stage, out)
        self.assertTrue(out.is_dir())

    def test_version_and_guid(self):
        marker = b"\0" + VERSION.encode() + b"_abcdef123456\0"
        self.assertEqual(build.player_version(marker), (VERSION, "abcdef123456"))
        with self.assertRaises(ValueError):
            build.player_version(marker + marker.replace(b"22f", b"23f"))
        guid = "00000000-1111-2222-3333-444444444444"
        runtime = b"\0" + guid.encode() + b"\0The runtime did not find the mscorlib"
        build.check_corlib(runtime, guid.encode("utf-16le"))
        with self.assertRaisesRegex(ValueError, "interface"):
            build.check_corlib(runtime, bytes(100))

    def test_catalog(self):
        def encoded(data):
            return base64.b64encode(data).decode()
        record = '{"m_Crc":12345,"m_BundleSize":9,"keep":42}'.encode("utf-16le")
        extra = struct.pack("<BBBI", 7, 0, 0, len(record)) + record + b"tail"
        entry = struct.pack("<8i", 1, 0, 0, 0, 0, 0, 0, 0)
        catalog = dict(m_InternalIds=[(build.PREFIX + "a/b.bundle").replace("/", "\\")],
                       m_ExtraDataString=encoded(extra), m_EntryDataString=encoded(entry),
                       m_ProviderIds=["x.AssetBundleProvider"])
        path = self.touch("catalog.json", json.dumps(catalog).encode())
        self.touch("a/b.bundle", bytes(123))
        self.assertEqual(build.patch_catalog(path), 1)
        after = json.loads(path.read_bytes())
        self.assertEqual(after["m_InternalIds"], [build.PREFIX + "a/b.bundle"])
        updated = base64.b64decode(after["m_ExtraDataString"])
        self.assertEqual(len(updated), len(extra))
        self.assertTrue(updated.endswith(b"tail"))
        self.assertEqual(json.loads(updated[7:-4].decode("utf-16le")),
                         dict(m_Crc=0, m_BundleSize=123, keep=42))
        before = path.read_bytes()
        build.patch_catalog(path)
        self.assertEqual(before, path.read_bytes())
        for bad in ("../x", "/x"):
            catalog["m_InternalIds"] = [build.PREFIX + bad]
            path.write_text(json.dumps(catalog))
            with self.assertRaisesRegex(ValueError, "bundle path"):
                build.patch_catalog(path)

    def test_serialized(self):
        entry = struct.pack("<qqIi", 9, 0, 3, 1)
        raw = header(entry, b"old")
        patch = [(9, 1, 0, 3, b"fresh")]
        result = serialized.patch_objects(raw, patch)
        _, total, offset = struct.unpack_from(">IQQ", result, 20)
        self.assertEqual(total, len(result))
        _, start, length, _ = struct.unpack_from("<qqIi", result, 48)
        self.assertEqual(result[offset + start:offset + start + length], b"fresh")
        self.assertEqual(result[offset:offset + 3], b"old")
        for bad in (raw[:-1], header(entry * 2, b"old"), header(bytes(24), b"old")):
            with self.assertRaises(ValueError):
                serialized.patch_objects(bad, patch)
        blobs = [b"x", b"yz"]
        self.assertEqual(unityblob.entries([unityblob.pack_entries(blobs)]), blobs)

    @unittest.skipUnless(importlib.util.find_spec("UnityPy"), "needs UnityPy")
    def test_structural_settings(self):
        import UnityPy
        for product in ("X", "Y" * 123):
            raw = settings(product, [2])
            patched = build.patch_settings(raw, VERSION, True)
            self.assertEqual(sum(a != b for a, b in zip(raw, patched)), 2)
            trees = {o.type.name: o.read_typetree() for o in UnityPy.load(patched).objects}
            self.assertEqual(trees["BuildSettings"]["m_GraphicsAPIs"], [16])
            self.assertTrue(trees["PlayerSettings"]["runInBackground"])
            self.assertEqual(trees["PlayerSettings"]["productName"], product)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                build.patch_settings(raw, "2022.3.21f1", False)
        with self.assertRaisesRegex(ValueError, "GraphicsAPIs"):
            build.patch_settings(settings("X", [2, 18]), VERSION, True)

    def test_metal_bindings(self):
        from unity_shaders import metal
        msl = "struct Uniforms_Type {\nfloat x;\nfloat3 color;\n};"
        reflection = [dict(kind="cbuffer", name="Uniforms", index=4),
                      dict(kind="texture", name="image", index=1, sampler=5, uav=False)]
        params = dict(bindings=[dict(kind=0, name="image", tex=6)])
        parsed = unityblob.parse_params(metal.param_entry(msl, reflection, params))
        self.assertEqual(parsed["groups"][1]["size"], 32)
        self.assertEqual(parsed["groups"][1]["params"][1]["index"], 16)
        self.assertEqual(parsed["bindings"][1], dict(name="image", kind=0, index=1, extra=5, tex=6))

    def test_build_refuses_input_and_existing_output(self):
        from types import SimpleNamespace
        game = self.root / "source"
        game.mkdir()
        args = SimpleNamespace(game=game, component=self.root, donor=[], hlslcc=None,
                               out=game / "build", name="Example", bundle_id="local.example")
        with self.assertRaisesRegex(ValueError, "inside input"):
            build.build(args)
        self.assertFalse(args.out.exists())
        args.out = self.root
        existing = self.touch("Example.app", b"existing")
        with self.assertRaisesRegex(ValueError, "Output exists"):
            build.build(args)
        self.assertEqual(existing.read_bytes(), b"existing")
