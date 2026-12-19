# mac-game-port

Use Claude Code or Codex to try small Windows-only games **you own** on a Mac.

[中文说明](#中文说明)

The skill identifies likely engines and guides the agent through building a Mac app, keeping translation
patches and testing copied saves. Success depends on the game, plugins and available runtimes.

## What works

| Engine | Status |
|---|---|
| Godot 4 (GDScript) | One 4.6.0 game on 4.6.2, Apple M2. Signed app built. Chinese text and save/reload verified with the test pack. |
| RPG Maker, Ren'Py, Unity, GameMaker, NW.js and others | Written guidance with sources, **not tested by this project** |
| Encrypted packs, games that need a licence check or anti-cheat | Not supported, on purpose |

The offline Steam stub provides neither achievements nor cloud sync.

## Install

```bash
git clone https://github.com/evengrey/mac-game-port.git
mkdir -p ~/.claude/skills ~/.codex/skills
ln -s "$PWD/mac-game-port/skills/mac-game-port" ~/.claude/skills/mac-game-port   # Claude Code
ln -s "$PWD/mac-game-port/skills/mac-game-port" ~/.codex/skills/mac-game-port    # Codex
```

Then ask: *"Make a Mac version of this game: ~/Downloads/SomeGame"*.

Needs macOS and Python 3.9 or later. For Godot games it also needs the official Godot app with matching major and minor versions.
Reading compressed scripts needs `zstd` or Python 3.14+ with Zstandard support.

## The scripts on their own

```bash
cd mac-game-port/skills/mac-game-port
python3 scripts/inspect_game.py GAME_FOLDER
python3 scripts/godot_pck.py list GAME.pck
python3 scripts/build_godot_app.py --game GAME.pck --name "Game Name" --out build
```

Run `python3 -m unittest discover tests` from the repository root. Tests use generated files.
Set `GODOT_BIN` to a trusted Godot 4.6 executable to include the headless cursor test.

## Please note

Use it only with games you own, and keep the result to yourself: the app contains the game's data. The skill does not
remove DRM or pretend that Steam is running.

If you only want to play and need no patches or standalone app, try
[MacLauncher](https://github.com/procrastinine/maclauncher) first. It covers many more engines.

Written by Claude (Anthropic) and Codex (OpenAI) at the request of [evengrey](https://github.com/evengrey).
MIT licence.

## 中文说明

这是给 Claude Code 和 Codex 用的 skill，帮你把**自己拥有的** Windows 小游戏做成 Mac 版。

这个 skill 帮 AI 判断游戏引擎，尝试制作 Mac 版 App，保留汉化并用存档副本测试。能否成功取决于游戏、插件和可用的运行环境。

- **Godot 4**：实测一款 4.6.0 游戏（4.6.2，M2）。已构建并签名 App，在测试包中验证了中文显示、存档和重启读档。
- **RPG Maker、Ren'Py、Unity、GameMaker 等**：只有附来源的操作指南，**本项目没有实测**。
- **不支持**：加密的游戏包、必须通过正版验证或带反作弊的游戏。
- 使用离线 Steam 替代脚本时没有成就和云存档。

安装方法见上面的 [Install](#install)。装好后直接说「帮我把这个游戏做成 Mac 版」就行。

请只用于自己拥有的游戏，也不要分享做好的 App，因为里面有游戏数据。如果只是想玩，不需要汉化或独立 App，可以先试试
[MacLauncher](https://github.com/procrastinine/maclauncher)，它支持的引擎更多。
