#!/usr/bin/env python3
"""Build a private Apple Silicon app from a Windows Unity Mono installation."""
import argparse
import base64
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import ctypes
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import tempfile
import sys
import unicodedata

from inspect_game import ANTI_CHEAT

TOOLS = Path(__file__).resolve().parent / "unity_shaders"
PREFIX = "{UnityEngine.AddressableAssets.Addressables.RuntimePath}/"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def one(items, description):
    items = list(items)
    require(len(items) == 1, f"Expected one {description}, found {len(items)}")
    return items[0]


def leaf(name):
    require(name and name not in (".", "..") and not re.search(r"[/\\:\x00-\x1f]", name),
            f"Invalid filename: {name!r}")
    return name


def inspect_game(game):
    seen = set()
    for path in game.rglob("*"):
        key = unicodedata.normalize("NFC", str(path)).casefold()
        require(key not in seen, f"Case or Unicode collision: {path}")
        seen.add(key)
        name = path.name.lower()
        require(not path.is_symlink(), f"Symlink in game: {path}")
        require(path.is_file() or path.is_dir(), f"Unsupported file: {path}")
        require(name not in ("gameassembly.dll", "il2cpp_data", "global-metadata.dat"),
                f"IL2CPP component: {path}")
        require(not ANTI_CHEAT.search(name) and not re.search(
            r"anti[ _-]?cheat|easyanticheat|faceit|vanguard|equ8|nprotect|bedaisy|start_protected_game", name),
            f"Possible anti-cheat component: {path}")
    data = one(game.glob("*_Data"), "Windows *_Data directory")
    exe = game / (leaf(data.name[:-5]) + ".exe")
    for path in (exe, game / "UnityPlayer.dll", data / "Managed/mscorlib.dll",
                 data / "Managed/UnityEngine.CoreModule.dll", data / "globalgamemanagers",
                 data / "Resources/unity_builtin_extra", data / "Resources/unity default resources"):
        require(path.is_file(), f"Unknown Unity Mono layout, missing {path}")
    require(not (data / "data.unity3d").exists(), "Packed player data is unsupported")
    return data, exe


