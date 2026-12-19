# Godot

Contents: [Versions](#versions) · [Build](#build) · [Loose files](#loose-files) · [Missing plugins](#missing-plugins) ·
[Saves](#saves) · [Problems](#problems) · [Godot 3 and C#](#godot-3-and-c)

**Tested** on Apple M2 with one 4.6.0 game (format 3, GL Compatibility) and the 4.6.2 editor.
Built and signed the app. Verified Chinese text, clicks and save/reload in a separate test pack using
the offline Steam stub. Other versions and embedded packs have synthetic tests only.

Use a standalone `.pck` or an executable with the Godot footer at EOF. Signed executables with data after
the footer may go undetected. The tools target small complete packs (1 GiB total payload, 64 MiB index).
They refuse encryption, sparse bundles, removal markers and deltas. Use fresh output paths.
See Godot’s [v1 reader](https://github.com/godotengine/godot/blob/3.5/core/io/file_access_pack.cpp)
and [v2/v3 reader](https://github.com/godotengine/godot/blob/4.6/core/io/file_access_pack.cpp).

## Versions

Use an official Godot with the same major.minor as the pack. Prefer the same patch. Test any substitute.
With permission, use
<https://godotengine.org/download/archive/> if the user has none; check /Applications and the Steam library first.
The builder puts a pack named for the executable in `Contents/Resources` of a copy of the editor app.

## Build

```bash
python3 scripts/build_godot_app.py --game GAME.pck --godot /Applications/Godot.app \
  --name "Game Name" --out WORK/app
```

The builder signs ad hoc and verifies the signature. Add `--icon icon.png` for a square PNG.
Use a trusted official Godot.app. The builder runs its executable to check the version.

## Loose files

Compare files beside the executable with `python3 scripts/godot_pck.py list GAME.pck`.
For a translation read via `res://text.data`, append `--add "path/to/text.data=text.data"`.
This replaces any pack entry at that path. Repeat for each file. Executable-relative paths need separate handling.
Search full script listings for filenames. `--names` omits string constants.

## Missing plugins

The builder drops **all** `.gdextension` descriptors by default. Review each first. Stop if any implements
a required licence check. For essential functionality look for the matching official Mac library.
`--keep-extension REGEX` preserves matching descriptors only. Supplying Mac libraries is untested.

1. Run `python3 scripts/godot_pck.py extract GAME.pck DIR --match '\.gdc$'`, then
   `find DIR -name '*.gdc' -exec python3 scripts/gdc_dump.py --names {} +` for identifiers.
   Use `python3 scripts/gdc_dump.py FILE.gdc` for tokens and line numbers. Compressed files need
   `zstd` or Python 3.14+ with Zstandard. Large scripts and some constant types are unsupported.
2. Check for an optional offline path. Missing plugin classes may prevent scripts from compiling.
3. For optional Steam integration, add `--steam-stub` or customize a copy of `assets/steam_stub.gd`
   and use `--stub Steam=my_stub.gd` instead. Check return types and failure values against the
   game's API. The static stub omits signals, achievements and cloud sync.
4. Verify the game permits offline play. Stop if it requires Steam. Never claim it is running or owned.

## Saves

`user://` maps to these folders, where NAME is `application/config/name` in the project settings:

| | Default | With `use_custom_user_dir` |
|---|---|---|
| Windows | `%APPDATA%\Godot\app_userdata\NAME` | `%APPDATA%\CUSTOM` |
| macOS | `~/Library/Application Support/Godot/app_userdata/NAME` | `~/Library/Application Support/CUSTOM` |

CUSTOM is the custom directory name or the project name if unset. Check the actual directory under the
test home before migration. Preserve the relative layout and skip logs, shader caches and lock files.
Machine-bound saves may fail. Verify loading in game.

## Problems

| Symptom | Likely cause |
|---|---|
| Black screen, or `SCRIPT ERROR ... not declared` | Plugin class missing: see above |
| `Pack version unsupported` | Wrong engine version |
| Starts, then quits at once | The game's own lock file, left by a killed process. Remove it in the test home only |
| Text shows as keys, or in the original language | A loose file was not added |
| Godot's project manager opens | Pack and executable names differ |
| `Not declared` for a stub class | It is absent from `.godot/global_script_class_cache.cfg`; the builder normally adds it |

Logs: `user://logs/godot.log`, or start the binary inside the app from a terminal.

## Godot 3 and C#

`godot_pck.py` reads and writes Godot 3 packs, but the builder is for Godot 4. Try the pack directly with the same
Godot 3 version: `Godot.app/Contents/MacOS/Godot --main-pack GAME.pck`. C# games need the .NET build of the same
version and their `data_*` folder. Both routes are untested here. Check launcher support for the exact version.
