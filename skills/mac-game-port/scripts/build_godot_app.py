#!/usr/bin/env python3
"""Build a Mac app from a Windows Godot 4 game and an official Godot.app.

  build_godot_app.py --game GAME.pck|GAME.exe --godot /Applications/Godot.app \\
      --name "My Game" --out OUT_DIR [--add SRC=DEST ...] [--steam-stub] [--icon PNG]
  build_godot_app.py ... --test-dir DIR    test pack with the click harness, no app

The source game is only read. All .gdextension descriptors are dropped
unless explicitly kept.
"""
import argparse
import os
import plistlib
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), "assets")
sys.path.insert(0, HERE)
from godot_pck import Pack, PackError, add_files, write_pack  # noqa: E402

CLASS_CACHE = ".godot/global_script_class_cache.cfg"
EXTENSION_LIST = ".godot/extension_list.cfg"
CLASS_ENTRY = """{
"base": &"RefCounted",
"class": &"%s",
"icon": "",
"is_abstract": false,
"is_tool": false,
"language": &"GDScript",
"path": "res://%s"
}"""


def register_class(files, name, path):
    """Exported games resolve class_name through this cache, so a new class must be listed."""
    text = files.get(CLASS_CACHE, b"list=[]").decode("utf-8").strip()
    if re.search(r'"class":\s*&?"%s"' % re.escape(name), text):
        raise PackError("the game already defines a class named %s" % name)
    m = re.match(r"(list\s*=\s*(?:Array\[Dictionary\]\()?\[)(.*)(\]\)?)$", text, re.S)
    if not m:
        raise PackError("unexpected format in %s" % CLASS_CACHE)
    body = m.group(2).strip()
    entry = CLASS_ENTRY % (name, path)
    files[CLASS_CACHE] = (m.group(1) + (body + ", " if body else "") + entry + m.group(3) + "\n").encode()


def drop_extensions(files, keep=None):
    dropped = [p for p in files if p.endswith(".gdextension") and not (keep and re.search(keep, p))]
    for p in dropped:
        del files[p]
    if EXTENSION_LIST in files:
        lines = files[EXTENSION_LIST].decode("utf-8").splitlines()
        left = [x for x in lines if x.strip() and x.replace("res://", "").strip() not in dropped]
        if left:
            files[EXTENSION_LIST] = ("\n".join(left) + "\n").encode()
        else:
            del files[EXTENSION_LIST]
    return dropped


def godot_binary(app):
    with open(os.path.join(app, "Contents", "Info.plist"), "rb") as f:
        return os.path.join(app, "Contents", "MacOS", plistlib.load(f)["CFBundleExecutable"])


def check_version(app, pack):
    out = subprocess.run([godot_binary(app), "--version"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         timeout=60).stdout.decode().strip()
    text = out.splitlines()[-1] if out else "unknown"
    got = tuple(int(x) for x in re.findall(r"\d+", text)[:2])
    if got != (pack.major, pack.minor):
        raise PackError("the game needs Godot %d.%d, this Godot.app is %s" % (pack.major, pack.minor, text))
    return text


def make_icon(png, icns):
    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, "i.iconset")
        os.mkdir(folder)
        for size in (16, 32, 128, 256, 512):
            for scale, suffix in ((1, ""), (2, "@2x")):
                px = str(size * scale)
                subprocess.run(["sips", "-s", "format", "png", "-z", px, px, png, "--out",
                                os.path.join(folder, "icon_%dx%d%s.png" % (size, size, suffix))],
                               check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["iconutil", "-c", "icns", folder, "-o", icns], check=True)


