# Windows games on Apple Silicon — other engines

**We have not tested any of these routes.** Treat the linked instructions as starting points. Compatibility with any particular game is unverified.

## Contents

- [Before launch](#before-launch)
- [RPG Maker MV and MZ](#rpg-maker-mv-and-mz) · [XP, VX and VX Ace](#xp-vx-and-vx-ace) · [2000 and 2003](#2000-and-2003)
- [Ren'Py](#renpy) · [GameMaker](#gamemaker) · [Unity](#unity)
- [NW.js, Electron and HTML5](#nwjs-electron-and-html5) · [LÖVE](#löve) · [XNA and FNA](#xna-and-fna)
- [KiriKiri](#kirikiri) · [WOLF RPG](#wolf-rpg)
- [Fallback ladder](#fallback-ladder) · [Verification gaps](#verification-gaps)

## Before launch

1. Work only with a legally obtained game the user owns. Reject pirated copies. Keep game files private and never redistribute them.
2. Preserve DRM, encryption, anti-cheat and store checks. Skip any route that would circumvent them, including automatic launcher patches. **If a licence check fails on the Mac, stop and tell the user.** Do not try another runtime.
3. Prefer a publisher-supplied Mac build. Otherwise back up saves, pause conflicting cloud sync and test a separate writable copy. Keep the original directory layout. All file names below are relative to a game or runtime.
4. Prefer arm64 or Universal runtimes. Check the CPU architecture of the runtime and every native plugin. [Apple](https://support.apple.com/en-us/102527) lists Rosetta through macOS 27. From macOS 28 it covers only certain older, unmaintained games that rely on Intel frameworks. Treat Intel launcher eligibility as unverified.
5. Record the detected engine, evidence, exact runtime and first error. Match filename case on case-sensitive volumes. Test input, audio, a movie, a scene change and a new save. Locate the changed save, quit fully and reload before migrating existing saves.

Use the [ladder](#fallback-ladder) for technical failures only. Some recipes below already use its first step. Skip duplicate attempts.

## RPG Maker MV and MZ

- Follow `package.json` → `main` to the HTML entry, often `www/index.html` or `index.html`. Beside it, look for `js/rpg_core.js` (MV) or `js/rmmz_core.js` (MZ). [Detection and saves](https://github.com/procrastinine/maclauncher/blob/master/docs/game-types/RPGMAKER_MV_MZ.md)
- Keep the shipped core scripts, plugins and data together. Run the folder containing the manifest with [Mac NW.js](#nwjs-electron-and-html5). If the manifest points into `www`, pass its parent. Match the shipped NW.js version independently of the RPG Maker version.
- Check for MV `.rpgsave` or MZ `.rmmzsave` files after saving. If a plugin requires a Windows DLL, an unavailable Greenworks build or an unsupported movie codec, try the next compatible host or Wine. Keep Steam integration intact.

## XP, VX and VX Ace

- Read `Scripts=` in the Game section of `Game.ini`. Match `Scripts.rxdata` to XP, `Scripts.rvdata` to VX and `Scripts.rvdata2` to VX Ace. [Detection code](https://github.com/vetleledaal/game-engine-finder/blob/main/find_engine.py)
- Use [mkxp-z for Apple Silicon](https://github.com/mkxp-z/mkxp-z). Set `MKXPZ_FOLDER_SELECT=1` when starting the player and select the folder containing `Game.ini`, or set `gameFolder` in its `mkxp.json`.
- Start with `rgssVersion` 0 for detection. If it guesses wrong, select 1 for XP, 2 for VX or 3 for VX Ace. Point `RTP` at the matching legally available runtime package if stock assets are missing. [Configuration and path rules](https://github.com/mkxp-z/mkxp-z/blob/dev/mkxp.json)
- Check the first Ruby error. If a required Win32 API call or custom DLL lacks a working implementation, use the original Windows runtime via Wine. [Compatibility background](https://github.com/mkxp-z/mkxp-z/wiki)

## 2000 and 2003

- Look for [`RPG_RT.ldb` and `RPG_RT.lmt`](https://github.com/EasyRPG/Player/issues/2760) beside `RPG_RT.exe`. Keep the map files and `RPG_RT.ini` together.
- Use [EasyRPG Player](https://easyrpg.org/player/downloads/). The listed Mac bundle is Intel 64-bit. Check Rosetta availability first. Run the player with `--project-path` set to the game folder and `--save-path` to a separate writable folder.
- Let it detect the engine and encoding. Override `--engine` only for a known release. For garbled text, check the original Windows code page before setting `--encoding`. Supply the matching 2000 or 2003 assets with `--rtp-path`. [Player manual](https://easyrpg.org/player/manual/)
- If a required binary patch or plugin changes event behavior beyond Player support, move to Wine.

## Ren'Py

- Find `renpy` beside `game` with [`.rpyc` scripts or `.rpa` archives](https://www.renpy.org/doc/html/build.html). Preserve compiled scripts and archives. Check the shipped engine's [version declarations](https://github.com/vetleledaal/game-engine-finder/blob/main/find_engine.py) in `renpy/__init__.py`.
- Match the Mac SDK release as closely as possible. Keep [7.x on Python 2 and 8.x on Python 3](https://www.renpy.org/doc/html/implementation/two_and_three.html). Run the SDK's `renpy.sh` with the parent of `game` as its first argument and `run` as its second. [SDK command line](https://www.renpy.org/doc/html/cli.html)
- Check [`config.savedir`](https://renpy.org/doc/html/config.html#var-config.savedir) for saves. If the matching SDK still rejects compiled scripts or requires a Windows Python extension, use the shipped runtime under Wine.

## GameMaker

- Look for `data.win`. Confirm a Studio `FORM` container with `GEN8` and `STRG` in the [MacLauncher inspector](https://github.com/procrastinine/maclauncher/blob/master/docs/game-types/GAMEMAKER.md). Import the full folder to retain audio groups and extensions.
- For Studio VM games, match the bytecode generation. Select Butterscotch for supported WAD 8–17 games or a compatible official Mac runner. Treat a placeholder `GEN8` version as inconclusive. For confirmed Classic 8.0/8.1 executables, select OpenGMK.
- If `CODE` is missing or empty, check for a native YYC build. Send Windows YYC games, unsupported bytecode and games requiring Windows extensions to Wine. Route browser exports to [HTML5](#nwjs-electron-and-html5).

## Unity

- Look for a matching `*_Data` folder and `UnityPlayer.dll`. [Unity's build layout](https://docs.unity3d.com/2018.4/Documentation/Manual/WindowsPlayerIL2CPPBuildProducedFiles.html) identifies `GameAssembly.dll` as native IL2CPP code. Use Wine for that Windows build.
- For a Mono candidate, inspect managed game assemblies under `*_Data/Managed`. Confirm the backend and read the full editor version from asset headers with [MacLauncher](https://github.com/procrastinine/maclauncher/blob/master/docs/game-types/UNITY.md).
- Select Unity Mono and the **exact** Mac player version including the patch suffix. Let the launcher prepare the app. Check for Metal or OpenGL shader data and matching Mac plugins before testing a rendered scene.
- Move to Wine if the player is unavailable, shaders are Direct3D-only, or required native imports or Windows desktop APIs are missing.

## NW.js, Electron and HTML5

- **NW.js** — Look for `package.json` with an HTML `main` and a bundled NW.js runtime. Pass the manifest folder as one argument to [`nwjs.app/Contents/MacOS/nwjs`](https://docs.nwjs.io/For%20Users/Getting%20Started/). Match the original runtime release when known.
- **Electron** — Find [`resources/app` or `resources/app.asar`](https://www.electronjs.org/docs/latest/tutorial/application-distribution) with a JavaScript entry point. Preserve companion files. Import the whole release in MacLauncher and select the matching separate Electron version to run the game's own app. [Host selection](https://github.com/procrastinine/maclauncher/blob/master/docs/runtimes/WEB_RUNTIMES.md)
- **Plain HTML5** — For a self-contained `index.html` with scripts and assets, import the entry page as Web and use the bundled Electron host. Test browser storage across restarts. If the game calls Node or shell APIs, identify the original host before retrying. [Web backends](https://github.com/procrastinine/maclauncher/blob/master/docs/runtimes/WEB_RUNTIMES.md)
- Match [native Node modules](https://www.electronjs.org/docs/latest/tutorial/using-native-node-modules) to the host ABI and CPU. Check [Greenworks](https://github.com/greenheartgames/greenworks) and Steam libraries together. Check [NW.js codec support](https://docs.nwjs.io/For%20Developers/Enable%20Proprietary%20Codecs/) for blank movies. Use Wine if a required module or codec has no compatible Mac build.

## LÖVE

- Look for a [`.love` package](https://love2d.org/wiki/Game_Distribution) or a folder with `main.lua` at its root. Read [`conf.lua`](https://www.love2d.org/wiki/conf.lua) for `t.version` and the save identity `t.identity`.
- Open the package with the matching Mac LÖVE release or pass the folder to [`love.app/Contents/MacOS/love`](https://love2d.org/wiki/Getting_Started). Preserve the save identity and check Lua module filename case.
- If only a fused Windows executable is present, try the launcher's LÖVE detector. Fused import support is unverified. Use Wine if detection fails or Lua loads a required Windows DLL.

## XNA and FNA

- Inspect the managed executable's assembly references for `Microsoft.Xna.Framework` 4.x or FNA. Confirm the executable actually references the library. A loose `FNA.dll` alone is weak evidence.
- Import the executable with its content folder. In [MacLauncher's FNA module](https://github.com/procrastinine/maclauncher/blob/master/docs/game-types/FNA.md), review framework, FNA version, CPU requirements and native imports. Choose the compatible FNA/.NET host and test graphics, audio and input.
- Skip this route for earlier XNA generations, mandatory 32-bit code or unresolved Windows P/Invoke calls. Use Wine with the game's original prerequisites.

## KiriKiri

- Find a root `startup.tjs` or a readable `.xp3` containing that entry. An asset archive alone is insufficient. Check `Initialize.tjs` for KAG and TJS versions.
- Import only loose or clearly unprotected KAG3/TJS2 games and select [KiriKiri SDL2](https://github.com/procrastinine/maclauncher/blob/master/docs/game-types/KIRIKIRI.md). Test text encoding, scenario transitions and movies.
- Stop for encrypted archives or a failed licence check. For unprotected KAG2/TJS1 or mandatory Windows plugins, try the intact Windows release in Wine.

## WOLF RPG

- Identify `Game.exe` with `Data.wolf`, `Data/BasicData.wolf` or loose `Data/BasicData/Game.dat`. Skip archive conversion. Stop for encrypted archives. For unencrypted packed games, try the original Windows release in Wine.
- For loose data, import the folder and select [Browser Woditor](https://github.com/procrastinine/maclauncher/blob/master/docs/game-types/WOLFRPG.md). This is a WebAssembly route. Let the launcher prepare and serve the files locally.
- Check the selected runtime's format support. Test saves and MP4 playback. Switch to Wine if the game needs unsupported Pro APIs, Windows functions, DLLs or video playback.

## Fallback ladder

1. **[MacLauncher](https://github.com/procrastinine/maclauncher)** — Drag in the copied executable or game folder. Confirm the [detected module](https://github.com/procrastinine/maclauncher/blob/master/docs/development/MODULES.md), CPU and version. Choose the engine backend above. Review automatic preparation before launch. Skip any unsafe or unsupported route.
2. **[RPG-Maker-MacOS-Launcher](https://github.com/m5kro/RPG-Maker-MacOS-Launcher)** — For RPG Maker only, use [Select Game Folder](https://github.com/m5kro/RPG-Maker-MacOS-Launcher/blob/main/main.py) on a loose deployment. Expect NW.js, a custom mkxp-z or EasyRPG. Skip self-contained packages such as `game_en.exe` because the launcher unpacks them automatically.
3. **Wine-based tools** — Use a clean per-game bottle in [CrossOver](https://support.codeweavers.com/en_US/crossover-mac-user-guide) or a [MacLauncher Windows backend](https://github.com/procrastinine/maclauncher/blob/master/docs/development/MODULES.md). Install the authorised store client or game in that bottle. For a standalone folder, use Run Command on the original executable. Keep saves separate and repeat the launch checks.
4. If the intact Windows build still fails, report the runtime versions, first reproducible error and save status. Remove personal paths from logs.

## Verification gaps

- **Unverified** — Launch, performance and full playthrough on Apple Silicon for every route.
- **Unverified** — Exact runtime matches where the game omits version metadata, including fused LÖVE imports.
- **Unverified** — Per-game DLL, Steam integration, shader and movie compatibility.
- **Unverified** — Save locations, migration and cloud sync for each title and host.
- **Unverified** — Rosetta eligibility of individual Intel players and launchers from macOS 28.
