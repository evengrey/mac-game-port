# Unity Mono on Apple Silicon

Two games ran on an M2. The first, on 2022.3.22f1, reached the beginning of chapter one.
Title text, loading a copied save, advancing, writing a save, opening video frames
and quitting were observed. Its sound, offline startup and later scenes remain unverified.
That app also had a display menu fix. The second, a small URP 2D game on 2022.3.47f1 with
FMOD, showed correct pictures, input and a save that survived a restart. Its player reported
normal sound, without an independent check. Its ending and offline startup remain unverified. The builder replaces assemblies by filename. Review engine and class library matches for collisions.

## Choose the route

Run `python3 scripts/inspect_game.py "$GAME"` in the skill directory. Set GAME to the directory directly containing the executable. Expect one matching executable
and `*_Data`, UnityPlayer.dll, Managed/mscorlib.dll and Mono engine modules.
Check the store requirements and native imports yourself. Stop for anti-cheat,
encryption or a failed licence check. File names only catch common blockers.
GameAssembly.dll or il2cpp_data indicates native IL2CPP. Skip this builder.
Use Unity 2022.3 final releases, format 22 loose files, D3D11 only and shader blob
version 202012090. The builder warns for patches other than .22f1 and .47f1 and refuses
other release lines. Shader assets must match the player version and format 22.
Use UnityFS with raw or LZ4 directories. The in-memory reader limits directory data
to 16 MiB, declared expanded blocks to 1 GiB per bundle and expanded segments
to 256 MiB per shader. Allow additional memory for four concurrent workers.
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
   Prefer a donor matching the exact release and profile. Compare AssemblyRef names,
   versions and public key tokens against the staged assemblies with a metadata
   reader. Repeat `--donor` for gaps. First filename match wins. Inspect for missing
   methods in stripped assemblies even when the GUID matches.
3. Inventory Windows Plugins, P/Invoke names and exports. The builder omits that
   directory. Obtain arm64 libraries from the plugin vendors. For Steam use
   [Valve's SDK](https://partner.steamgames.com/doc/sdk) or a matching
   [Steamworks.NET](https://steamworks.github.io/) standalone release.
   The 2024.8.0 package carries a Valve-signed dylib inside steam_api.bundle.
   Copy the dylib out of the bundle first: in place, the incomplete bundle makes
   strict verification fail although the file is intact. Then run
   `codesign --verify --strict --verbose=2 "$DYLIB"` on the copy before staging.
   If verification fails, obtain a verified replacement. Ad hoc app signing replaces
   signatures. Compare `nm -arch arm64 -gU "$DYLIB"` to required imports.
   For an import of steam_api64, use the target name libsteam_api64.dylib.
   For FMOD prefer the arm64 fmodstudio library of the same 2.xx line from
   [FMOD](https://www.fmod.com/download), which needs an account. System creation
   returns 20 (header mismatch) when FMODUnity.dll passes another line. In the second
   game a 2.03 library from an owned Mac game initialized without errors after both `ldc.i4 0x00020221`
   operands that feed System_Create became 0x00020300 in a private copy of the DLL.
   First compare every import to the exports and load all banks in no-sound mode.
   Struct layouts may differ between lines, so listen to music and effects afterwards.
4. Use Apple's command line tools, Git and a Python environment with UnityPy
   1.25.4, lz4 4.4.5, pefile 2024.8.26, dnfile 0.18.0 and CMake 4.5.1 on PATH.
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

Repeat the plugin pair for each required library. The builder checks arm64 and
lists omitted Plugins files and native DLLs left in Data. It checks static
P/Invoke library names in retained assemblies against staged filenames.
Missing matches warn because optional code paths may never call them.
Check dynamic loads, system libraries and exports separately. For Burst, verify
a managed fallback for every required job or obtain the exact game's arm64
Burst library. Stop if a required dependency is missing. Background play is opt-in.
Only the *_Data tree supplies game content. Check loose root mods separately.
The builder copies the arm64 nondevelopment player, Mono configuration, default
resources and menu nib. It takes the icon from the executable, fills the player
plist, signs ad hoc and publishes only after verification. Keep the result private.

- BuildSettings.m_GraphicsAPIs changes from [2] to [16]. PlayerSettings controls
  runInBackground. Each edit requires an exact type tree round trip and one byte
  of difference. For a layout error inspect both objects with matching type trees.
- For loose assets, levels, unity_builtin_extra and nested bundle directories the
  converter reconstructs DXBC reflection, translates vertex and fragment programs
  and writes Metal blobs. Loose objects move to the end with updated table entries.
  Scanning covers .assets, .bundle, .unity3d, level followed by digits and
  unity_builtin_extra. Inventory other filenames separately. An unsupported
  geometry, hull, domain or ray tracing stage removes its entire subshader.
  Inspect remaining passes and test the effect on the target device.
  Check the conversion counts. The test had 131 shaders and 4,881 variants.
  One geometry pass triggered subshader removal. Twelve compute shaders stayed unchanged.
  Check active effects and quality levels for required compute kernels or Burst jobs.
- `--check-metal` compiles generated source with the local Metal device. Check pipeline linkage and rendering separately. For pink
  materials inspect the failing pass, keywords and fallback. For broken fades
  compare texture and sampler slots separately. A texture at t0 may use s4. Test render target orientation.
- The builder normalizes backslashes in every internal ID. Review unrelated
  IDs for changes. Each supported AssetBundleProvider entry uses a byte offset
  into extra data. Use .bundle or .unity3d under the local runtime path.
  In StreamingAssets/aa/catalog.json the builder clears local CRCs and updates
  sizes in padded UTF-16LE records. Offsets, hashes and dependencies stay unchanged. If loading fails check the actual file, case,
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
