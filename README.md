# mac-game-port

Use Claude Code or Codex to try small Windows-only games **you own** on a Mac.

[中文说明](#中文说明)

The skill identifies likely engines and guides the agent through building a Mac app, keeping translation
patches and testing copied saves. Success depends on the game, plugins and available runtimes.

## What works

| Engine | Status |
|---|---|
| Godot 4 (GDScript) | One 4.6.0 game on 4.6.2, Apple M2. Signed app built. Chinese text and save/reload verified with the test pack. |
| Unity Mono | One 2022.3.22f1 game on M2 through the start of chapter one. Copied save loaded, progress saved and opening video seen. One small 2022.3.47f1 game with picture, input and saving confirmed, and normal sound reported by its player. Neither was played to the end and offline startup is unconfirmed. |
| RPG Maker, Ren'Py, GameMaker, NW.js and others | Written guidance with sources, **not tested by this project** |
| Encrypted packs, games that need a licence check or anti-cheat | Not supported, on purpose |

The Godot offline Steam stub provides neither achievements nor cloud sync.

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

For [Unity Mono](skills/mac-game-port/references/unity.md), use the exact Mac Mono component,
a compatible Mac Unity game you own for class libraries and matching native plugins.
The builder translates D3D11 shaders to Metal and signs an arm64 app. See the guide for
dependencies and the pinned HLSLcc fetch. The tested app also had a manual display menu fix.

## The scripts on their own

```bash
cd mac-game-port/skills/mac-game-port
python3 scripts/inspect_game.py GAME_FOLDER
python3 scripts/godot_pck.py list GAME.pck
python3 scripts/build_godot_app.py --game GAME.pck --name "Game Name" --out build
python3 scripts/build_unity_app.py --help
```

Run `python3 -m unittest discover tests` from the repository root. Unity asset tests need UnityPy and lz4. Set `DXBC2MSL` and `DXBC_SAMPLE` to a built translator and valid DXBC file to test output failures.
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
- **Unity Mono**：在 M2 上实测一款 2022.3.22f1 游戏，到第一章开头。已读入存档副本、推进剧情、存档并看到开场视频画面。另一款 2022.3.47f1 小游戏的画面、操作和存档均已确认，声音由玩家反馈正常。两款都没有通关，离线启动尚未确认。
  [构建指南](skills/mac-game-port/references/unity.md)介绍如何准备完全匹配的 Mac Mono 组件、自有 Mac 游戏中的类库和原生插件。脚本把 D3D11 着色器转成 Metal，并为 arm64 App 签名。实测版本还单独修复了分辨率菜单。
- **RPG Maker、Ren'Py、GameMaker 等**：只有附来源的操作指南，**本项目没有实测**。
- **不支持**：加密的游戏包、必须通过正版验证或带反作弊的游戏。
- Godot 使用离线 Steam 替代脚本时没有成就和云存档。

安装方法见上面的 [Install](#install)。装好后直接说「帮我把这个游戏做成 Mac 版」就行。

请只用于自己拥有的游戏，也不要分享做好的 App，因为里面有游戏数据。如果只是想玩，不需要汉化或独立 App，可以先试试
[MacLauncher](https://github.com/procrastinine/maclauncher)，它支持的引擎更多。
