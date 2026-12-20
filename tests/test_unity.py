"""Generated Unity data only."""
import base64
import importlib.util
import json
import os
import subprocess
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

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
        catalog["m_InternalIds"] = [build.PREFIX + "a/custom.bin"]
        self.touch("a/custom.bin")
        path.write_text(json.dumps(catalog))
        with self.assertRaisesRegex(ValueError, "Unscanned"):
            build.patch_catalog(path)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "outside.bundle"
            target.touch()
            (self.root / "a/link.bundle").symlink_to(target)
            catalog["m_InternalIds"] = [build.PREFIX + "a/link.bundle"]
            path.write_text(json.dumps(catalog))
            with self.assertRaisesRegex(ValueError, "bundle path"):
                build.patch_catalog(path)
        for bad in ("../x", "/x", "C:/x.bundle", "a\\..\\outside.bundle"):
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

    def test_unsupported_players(self):
        for version in ("2019.4.40f1", "2020.3.48f1", "2021.3.45f1", "6000.0.30f1"):
            with self.assertRaisesRegex(ValueError, "Unsupported Unity"):
                build.patch_settings(b"", version, False)

        with patch("sys.stderr.write") as log:
            build.check_version("2022.3.60f1")
            self.assertIn("untested", str(log.call_args_list))

    def test_game_names_and_plugin_warning(self):
        for name in ("示例 🚀.exe", "UnityPlayer.dll", "示例 🚀_Data/Managed/mscorlib.dll",
                     "示例 🚀_Data/Managed/UnityEngine.CoreModule.dll", "示例 🚀_Data/globalgamemanagers",
                     "示例 🚀_Data/Resources/unity_builtin_extra", "示例 🚀_Data/Resources/unity default resources",
                     "示例 🚀_Data/Plugins/native.dll"):
            self.touch(name)
        data, _ = build.inspect_game(self.root)
        swaps = {"mscorlib.dll", "UnityEngine.CoreModule.dll"}
        warnings = list(build.native_warnings(data, swaps, data / "Plugins"))
        self.assertIn("native.dll", warnings[0])
        path = self.root / "UnityPlayer.dll"
        with patch.object(Path, "rglob", return_value=[path, self.root / "unityplayer.dll"]):
            with self.assertRaisesRegex(ValueError, "collision"):
                build.inspect_game(self.root)
        (self.root / "link").symlink_to(path)
        with self.assertRaisesRegex(ValueError, "Symlink"):
            build.inspect_game(self.root)

    def test_native_imports(self):
        from unittest.mock import MagicMock
        plugins = self.root / "mac"
        plugins.mkdir()
        self.touch("Managed/game.dll")
        self.touch("other/native.dll")
        module = MagicMock()
        pe = module.dnPE.return_value.__enter__.return_value
        row = MagicMock()
        row.ImportScope.row.Name = "example64"
        pe.net.mdtables.ImplMap = [row]
        with patch.dict(sys.modules, dnfile=module):
            warnings = list(build.native_warnings(self.root, {}, plugins))
            self.assertIn("imports example64", warnings[0])
            self.assertIn("--plugin ARM64_FILE libexample64.dylib", warnings[0])
            (plugins / "libexample64.dylib").touch()
            self.assertFalse(list(build.native_warnings(self.root, {}, plugins)))
            pe.net = None
            self.assertIn("other/native.dll", list(build.native_warnings(self.root, {}, plugins))[1])

    def test_shader_records(self):
        blob = unityblob.pack_entries([b"abc"])
        for bad in (blob[:3], blob[:10], blob[:-1]):
            with self.assertRaises(ValueError):
                unityblob.entries([bad])
        for offset, segment in [(0, 0), (16, 1)]:
            with self.assertRaisesRegex(ValueError, "bounds"):
                unityblob.entries([struct.pack("<4I", 1, offset, 1, segment) + b"x"])
        for parse in (unityblob.parse_program, unityblob.parse_params):
            with self.assertRaisesRegex(ValueError, "version"):
                parse(bytes(64))
        for length in (-1, 20):
            with self.assertRaises(ValueError):
                unityblob.R(struct.pack("<i", length)).bytes_()
        with self.assertRaises(ValueError):
            serialized._header(b"")

    @unittest.skipUnless(importlib.util.find_spec("lz4"), "needs lz4")
    def test_bundle_bounds(self):
        def bundle(name=b"asset", length=1):
            info = bytes(16) + struct.pack(">IIIHIQQI", 1, length, 1, 0, 1, 0, 1, 0) + name + b"\0"
            head = b"UnityFS\0" + struct.pack(">I", 7) + b"5.x.x\0" + VERSION.encode() + b"\0"
            offset = (len(head) + 35) & ~15
            head += struct.pack(">QIII", offset + len(info) + 1, len(info), len(info), 64)
            return head.ljust(offset, b"\0") + info + b"x"
        raw = bundle()
        serialized.check_bundle(raw)
        for bad in (raw[:10], raw[:-1], bundle(length=2**31), bundle(length=0)):
            with self.assertRaises(ValueError):
                serialized.check_bundle(bad)

    @unittest.skipUnless(importlib.util.find_spec("UnityPy"), "needs UnityPy")
    def test_shader_plan(self):
        from unity_shaders import convert
        import lz4.block
        raw = unityblob.pack_entries([])
        blob = lz4.block.compress(raw, store_size=False)
        t = dict(platforms=[4], compressedBlob=blob, offsets=[[0]], compressedLengths=[[len(blob)]],
                 decompressedLengths=[[len(raw)]])
        for lengths in ([], [2**31], [len(raw) + 1]):
            with self.assertRaises(ValueError):
                convert.blob_entries(dict(t, decompressedLengths=[lengths]), 0)
        conv = convert.Converter(self.root, None)
        stage = dict(m_PlayerSubPrograms=[[dict(m_GpuProgramType=99)]], m_CommonParameters=convert.EMPTY_COMMON)
        sub = dict(m_Passes=[dict(progGeometry=stage)])
        t["m_ParsedForm"] = dict(m_Name="example", m_SubShaders=[sub])
        with self.assertRaisesRegex(ValueError, "No supported"):
            conv.plan_shader(t)
        self.assertIn("removed subshader 0, passes [0]", str(conv.stats))
        sub["m_Passes"] = [dict(m_NameIndices=[], progVertex=stage)]
        with self.assertRaisesRegex(ValueError, "program type"):
            conv.plan_shader(t)

        stage.update(m_PlayerSubPrograms=[[dict(m_GpuProgramType=15, m_BlobIndex=-1)]],
                     m_ParameterBlobIndices=[[0]])
        with self.assertRaisesRegex(ValueError, "blob index"):
            conv.plan_shader(t)

    @unittest.skipUnless(importlib.util.find_spec("UnityPy"), "needs UnityPy")
    def test_compute_warning(self):
        from unittest.mock import MagicMock
        from unity_shaders import convert
        obj = MagicMock()
        obj.type.name = "ComputeShader"
        obj.assets_file.header.version = 22
        obj.assets_file.unity_version = VERSION
        obj.read_typetree.return_value = dict(m_Name="Filter")
        src = self.touch("test.assets", header(b"", b""))
        with patch.object(convert.UnityPy, "load") as load:
            load.return_value.objects = [obj]
            stats = convert.convert_file(src, self.root, None, VERSION)
            self.assertIn("compute shader Filter", str(stats))
            obj.assets_file.unity_version = "6000.0.30f1"
            with self.assertRaisesRegex(ValueError, "shader layout"):
                convert.convert_file(src, self.root, None, VERSION)

    def test_metal_layout_and_signature(self):
        from unity_shaders import metal
        source = "struct A_Type { float a; }; struct B { float x; A_Type y; float z; };"
        nested = []
        size, fields = metal.struct_layout(source, "B", nested)
        self.assertEqual((size, nested[0]["index"], fields[-1]["index"]), (12, 4, 8))
        self.assertEqual(nested[0]["arraySize"], 0)
        array = source.replace("float a", "float2 a").replace(" y;", " y[3];")
        size, fields = metal.struct_layout(array, "B", [])
        self.assertEqual((size, fields[-1]["index"]), (40, 32))
        with self.assertRaisesRegex(ValueError, "array length"):
            metal.struct_layout(source.replace(" y;", " y[N];"), "B", [])
        sig = struct.pack("<II", 2, 8) + b"".join(
            struct.pack("<6I2B2xI", 0, 72, i, 0, 3, i, 7, 7, 0) for i in range(2))
        self.assertEqual(metal.input_signature({b"ISG1": sig + b"UV\0"}), [("UV0", 0, 0), ("UV1", 1, 0)])

    @unittest.skipUnless(os.getenv("DXBC2MSL") and os.getenv("DXBC_SAMPLE"), "needs translator and input")
    def test_translator_write_failure(self):
        cmd = [os.environ["DXBC2MSL"], os.environ["DXBC_SAMPLE"]]
        metal, reflection = self.root / "out.metal", self.root / "out.json"
        subprocess.run([*cmd, metal, reflection], check=True)
        for a, b in ((self.root, reflection), (metal, self.root)):
            self.assertNotEqual(subprocess.run([*cmd, a, b]).returncode, 0)
            result = subprocess.run([cmd[0], "--batch"], input=f"{cmd[1]}\t{a}\t{b}\n",
                                    text=True, capture_output=True, check=True)
            self.assertEqual(result.stdout.strip(), "fail 0")

    @unittest.skipUnless(sys.platform == "darwin", "macOS exclusive rename")
    def test_publish_race(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier = Barrier(2)
        out = self.root / "result.app"

        def run(name):
            stage = self.touch(name + "/marker", name.encode()).parent
            barrier.wait()
            try:
                build.publish(stage, out)
                return name
            except FileExistsError:
                return None

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run, ["one", "two"]))
        self.assertEqual(results.count(None), 1)
        self.assertIn((out / "marker").read_text(), results)

    def test_missing_typed_uav(self):
        from unity_shaders import rdef
        # SM5 pixel shader with a float RWTexture2D at u3, then ret.
        code = struct.pack("<7I", 0x50, 7, 0x0400189c, 0x11e000, 3, 0x5555, 0x0100003e)
        params = {"groups": [], "bindings": []}
        extra = rdef.typed_uavs({b"SHEX": code}, params)
        blob = rdef.build_rdef(params, 5, 0, 0, extra)
        self.assertEqual(struct.unpack_from("<7I", blob, 32), (4, 5, 4, 0xffffffff, 3, 1, 12))
        self.assertIn(b"uav3\0", blob)
        self.assertEqual(rdef.typed_uavs({}, params), [])
        with self.assertRaises(ValueError):
            rdef.typed_uavs({b"SHEX": code[:16]}, params)
