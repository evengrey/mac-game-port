# Unity Mono on Apple Silicon

One Unity 2022.3.22f1 game reached the beginning of chapter one on an M2.
Title text, loading a copied save, advancing, writing a save, opening video frames
and quitting were observed. Sound, offline startup and later scenes remain unverified.
That app also had a display menu fix. The builder preserves game assemblies.

## Choose the route

Run `python3 scripts/inspect_game.py GAME_FOLDER`. Expect one matching executable
and `*_Data`, UnityPlayer.dll, Managed/mscorlib.dll and Mono engine modules.
Check the store requirements and native imports yourself. Stop for anti-cheat,
encryption or a failed licence check. File names only catch common blockers.
GameAssembly.dll or il2cpp_data indicates native IL2CPP. Skip this builder.
It expects format 22 loose assets, a single D3D11 API and UnityFS bundles.
Packed player data, remote bundle catalogs and other layouts need separate review.

## Get matching inputs

Ask before downloads. Record the source, size and checksum of each component.

1. Get the exact release and revision from the Windows UnityPlayer.dll strings
   and compare the version with globalgamemanagers. Keep the full patch suffix.
   Use the [Unity archive](https://unity.com/releases/editor/archive) and its Mac
   Mono build support package. For this release the URL pattern was
   `https://download.unity3d.com/download_unity/REVISION/MacEditorTargetInstaller/UnitySetup-Mac-Mono-Support-for-Editor-VERSION.pkg`.
   Check the published digest and `pkgutil --check-signature PACKAGE`.
   Run `pkgutil --expand-full PACKAGE COMPONENT` into a fresh directory.
   Pass that directory or the unpacked Payload containing Variations.
2. Find another Mac Unity Mono app the user owns with the same class library
   profile. The component supplies engine modules. The donor supplies mscorlib,
   System, Mono.* and netstandard assemblies matching the Windows file names.
   The Mono runtime embeds an expected interface GUID next to its corlib error.
   Check that GUID in each mscorlib as UTF-16LE. A DLL module ID is a different value.
   Repeat `--donor` for gaps. First match wins. Check assembly references too.
3. Inventory Windows Plugins, P/Invoke names and exports. The builder omits that
   directory. Obtain arm64 libraries from the plugin vendors. For Steam use
   [Valve's SDK](https://partner.steamgames.com/doc/sdk) or a matching
   [Steamworks.NET](https://steamworks.github.io/) standalone release.
   The tested 2024.8.0 package carried a Valve-signed dylib inside steam_api.bundle.
   Check its signature before staging and use `nm -gU` to check required exports.
   For an import of steam_api64, use the target name libsteam_api64.dylib.
4. Use Apple's command line tools, Git and a Python environment with UnityPy
   1.25.4, lz4 4.4.5, pefile 2024.8.26 and CMake 4.5.1 on PATH.
   The builder fetches [Unity HLSLcc](https://github.com/Unity-Technologies/HLSLcc)
   at the revision in `scripts/unity_shaders/NOTICE`, patches a private copy and
   builds the translator. For offline builds add `--hlslcc LOCAL_GIT_CHECKOUT`.

## Build and inspect

Use absolute input paths. Choose a fresh output outside the input trees.

```bash
python3 scripts/build_unity_app.py --game "$GAME" --component "$COMPONENT" \
  --donor "$DONOR_APP" --name "Game" --bundle-id local.play.game --out "$OUT" \
  --plugin "$DYLIB" libsteam_api64.dylib --run-in-background --check-metal
codesign --verify --deep --strict "$OUT/Game.app"
```

Omit or repeat the plugin pair as needed. Background play is opt-in.
The builder copies the arm64 nondevelopment player, Mono configuration, default
resources and menu nib. It takes the icon from the executable, fills the player
plist, signs ad hoc and publishes only after verification. Keep the result private.

- BuildSettings.m_GraphicsAPIs changes from [2] to [16]. PlayerSettings controls
  runInBackground. Each edit requires an exact type tree round trip and one byte
  of difference. For a layout error inspect both objects with matching type trees.
- For loose assets, levels, unity_builtin_extra and nested bundle directories the
  converter reconstructs DXBC reflection, translates vertex and fragment programs
  and writes Metal blobs. Loose objects move to the end with updated table entries.
  Check the conversion counts. The test had 131 shaders and 4,881 variants.
  One geometry pass required fallback. Twelve compute shaders stayed unchanged.
  Check active effects and quality levels for required compute kernels or Burst jobs.
- `--check-metal` compiles generated source with the local Metal device. For pink
  materials inspect the failing pass, keywords and fallback. For broken fades
  compare texture and sampler slots separately. A texture at t0 may use s4. Test render target orientation.
- Local Addressables IDs need forward slashes. Each seven-integer entry points
  into extra data by byte offset. Clear the CRC in the UTF-16LE options for each
  local bundle, pad with spaces and refresh file sizes without moving records.
  Preserve hashes and dependencies. If loading fails check the actual file, case,
  byte length, dependency IDs and catalog offsets before investigating textures.
- For missing DLLs check architecture and target names. For missing entry points
  compare exported symbols. For a corlib error replace the donor and rebuild.

## Test with copied saves

Read [testing.md](testing.md). Start with an empty test home and a separate log.
Use company and product from app.info or PlayerSettings to find the usual roots
`%USERPROFILE%/AppData/LocalLow/Company/Product` and
`~/Library/Application Support/Company/Product`. Check legacy paths and custom
subfolders by observing a fresh write. Copy related global data and manual slots.
Confirm the correct page and quick/manual tab. A slot may need valid chapter data.

Steam can take focus during RestartAppIfNecessary. A paused player can look hung.
Return focus and check the PID, app path and log. Background play lets loading
continue while unfocused. Keep Steam checks intact. Use the authorized client.
A relaunch request alone says little about which process continued or cloud sync.
Stop if the game requires a licence check that fails.

Start a new game, watch the opening movie, then load a copied save. Verify input,
a changed slot and reload after a full quit. Check a tester's report against the log
and actual saves. In the tested game Wine's Media Foundation stalled on H.264 after
the menu. The original video played in the native player. For Sikarugir use its
own launcher to run Wine. Check which copy is running before attributing results.

## Optional repair of one managed method

Only with permission, on a stopped staging copy. For an empty resolution menu,
trace the exception to the consuming method and inspect IL with dnfile and dncil.
Check the raw mode list and the filtered list. A height cap plus a 16:9 predicate
can reject every mode on a 16:10 display and leave a seedless Aggregate empty.
Resolve the exact method token, map its RVA to the file and include the IL header.
Check both delegate-cache branches, stack types, jump targets and exception ranges.
If a five-byte Where call consumes an array and predicate and the next call accepts
the original array, a pop and four nops discard the predicate and preserve offsets.
Check layout at newly exposed sizes. Leave unrelated methods and store code alone.

Back up outside the app. Require the expected whole-file hash and original bytes.
Refuse signed assemblies, symlinks, repeats or changed inputs. Write a temporary
sibling, reread and disassemble it, compare every changed byte, then replace atomically.
Sign and verify again. Repeat the analysis after updates. Never reuse an old offset.