def native_warnings(data, swaps, plugins):
    supplied = {p.name.casefold() for p in plugins.iterdir()}
    for path in sorted(data.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(data)
        if rel.parts[0] == "Plugins":
            reason = ("Burst jobs need a managed fallback or matching Mac build"
                      if "burst" in path.name.lower() else "plugin features may fail")
            yield f"Omitted {rel} — {reason}"
        elif path.suffix.lower() == ".dll" and not (rel.parent == Path("Managed") and path.name in swaps):
            import dnfile
            with dnfile.dnPE(str(path), fast_load=True, clr_lazy_load=True) as pe:
                pe.parse_data_directories(directories=[14])
                if not pe.net:
                    yield f"Unchanged native Windows DLL {rel} — Mac code cannot load it"
                    continue
                for name in sorted({str(r.ImportScope.row.Name) for r in pe.net.mdtables.ImplMap or []}):
                    if name == "__Internal":
                        continue
                    stem = re.sub(r"\.(dll|dylib|so)$", "", Path(name).name, flags=re.I)
                    target = (stem if stem.startswith("lib") else "lib" + stem) + ".dylib"
                    if not supplied.intersection((name.casefold(), target.casefold())):
                        yield (f"{rel} imports {name} — calls may fail. For a vendor library add "
                               f"--plugin ARM64_FILE {target}")


def check_version(version):
    require(re.fullmatch(r"2022\.3\.\d+f\d+", version),
            f"Unsupported Unity {version}: expected 2022.3 release shader layout")
    if version not in ("2022.3.22f1", "2022.3.47f1"):
        print(f"Warning: untested Unity patch {version}", file=sys.stderr)


def player_version(binary):
    matches = re.findall(rb"\x00(\d+\.\d+\.\d+[abfp]\d+)_([0-9a-f]{12})\x00", binary)
    version, revision = one(set(matches), "UnityPlayer version and revision")
    return version.decode(), revision.decode()


def patch_settings(raw, version, background):
    from unity_shaders.serialized import _header
    check_version(version)
    import UnityPy
    _header(raw)
    objects = UnityPy.load(raw).objects
    result = bytearray(raw)
    for kind, field, old, new in (("BuildSettings", "m_GraphicsAPIs", [2], [16]),
                                  ("PlayerSettings", "runInBackground", False, True)):
        obj = one((o for o in objects if o.type.name == kind), kind)
        tree = obj.read_typetree()
        require(obj.assets_file.unity_version == version and tree.get("m_Version", version) == version,
                f"Unity version mismatch: {obj.assets_file.unity_version} vs player {version}")
        require(obj.assets_file.target_platform in (5, 19), "Expected Windows player settings")
        if kind == "PlayerSettings" and (not background or tree.get(field) is True):
            continue
        require(tree.get(field) == old, f"Unsupported {field}: {tree.get(field)}")
        start = obj.byte_start
        before = raw[start:start + obj.byte_size]
        require(obj.save_typetree(tree) == before, f"Unknown {kind} layout")
        after = obj.save_typetree(dict(tree, **{field: new}))
        require(len(after) == len(before) and sum(a != b for a, b in zip(before, after)) == 1,
                f"Unexpected {field} change")
        result[start:start + len(after)] = after
    return bytes(result)


def check_corlib(runtime, library):
    guid = one(re.findall(rb"\x00([0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12})"
                          rb"\x00The runtime did not find the mscorlib", runtime), "Mono corlib GUID")
    require(guid.decode().encode("utf-16le") in library,
            f"Wrong corlib interface, expected {guid.decode()}")


def libraries(data, payload, player, donors):
    runtime = one((player / "Contents/Frameworks").glob("libmonobdwgc*.dylib"), "Mono runtime").read_bytes()
    managed = data / "Managed"
    roots = [d / "Contents/Resources/Data/Managed" for d in donors]
    for donor in donors:
        require((donor / "Contents/Frameworks/UnityPlayer.dylib").is_file(),
                f"Expected a Mac Unity player in {donor}")
    for root in [managed] + roots:
        check_corlib(runtime, (root / "mscorlib.dll").read_bytes())
    swaps = {}
    engine = payload / "Variations/mono/Managed"
    for dll in managed.glob("*.dll"):
        if (engine / dll.name).is_file():
            swaps[dll.name] = engine / dll.name
        elif re.fullmatch(r"(mscorlib|netstandard|System|(?:System|Mono)\..+)\.dll", dll.name):
            source = next((r / dll.name for r in roots if (r / dll.name).is_file()), None)
            require(source, f"Missing Mac class library {dll.name}, add another --donor")
            swaps[dll.name] = source
    require("UnityEngine.CoreModule.dll" in swaps, "Missing Mac engine modules")
    return swaps


def update_record(extra, offset, size):
    require(0 <= offset < len(extra) and extra[offset] == 7, "Unknown catalog record")
    cursor = offset + 1
    for _ in range(2):
        cursor += 1 + extra[cursor]
    length, = struct.unpack_from("<I", extra, cursor)
    start = cursor + 4
    record = extra[start:start + length].decode("utf-16le")
    options = json.loads(record)
    require(not options.get("m_UseUWRForLocalBundles"), "Web requests for local bundles unsupported")
    for field, value in (("m_Crc", 0), ("m_BundleSize", size)):
        require(type(options[field]) is int, f"Unexpected {field}")
        record, count = re.subn(r'("' + field + r'"\s*:\s*)([0-9]+)',
                                lambda m: m[1] + str(value).ljust(len(m[2])), record)
        require(count == 1, f"Ambiguous {field}")
        options[field] = value
    # A larger decimal size can borrow whitespace left by the old CRC.
    excess = len(record.encode("utf-16le")) - length
    if excess > 0:
        record = re.sub(r'("m_Crc"\s*:\s*0) +',
                        lambda m: m[0][:-excess // 2] if len(m[0]) - len(m[1]) >= excess // 2
                        else m[0], record)
    encoded = record.encode("utf-16le")
    require(len(encoded) == length and json.loads(record) == options,
            "Catalog size would move record offsets")
    extra[start:start + length] = encoded


def patch_catalog(path):
    catalog = json.loads(path.read_bytes())
    ids = catalog["m_InternalIds"] = [s.replace("\\", "/") for s in catalog["m_InternalIds"]]
    extra = bytearray(base64.b64decode(catalog["m_ExtraDataString"], validate=True))
    entries = base64.b64decode(catalog["m_EntryDataString"], validate=True)
    require(len(entries) == 4 + 28 * struct.unpack_from("<I", entries)[0], "Invalid catalog entry table")
    seen = set()
    for i, provider, _, _, offset, _, _ in struct.iter_unpack("<7i", entries[4:]):
        require(0 <= i < len(ids) and 0 <= provider < len(catalog["m_ProviderIds"]), "Invalid catalog index")
        if not catalog["m_ProviderIds"][provider].endswith(".AssetBundleProvider"):
            continue
        name = ids[i]
        relative = Path(name[len(PREFIX):])
        require(name.startswith(PREFIX) and not relative.is_absolute() and ".." not in relative.parts
                and ":" not in name and (path.parent / relative).resolve().is_relative_to(path.parent.resolve())
                and offset not in seen, f"Unsupported bundle path or shared record: {name}")
        bundle = path.parent / relative
        require(bundle.is_file(), f"Missing bundle {bundle}")
        require(bundle.suffix.lower() in BUNDLE_SUFFIXES, f"Unscanned catalog bundle: {bundle}")
        update_record(extra, offset, bundle.stat().st_size)
        seen.add(offset)
    require(seen, "No local bundle entries")
    catalog["m_ExtraDataString"] = base64.b64encode(extra).decode()
    path.write_text(json.dumps(catalog, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
    return len(seen)


BUNDLE_SUFFIXES = (".bundle", ".unity3d")


def candidates(data):
    for file in data.rglob("*"):
        if file.is_file() and (file.suffix.lower() in (".assets", *BUNDLE_SUFFIXES)
                               or file.name == "unity_builtin_extra" or re.fullmatch(r"level\d+", file.name)):
            yield file


def convert(args):
    from unity_shaders.convert import convert_file
    file, work, version = args
    try:
        return convert_file(file, work / "cache", work / "dxbc2msl", version)
    except Exception as exc:
        raise ValueError(f"{file}: {exc}") from exc


def shaders(data, work, source, check, version):
    subprocess.run(["bash", TOOLS / "build.sh", *([source.resolve()] if source else [])],
                   cwd=work, check=True)
    stats = Counter()
    with ProcessPoolExecutor(4) as pool:
        for counts in pool.map(convert, ((p, work, version) for p in candidates(data)), chunksize=20):
            stats.update(counts)
    warnings = []
    for key in list(stats):
        if key.startswith("Warning:"):
            warnings.append(f"{key[9:]} (x{stats.pop(key)})")
    print(dict(stats), flush=True)
    require(stats["variant converted"], "No D3D11 variants found")
    if check:
        files = list((work / "cache").glob("*.metal"))
        for i in range(0, len(files), 500):
            subprocess.run([work / "mslcheck", *files[i:i + 500]], check=True)
    return warnings


def metadata(contents, template, args, exe, version, revision):
    info = plistlib.loads((template / "Info.plist").read_bytes())
    info.update(CFBundleExecutable=exe.stem, CFBundleIdentifier=args.bundle_id,
                CFBundleName=args.name, CFBundleDisplayName=args.name,
                CFBundleShortVersionString="1.0", CFBundleVersion="1", UnityBuildNumber=revision,
                LSMinimumSystemVersion="12.0", LSApplicationCategoryType="public.app-category.games",
                CFBundleGetInfoString=f"Unity Player version {version} ({revision})",
                CFBundleIconFile="AppIcon.icns", NSHighResolutionCapable=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    (contents / "PkgInfo").write_bytes(b"APPL????")
    from unity_shaders.icon import main
    main(str(exe), str(contents / "Resources/AppIcon.icns"))


def publish(stage, output):
    # macOS RENAME_EXCL also refuses a racing empty directory or broken link.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renamex_np(os.fsencode(stage), os.fsencode(output), 4):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), output)


def build(args):
    game = args.game.resolve(strict=True)
    out = args.out.resolve()
    output = out / (leaf(args.name) + ".app")
    require(not os.path.lexists(output), f"Output exists: {output}")
    require(not re.search(r"[\t\r\n]", str(out)), "Invalid work path")
    require(re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", args.bundle_id), "Invalid bundle ID")
    for root in [game, args.component, *args.donor, *([args.hlslcc] if args.hlslcc else [])]:
        root = root.resolve(strict=True)
        # samefile also catches aliases on case-insensitive volumes.
        require(not any(p.exists() and root.samefile(p) for p in (out, *out.parents)),
                f"Output inside input: {root}")
    data, exe = inspect_game(game)
    payload = one((p for p in (args.component, args.component / "TargetSupport.pkg.tmp/Payload")
                   if (p / "Variations").is_dir()), "unpacked Mac Mono payload")
    player = payload / "Variations/macos_arm64_player_nondevelopment_mono/UnityPlayer.app"
    template = payload / "Source/Player/MacPlayer/MacPlayerEntryPoint"
    version, revision = player_version((player / "Contents/Frameworks/UnityPlayer.dylib").read_bytes())
    require(player_version((game / "UnityPlayer.dll").read_bytes()) == (version, revision),
            f"Windows player version or revision differs from {version} ({revision})")
    settings = patch_settings((data / "globalgamemanagers").read_bytes(), version, args.run_in_background)
    swaps = libraries(data, payload, player, args.donor)
    print(f"Unity {version} ({revision}), replacing {len(swaps)} libraries", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        work = Path(temp)
        stage = work / output.name
        shutil.copytree(player, stage)
        contents = stage / "Contents"
        (contents / "MacOS/UnityPlayer").rename(contents / "MacOS" / exe.stem)
        resources = contents / "Resources"
        dest = resources / "Data"
        shutil.copytree(data, dest, copy_function=shutil.copyfile,
                        ignore=lambda root, names: ["Plugins"] if Path(root) == data else [])
        (dest / "globalgamemanagers").write_bytes(settings)
        for name, source in swaps.items():
            shutil.copyfile(source, dest / "Managed" / name)
        shutil.copyfile(resources / "unity default resources", dest / "Resources/unity default resources")
        shutil.copytree(payload / "MonoBleedingEdge", contents / "MonoBleedingEdge")
        shutil.copytree(template / "Resources/MainMenu.nib", resources / "MainMenu.nib")
        plugins = contents / "PlugIns"
        plugins.mkdir(exist_ok=True)
        for source, name in args.plugin:
            target = plugins / leaf(name)
            require(not target.exists(), f"Duplicate plugin {name}")
            subprocess.run(["lipo", str(Path(source).resolve()), "-verify_arch", "arm64"], check=True)
            shutil.copy(source, target)
        metadata(contents, template, args, exe, version, revision)
        warnings = list(native_warnings(data, swaps, plugins))
        warnings.extend(shaders(dest, work, args.hlslcc, args.check_metal, version))
        aa = dest / "StreamingAssets/aa"
        if aa.exists():
            catalog = one(aa.glob("catalog*"), "local Addressables catalog.json")
            require(catalog.name == "catalog.json", "Unsupported Addressables catalog")
            print("Local bundles:", patch_catalog(catalog))
        subprocess.run(["codesign", "--force", "--deep", "-s", "-", stage], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", stage], check=True)
        publish(stage, output)
    for warning in warnings:
        print("Warning:", warning, file=sys.stderr)
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("game", "component", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--donor", type=Path, action="append", required=True, help="Mac .app, repeat in priority order")
    parser.add_argument("--name", required=True)
    parser.add_argument("--bundle-id", required=True)
    parser.add_argument("--plugin", nargs=2, action="append", default=[], metavar=("FILE", "TARGET"))
    parser.add_argument("--run-in-background", action="store_true")
    parser.add_argument("--check-metal", action="store_true")
    parser.add_argument("--hlslcc", type=Path, help="local Git checkout, otherwise fetch the pinned revision")
    args = parser.parse_args()
    try:
        build(args)
    except Exception as exc:
        parser.exit(1, f"Unity build failed ({type(exc).__name__}): {exc}\n")


if __name__ == "__main__":
    main()
