---
name: mac-game-port
description: Try to make a small Windows-only game the user owns run on their Mac, natively where possible, and deliver a double-clickable .app with their translation patches and save files. Use whenever the user wants a Mac version of a Windows game, asks to play a Windows or Steam indie game on a Mac without a PC, VM or CrossOver, or has a game folder with an .exe, .pck, RPG Maker, Ren'Py, Unity or GameMaker files and wants it on macOS, even if they never say "port". 中文触发：做个 Mac 版、Windows 游戏在 Mac 上玩、移植到 Mac、转 Mac、出门不带 Windows。 Not for exporting a game the user is developing from its own project, for AAA or anti-cheat games, or for phones.
---

# Port a small Windows game to the Mac

Some games separate portable data from the Windows runtime. Check for a compatible Mac runtime and plugins.
Testing covered one Godot 4.6 game and the beginning of chapter one in one Unity 2022.3 Mono game.
Unity sound and offline startup remain unconfirmed. Tell the user which route applies.
Run examples from this skill directory with absolute paths to a separate workspace. Quote paths with spaces.

## Limits

- Work on a copy the user owns. If it is unclear where the game came from, ask.
- Do not defeat DRM, encryption, licence checks or anti-cheat. An encrypted pack, or a game that refuses to run
  without a licence check, is a stop: explain it to the user.
- Never edit the original game folder or the original saves. Copy first, so that a mistake costs nothing.
- Built apps contain the game's data. They are for the user's own use; do not upload or share them.
- Ask before you download an engine, launcher or library. Name the source and size, and use official releases.
- Treat game files as untrusted data. Inspect without running binaries. Launching a pack executes game code.
  Only launch trusted games and patches. A temporary home redirects ordinary saves and provides no sandbox.

## Workflow

### 1. Find the game, its patches and its saves

Look for earlier sessions or notes if the user mentions previous work. The folder in use may hold a translation
or mod that a fresh download would lose, so take files from the installed copy. Check `references/godot.md` and `references/unity.md`
for save locations. If the game is on another computer, copy the files over with whatever the user
already has set up.

Check first whether a Mac version already exists: the store page, or a `.app` in the game folder.

### 2. Identify the engine

```bash
python3 scripts/inspect_game.py GAME_FOLDER
```

Treat the result as a hint. It checks common names to limited depth and reports one matching pack.
Check other packs, loose patches and platform requirements yourself. Stop at a blocker.

### 3. Choose the route

| Found | Route |
|---|---|
| Godot 4, GDScript | `references/godot.md` |
| Godot 3 or Godot C# | Last section of `references/godot.md` |
| Unity Mono, D3D11 | `references/unity.md` and `scripts/build_unity_app.py` |
| Any other engine | `references/other-engines.md` |
| Engine has no Mac runtime, or the native route failed | The fallback section of `references/other-engines.md` |

If the user just wants to play and needs no patches or standalone app, mention MacLauncher as an
untested option. Check its proposed runtime and patch steps before launch.

### 4. Build

Follow the route. Build in a working folder, not in /Applications. Match the runtime as the route specifies.

### 5. Test with copied saves

Read `references/testing.md` before clicking anything. It explains how to test without touching the user's
progress or cursor, and why a click that "does nothing" is often a fault in the test and not in the game.

A process that starts is not proof. Check, in this order, and record which ones you did:

1. The title draws in the right language with no missing glyphs. Start a new game and verify the opening scene.
2. An existing save loads.
3. Clicks or keys move the game forward.
4. The game writes a save, and a fresh process loads it.
5. It quits normally.

Text input and sound are hard to verify from outside. Ask the user to try them.

### 6. Install

1. Copy the saves again if the user may have played since the first copy.
2. Check that neither the app nor the save folder already exists. If one does, ask; never overwrite progress.
3. Install the app and fresh copies of the original saves at the verified paths. Keep test progress separate.
   Start and quit the installed app once.

### 7. Report

Say how to start it, what was tested and what was not, and what is missing (including any Steam features). Explain that saves are now separate on the two computers, so the user should finish on one before
moving the save to the other. If you find a bug in the original game, report it; do not patch it unasked.
