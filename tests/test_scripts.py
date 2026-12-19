"""Tests on generated files. No game data needed."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import os
import struct
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "mac-game-port", "scripts")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)
import build_godot_app as build  # noqa: E402
import gdc_dump  # noqa: E402
import godot_pck as pck  # noqa: E402
import inspect_game  # noqa: E402

FILES = {"project.binary": b"ECFG", "a/empty.txt": b"", "a/中文.txt": "你好".encode(), "big.bin": bytes(range(256)) * 9}


class Temp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name

    def path(self, *parts):
        p = os.path.join(self.dir, *parts)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    def touch(self, rel, data=b""):
        with open(self.path(*rel.split("/")), "wb") as f:
            f.write(data)


class PackTest(Temp):
    def test_round_trip_all_formats(self):
        for fmt, version, prefix in ((1, (3, 5, 2), "res://"), (2, (4, 2, 1), "res://"), (3, (4, 6, 0), "")):
            with self.subTest(fmt=fmt):
                out = self.path("f%d.pck" % fmt)
                pck.write_pack(out, FILES, fmt, version, prefix)
                p = pck.Pack(out)
                self.assertEqual((p.format, p.version, p.prefix), (fmt, "%d.%d.%d" % version, prefix))
                self.assertEqual(p.files(), FILES)

    def test_embedded_in_executable(self):
        # Independent layouts. v1 stores absolute offsets, v2 may use either
        # base, and v3 always uses a relative base even with flags clear.
        exe = b"MZ" + bytes(998)
        entry = struct.pack("<I4s", 4, b"file")
        for fmt, flags in ((1, 0), (2, 0), (2, 2), (3, 0), (3, 2)):
            header = struct.pack("<4s4I", b"GDPC", fmt, 3 if fmt == 1 else 4, 5, 0)
            if fmt != 1:
                base = 160 + (len(exe) if fmt == 2 and not flags else 0)
                header += struct.pack("<IQ", flags, base)
            if fmt == 3:
                header += struct.pack("<Q", 164)
            header += bytes(64)
            directory = struct.pack("<I", 1) + entry + struct.pack("<QQ", 1160 if fmt == 1 else 0, 4)
            directory += bytes(16 if fmt == 1 else 20)
            body = (header + (directory if fmt != 3 else b"")).ljust(160, b"X") + b"data"
            if fmt == 3:
                body += directory
            self.touch("g.exe", exe + body + struct.pack("<Q4s", len(body), b"GDPC"))
            self.assertEqual(pck.Pack(self.path("g.exe")).files(), {"file": b"data"})

    def fixture(self, paths=(b"file",), flags=0, file_flags=0, offset=0, size=4, directory=108):
        header = struct.pack("<4s5IQQ", b"GDPC", 3, 4, 6, 0, flags, 104, directory)
        raw = header + bytes(64) + b"data" + struct.pack("<I", len(paths))
        for path in paths:
            raw += struct.pack("<I", len(path)) + path + struct.pack("<QQ16sI", offset, size, b"", file_flags)
        self.touch("game.PCK", raw)
        return pck.Pack(self.path("game.PCK"))

    def test_bad_offsets_flags_and_duplicates(self):
        for kwargs in (dict(flags=4), dict(flags=8), dict(file_flags=2), dict(file_flags=4),
                       dict(directory=2**64-1), dict(offset=1), dict(size=2**32),
                       dict(paths=[b"x", b"res://x"])):
            with self.subTest(kwargs=kwargs), self.assertRaises(pck.PackError):
                self.fixture(**kwargs)
            self.assertIn("BLOCKER", inspect_game.inspect(self.dir)["notes"][0])
        with patch.object(pck, "MAX_DATA", 7), self.assertRaises(pck.PackError):
            self.fixture([b"x", b"y"])
        with patch.object(pck, "MAX_INDEX", 3), self.assertRaises(pck.PackError):
            self.fixture()

    def test_add_files(self):
        src = self.path("a=b")
        Path(src).write_bytes(b"123")
        files = {"a": b"old"}
        with patch.object(pck, "MAX_DATA", 3):
            pck.add_files(files, [src + "=res://a"])
            self.assertEqual(files, {"a": b"123"})
            for dest in ("other", "xres://a", "a/" * 300 + "x"):
                with self.assertRaises(pck.PackError):
                    pck.add_files(files, [src + "=" + dest])
            with self.assertRaises(pck.PackError):
                pck.write_pack(self.path("large"), FILES, 3, (4, 6, 0))

    def test_encrypted_file(self):
        pack = self.fixture(file_flags=1)
        self.assertTrue(pack.encrypted)
        with self.assertRaises(pck.PackError):
            pck.extract(pack, self.dir, "no match")

    def test_existing_outputs(self):
        pack = self.fixture()
        self.touch("save", b"keep")
        os.link(self.path("save"), self.path("file"))
        with self.assertRaises(FileExistsError):
            pck.extract(pack, self.dir)
        with self.assertRaises(FileExistsError):
            pck.write_pack(self.path("file"), FILES, 3, (4, 6, 0))
        self.assertEqual(Path(self.path("save")).read_bytes(), b"keep")
        with patch.object(pack, "read", side_effect=AssertionError):
            self.assertEqual(pck.extract(pack, self.dir, "other"), 0)

    def test_encrypted_directory_is_refused(self):
        out = self.path("e.pck")
        pck.write_pack(out, FILES, 3, (4, 6, 0))
        with open(out, "r+b") as f:
            f.seek(20)
            f.write(struct.pack("<I", 3))
        p = pck.Pack(out)
        self.assertTrue(p.encrypted)
        with self.assertRaises(pck.PackError):
            p.files()

    def test_extract_stays_inside_the_folder(self):
        for path in (b"../x", b"/x", b"a/../x", b"a\\x", b"res://", b"x\0y", b"x\n", b"\xff"):
            with self.subTest(path=path), self.assertRaises(pck.PackError):
                self.fixture([path])
        os.symlink(self.dir, self.path("out", "link"))
        with self.assertRaises(pck.PackError):
            pck.extract(self.fixture([b"link/x"]), self.path("out"))
        self.assertFalse(os.path.exists(self.path("x")))
        with self.assertRaises(pck.PackError):
            pck.write_pack(self.path("bad"), {"../x": b""}, 3, (4, 6, 0))

    def test_harness_collisions(self):
        args = SimpleNamespace(test_dir=self.dir)
        pack = self.fixture()
        for name in ("port_tester.gd", "port_tester.gd.remap"):
            with self.assertRaises(pck.PackError):
                build.build_test(args, pack, {name: b""})
        self.touch("override.cfg", b"old")
        with self.assertRaises(pck.PackError):
            build.build_test(args, pack, {})
        self.assertEqual(Path(self.path("override.cfg")).read_bytes(), b"old")

    def test_stub_collision(self):
        for name in ("mac_stub_x.gd", "mac_stub_x.gd.remap"):
            self.fixture([name.encode()])
            with patch.object(build, "check_version"), patch.object(sys, "argv",
                    ["build", "--game", self.path("game.PCK"), "--test-dir", self.dir, "--stub", "X=missing"]):
                with self.assertRaisesRegex(pck.PackError, "stub path"):
                    build.main()

    def test_truncated_and_foreign_files(self):
        for name, data in (("t.pck", b"GDPC\x03\0\0\0"), ("n.exe", b"MZ" + b"\0" * 99), ("z", b"")):
            self.touch(name, data)
            with self.assertRaises(pck.PackError):
                pck.Pack(os.path.join(self.dir, name))


class BuildTest(unittest.TestCase):
    def test_class_cache(self):
        for start in (None, b"list=[]\n", b'list=[{\n"class": &"Other",\n}]\n', b"list=Array[Dictionary]([])\n"):
            files = {} if start is None else {build.CLASS_CACHE: start}
            build.register_class(files, "Steam", "stub.gd")
            text = files[build.CLASS_CACHE].decode()
            self.assertIn('"class": &"Steam"', text)
            self.assertEqual(text.count("["), text.count("]"))
            if start and b"Other" in start:
                self.assertIn("}, {", text)
            with self.assertRaises(pck.PackError):
                build.register_class(files, "Steam", "stub.gd")

    def test_extensions_are_dropped(self):
        files = {"a/x.gdextension": b"", "b/y.gdextension": b"",
                 build.EXTENSION_LIST: b"res://a/x.gdextension\nres://b/y.gdextension\n"}
        self.assertEqual(build.drop_extensions(files, "y"), ["a/x.gdextension"])
        self.assertEqual(files[build.EXTENSION_LIST], b"res://b/y.gdextension\n")
        build.drop_extensions(files)
        self.assertEqual(files, {})


class InspectTest(Temp):
    def check(self, engine, *paths):
        with tempfile.TemporaryDirectory() as d:
            for rel, data in paths:
                p = os.path.join(d, *rel.split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(data)
            result = inspect_game.inspect(d)
            self.assertEqual(result["engine"], engine)
            return result

    def test_engines(self):
        r = self.check("RPG Maker MV", ("www/js/rpg_core.js", b"Utils.RPGMAKER_VERSION = \"1.6.2\";"), ("nw.dll", b""))
        self.assertEqual(r["version"], "1.6.2")
        r = self.check("Unity (Mono)", ("G_Data/Managed/a.dll", b""), ("G_Data/globalgamemanagers", b"\0\0" + b"2021.3.5f1\0"))
        self.assertEqual(r["version"], "2021.3.5f1")
        self.check("Unity (IL2CPP)", ("GameAssembly.dll", b""), ("UnityPlayer.dll", b""))
        self.check("Ren'Py", ("renpy/common.rpy", b""), ("game/script.rpyc", b""))
        self.check("GameMaker", ("data.win", b""))
        self.check("unknown", ("readme.txt", b""))

    def test_anti_cheat_is_a_blocker(self):
        r = self.check("Unity (Mono)", ("UnityPlayer.dll", b""), ("EasyAntiCheat/EasyAntiCheat.exe", b""))
        self.assertTrue(any(n.startswith("BLOCKER") for n in r["notes"]))

    def test_non_files(self):
        os.symlink("missing", self.path("game.exe"))
        os.mkfifo(self.path("large.pck"))
        os.symlink("missing", self.path("js", "rpg_core.js"))
        self.assertEqual(inspect_game.inspect(self.dir)["engine"], "unknown")

    def test_godot(self):
        pck.write_pack(self.path("g.pck"), dict(FILES, **{"x.gdextension": b"[libraries]"}), 3, (4, 6, 0))
        r = inspect_game.inspect(self.dir)
        self.assertEqual((r["engine"], r["version"], r["extensions"]), ("Godot", "4.6.0", ["x.gdextension"]))


def compiled(version):
    """`var hp = 7` as an uncompressed token file."""
    name = b"".join(struct.pack("<I", ord(c)) for c in "hp")
    names = struct.pack("<I", 2) + bytes(b ^ 0xB6 for b in name)
    const = struct.pack("<Ii", 2, 7)
    head = [1, 1, 1] + ([0] if version == 100 else []) + [4]
    lines = struct.pack("<II", 0, 3) + struct.pack("<II", 0, 1)
    tokens = b"".join(struct.pack("<II", k | v << 8 | 0x80, 3) if wide else struct.pack("<BI", k, 3)
                      for k, v, wide in ((70, 0, 0), (2, 0, 1), (28, 0, 0), (3, 0, 1)))
    body = struct.pack("<%dI" % len(head), *head) + names + const + lines + tokens
    return b"GDSC" + struct.pack("<II", version, 0) + body


class ScriptDumpTest(unittest.TestCase):
    def test_listing(self):
        for version in (100, 101):
            s = gdc_dump.Script(compiled(version))
            self.assertEqual(s.names, ["hp"])
            self.assertEqual(s.listing().split(), ["3", "var", "hp", "=", "7"])

    def test_bounds_and_first_line(self):
        data = compiled(101)
        for broken in (data[:32] + bytes([0xb6]*4) + data[36:], data[:-1], data[:12+16+6], data[:8] + struct.pack("<I", 2**31)):
            with self.assertRaises((ValueError, struct.error)):
                gdc_dump.Script(broken).listing()
        with patch.object(gdc_dump, "decompress", return_value=data):
            with self.assertRaises(ValueError):
                gdc_dump.Script(data[:8] + struct.pack("<I", 4))
        # The first line usually has no map entry.
        raw = data[:20] + bytes(4) + data[24:48] + data[64:]
        self.assertEqual(gdc_dump.Script(raw).listing().split()[0], "3")

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            gdc_dump.Script(b"nope" * 8)


class ShellTest(Temp):
    def shell(self, action, *args):
        return subprocess.run(["bash", os.path.join(SCRIPTS, "port_test.sh"), action, self.dir, *args],
                              capture_output=True, text=True, timeout=4)

    def test_save_copy(self):
        save = Path(self.dir, "My [save]")
        save.mkdir()
        (save / "slot").write_text("old")
        # Missing player causes a fast startup failure after the copy.
        self.assertNotEqual(self.shell("start", "missing", str(save) + "/").returncode, 0)
        slot = Path(self.dir, "home/Library/Application Support/Godot/app_userdata", save.name, "slot")
        self.assertEqual(slot.read_text(), "old")
        slot.write_text("new")
        self.assertNotEqual(self.shell("start", "missing", str(save)).returncode, 0)
        self.assertEqual(slot.read_text(), "new")

    def test_save_links(self):
        os.symlink("missing", self.path("saves", "slot"))
        self.assertIn("unexpected file", self.shell("start", "missing", self.path("saves")).stderr)
        os.symlink(self.dir, self.path("home", "Library"))
        self.assertIn("linked test home", self.shell("start", "missing").stderr)

    def test_control_files(self):
        self.touch("run", b"run-test")
        self.touch("run-test/n", b"0")
        self.touch("run-test/1.done")
        self.assertEqual(self.shell("send", "click", "10", "20").returncode, 0)
        cmd = Path(self.path("run-test/cmd"))
        self.assertEqual(cmd.read_text(), "1 click 10 20 1\n")
        self.touch("run-test/2.done")
        self.assertEqual(self.shell("stop").returncode, 0)
        self.assertEqual(cmd.read_text(), "2 quit\n")
        self.touch("run-test/3.done")
        self.touch("run-test/3.error", b"miss")
        self.assertIn("miss", self.shell("send", "cursor", "1", "2").stderr)
        self.touch("run-test/n", b"n + 1")
        self.assertIn("invalid counter", self.shell("send", "shot").stderr)
        self.touch("run", b"../outside")
        self.assertIn("invalid run", self.shell("send", "shot").stderr)
        self.assertIn("invalid number", self.shell("send", "click", "*", "0").stderr)


    @unittest.skipUnless(os.environ.get("GODOT_BIN"), "set GODOT_BIN for the headless harness test")
    def test_cursor_miss(self):
        self.touch("project.godot", b'config_version=5\n[application]\nconfig/name="HarnessTest"\n')
        self.touch("tester.gd", (Path(SCRIPTS).parent / "assets" / "port_tester.gd").read_bytes())
        self.touch("run.gd", b"""extends SceneTree
func _initialize():
    root.add_child(load("res://tester.gd").new())
""")
        self.touch("cmd", b"1 cursor 10000 10000 0")
        env = dict(os.environ, HOME=self.dir, CFFIXED_USER_HOME=self.dir, PORT_TEST_DIR=self.dir)
        result = subprocess.run([env["GODOT_BIN"], "--headless", "--path", self.dir, "--script", "run.gd",
                                 "--quit-after", "60", "--fixed-fps", "60"],
                                env=env, capture_output=True, timeout=10, text=True)
        self.assertTrue(Path(self.path("1.error")).exists(), result.stdout + result.stderr)
        self.assertNotIn("PORT_TESTER cursor at", result.stdout)

    def test_syntax(self):
        subprocess.run(["bash", "-n", os.path.join(SCRIPTS, "port_test.sh")], check=True)


if __name__ == "__main__":
    unittest.main()