def build_app(args, pack, files, engine):
    if "/" in args.name or args.name.startswith("."):
        raise PackError("not a usable app name: %s" % args.name)
    app = os.path.join(args.out, args.name + ".app")
    if os.path.lexists(app):
        raise PackError("already exists, not overwriting: %s" % app)
    os.makedirs(args.out, exist_ok=True)
    subprocess.run(["ditto", args.godot, app], check=True)
    contents = os.path.join(app, "Contents")
    old = godot_binary(app)
    # Godot looks for Resources/<executable name>.pck, so the two names must match.
    exe = re.sub(r"[^A-Za-z0-9]", "", args.name) or "Game"
    os.rename(old, os.path.join(contents, "MacOS", exe))
    write_pack(os.path.join(contents, "Resources", exe + ".pck"), files, pack.format,
               (pack.major, pack.minor, pack.patch), pack.prefix)
    plist = os.path.join(contents, "Info.plist")
    with open(plist, "rb") as f:
        info = plistlib.load(f)
    for key in ("CFBundleDocumentTypes", "UTExportedTypeDeclarations", "UTImportedTypeDeclarations", "CFBundleIconName"):
        info.pop(key, None)
    info.update(CFBundleExecutable=exe, CFBundleName=args.name, CFBundleDisplayName=args.name,
                CFBundleIdentifier=args.bundle_id or "local.macgameport." + exe.lower(),
                LSApplicationCategoryType="public.app-category.games")
    if args.icon:
        make_icon(args.icon, os.path.join(contents, "Resources", "GameIcon.icns"))
        info["CFBundleIconFile"] = "GameIcon.icns"
    with open(plist, "wb") as f:
        plistlib.dump(info, f)
    # The bundle changed, so Godot's own signature no longer holds. Sign it ad hoc for this Mac.
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", app], check=True, stderr=subprocess.DEVNULL)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
    print("built %s (engine %s)" % (app, engine))


def build_test(args, pack, files):
    d = os.path.abspath(args.test_dir)
    if "port_tester.gd" in files or "port_tester.gd.remap" in files:
        raise PackError("test harness path already in use")
    os.makedirs(d, exist_ok=True)
    if os.path.lexists(os.path.join(d, "override.cfg")):
        raise PackError("use a fresh test directory")
    with open(os.path.join(ASSETS, "port_tester.gd"), "rb") as f:
        files["port_tester.gd"] = f.read()
    write_pack(os.path.join(d, "test.pck"), files, pack.format, (pack.major, pack.minor, pack.patch), pack.prefix)
    # Godot reads an override.cfg that sits beside the main pack.
    with open(os.path.join(d, "override.cfg"), "x") as f:
        f.write('[autoload]\n\nPortTester="*res://port_tester.gd"\n')
    print("built %s; start it with scripts/port_test.sh" % os.path.join(d, "test.pck"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True)
    ap.add_argument("--godot", default="/Applications/Godot.app")
    ap.add_argument("--name", help="app name")
    ap.add_argument("--out", help="folder for the app")
    ap.add_argument("--bundle-id")
    ap.add_argument("--icon", help="square PNG")
    ap.add_argument("--add", action="append", default=[], metavar="SRC=DEST", help="put a file into the pack")
    ap.add_argument("--steam-stub", action="store_true", help="add assets/steam_stub.gd as class Steam")
    ap.add_argument("--stub", action="append", default=[], metavar="CLASS=FILE", help="add your own stand-in class")
    ap.add_argument("--keep-extension", metavar="REGEX", help="keep matching .gdextension files")
    ap.add_argument("--test-dir", help="build a test pack here instead of an app")
    a = ap.parse_args()
    a.godot = os.path.abspath(a.godot)
    if a.out:
        a.out = os.path.abspath(a.out)
    if a.icon:
        a.icon = os.path.abspath(a.icon)
    if not a.test_dir and not (a.name and a.out):
        ap.error("--name and --out are required unless --test-dir is used")

    pack = Pack(a.game)
    if pack.major != 4:
        raise PackError("this builder handles Godot 4; the game uses %s (see references/godot.md)" % pack.version)
    if pack.encrypted:
        raise PackError("encrypted pack")
    engine = check_version(a.godot, pack)
    files = pack.files()
    add_files(files, a.add)
    for p in drop_extensions(files, a.keep_extension):
        print("left out extension: %s" % p)
    stubs = list(a.stub) + (["Steam=" + os.path.join(ASSETS, "steam_stub.gd")] if a.steam_stub else [])
    for spec in stubs:
        cls, sep, src = spec.partition("=")
        if not sep or not cls.isidentifier():
            raise PackError("--stub needs CLASS=FILE")
        dest = "mac_stub_%s.gd" % cls.lower()
        if dest in files or dest + ".remap" in files:
            raise PackError("stub path already in use: " + dest)
        with open(src, "rb") as f:
            files[dest] = f.read()
        register_class(files, cls, dest)
    if a.test_dir:
        build_test(a, pack, files)
    else:
        build_app(a, pack, files, engine)


if __name__ == "__main__":
    try:
        main()
    except (PackError, OSError, ValueError, re.error, subprocess.SubprocessError) as e:
        sys.exit("error: %s" % e)
