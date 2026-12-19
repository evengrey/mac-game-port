#!/usr/bin/env python3
"""Identify a Windows game's engine, version and likely blockers. Reads only.

  inspect_game.py GAME_FOLDER [--json]
"""
import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from godot_pck import NotPack, Pack, PackError  # noqa: E402

ANTI_CHEAT = re.compile(r"easyanticheat|battleye|beservice|vgk\.sys|gameguard|xigncode", re.I)
STEAM = re.compile(r"steam_api|steamworks|greenworks|godotsteam", re.I)


def walk(root, depth=4):
    """Relative paths, forward slashes, limited depth."""
    root = os.path.abspath(root)
    found = []
    for base, dirs, files in os.walk(root):
        rel = os.path.relpath(base, root)
        level = 0 if rel == "." else rel.count(os.sep) + 1
        for n in files + dirs:
            path = os.path.join(base, n)
            if os.path.islink(path) or not (os.path.isfile(path) or os.path.isdir(path)):
                continue
            found.append(n if rel == "." else os.path.join(rel, n).replace(os.sep, "/"))
        if level >= depth:
            dirs[:] = []
    return found


def godot(root):
    names = os.listdir(root)
    candidates = [os.path.join(root, n) for n in names if n.lower().endswith((".pck", ".exe"))]
    candidates = [p for p in candidates if not os.path.islink(p) and os.path.isfile(p)]
    candidates.sort(key=lambda p: (p.lower().endswith(".exe"), -os.path.getsize(p), p))
    for path in candidates:
        try:
            pack = Pack(path)
        except NotPack:
            continue
        except PackError as err:
            return {"engine": "Godot", "version": None, "pack": os.path.basename(path),
                    "notes": ["BLOCKER: %s" % err]}
        out = {"engine": "Godot", "version": pack.version, "pack": os.path.basename(path),
               "pack_format": pack.format, "embedded": pack.embedded, "encrypted": pack.encrypted,
               "extensions": [], "notes": []}
        if pack.encrypted:
            out["notes"].append("BLOCKER: encrypted pack. Stop; do not look for the key.")
        for e in pack.entries:
            if e.clean_path.endswith((".gdextension", ".gdnlib")) and not e.flags & 1:
                out["extensions"].append(e.clean_path)
        if out["extensions"]:
            out["notes"].append("Native extensions found. Their Mac libraries are normally absent from a Windows "
                                "export, and scripts that use them may fail to compile. See references/godot.md.")
        if any(n.startswith("data_") for n in names) or any(e.clean_path.endswith(".cs") for e in pack.entries):
            out["notes"].append("Possible C# game: needs the .NET build of Godot. build_godot_app.py does not handle this.")
        return out
    return None


def first_match(paths, pattern):
    rx = re.compile(pattern, re.I)
    return next((p for p in paths if rx.search(p)), None)


def unity_version(root, paths):
    ggm = first_match(paths, r"^[^/]+_Data/(globalgamemanagers|data\.unity3d|mainData)$")
    if ggm and os.path.isfile(os.path.join(root, ggm)):
        with open(os.path.join(root, ggm), "rb") as f:
            m = re.search(rb"\d{1,4}\.\d+\.\d+[abfp]\d+", f.read(4096))
            return m.group().decode() if m else None
    return None


def js_version(root, rel):
    if not os.path.isfile(os.path.join(root, rel)):
        return None
    with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
        m = re.search(r"RPGMAKER_VERSION\s*=\s*[\"']([\d.]+)", f.read(1 << 20))
    return m.group(1) if m else None


# (engine, regex that must match a path). First hit wins, so specific engines come first.
RULES = [
    ("RPG Maker MZ", r"(^|/)js/rmmz_core\.js$"),
    ("RPG Maker MV", r"(^|/)js/rpg_core\.js$"),
    ("RPG Maker VX Ace", r"\.rgss3a$|\.rvdata2$|RGSS3\w*\.dll$"),
    ("RPG Maker VX", r"\.rgss2a$|\.rvdata$|RGSS2\w*\.dll$"),
    ("RPG Maker XP", r"\.rgssad$|\.rxdata$|RGSS1\w*\.dll$"),
    ("RPG Maker 2000/2003", r"(^|/)RPG_RT\.(ldb|exe)$"),
    ("Ren'Py", r"^renpy/|\.rpa$|\.rpyc$"),
    ("Unity (IL2CPP)", r"^GameAssembly\.dll$|_Data/il2cpp_data"),
    ("Unity (Mono)", r"_Data/Managed/|^UnityPlayer\.dll$"),
    ("Unreal Engine", r"(^|/)Engine/Binaries|\.uproject$|Content/Paks"),
    ("GameMaker", r"(^|/)data\.win$"),
    ("TyranoBuilder/TyranoScript", r"(^|/)tyrano/"),
    ("Electron", r"resources/(app\.asar|app)$"),
    ("NW.js", r"(^|/)(nw\.dll|package\.nw)$"),
    ("LOVE", r"(^|/)love\.dll$|\.love$"),
    ("XNA/FNA/MonoGame", r"(^|/)(FNA|MonoGame\.Framework|Microsoft\.Xna\.Framework).*\.dll$"),
    ("Kirikiri", r"\.xp3$"),
    ("WOLF RPG Editor", r"\.wolf$|(^|/)BasicData/"),
]


def inspect(root):
    paths = walk(root)
    result = godot(root)
    if result is None:
        result = {"engine": "unknown", "version": None, "notes": []}
        for engine, rx in RULES:
            hit = first_match(paths, rx)
            if hit:
                result.update(engine=engine, evidence=hit)
                break
        if result["engine"].startswith("RPG Maker M"):
            result["version"] = js_version(root, result["evidence"])
        elif result["engine"].startswith("Unity"):
            result["version"] = unity_version(root, paths)
    cheat = first_match(paths, ANTI_CHEAT.pattern)
    if cheat:
        result["notes"].append("BLOCKER: anti-cheat component %s. Stop and tell the user." % cheat)
    result["native_libraries"] = sorted(p for p in paths if p.lower().endswith(".dll"))[:60]
    result["steam"] = sorted({p for p in paths if STEAM.search(p)})[:20]
    mac = [p for p in paths if p.endswith((".app", ".dylib", ".framework")) or re.search(r"(^|/)lib/[^/]*mac", p)]
    if mac:
        result["notes"].append("Mac files already present, check these first: " + ", ".join(sorted(mac)[:5]))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not os.path.isdir(a.folder):
        sys.exit("error: not a folder: %s" % a.folder)
    result = inspect(a.folder)
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print("%s %s" % (result.pop("engine"), result.pop("version") or "(version unknown)"))
    notes = result.pop("notes")
    for k, v in result.items():
        if v not in ([], None):
            print("  %s: %s" % (k, ", ".join(map(str, v)) if isinstance(v, list) else v))
    for n in notes:
        print("  ! " + n)


if __name__ == "__main__":
    main()
