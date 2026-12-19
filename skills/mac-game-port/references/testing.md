# Testing a port

Use trusted game code and copied saves. A throwaway home redirects normal Godot saves. Absolute paths,
plugins and cloud clients may still reach real data. For other engines verify save isolation separately.
Tell the user a window will appear, ask them to leave it alone and keep their pointer still. Never warp it.

## Unity Mono

Use [the Unity guide](unity.md) for save roots and failure diagnosis. Create an empty test home.
Verify where a new slot lands before adding copied saves. Keep cloud sync separate.

```bash
open -n --env CFFIXED_USER_HOME="$TEST_HOME" "$APP" --args -logFile "$LOG" \
  -screen-fullscreen 0 -screen-width 1280 -screen-height 720
```

Use a new log for each launch. Match its Mono path to the intended app and check the PID and
executable path with `ps -p "$PID" -o command=`. Steam may take focus or request a relaunch.
Refocus the game before diagnosing a hang. Preserve store checks. Stop on a failed licence check.
Verify a new game through the first movie, then load an existing save and advance.
Save to a fresh slot, quit fully and reload. Check reports from independent testers against
the log, slot contents and timestamps. Record visible frames and audible sound separately.

## Godot 4 harness

Use a fresh private directory. Repeat the app build's engine, loose file, stub and extension options.
The test pack adds a script and uses a separate override.cfg. Test the finished app separately if authorized.

```bash
python3 scripts/build_godot_app.py --game GAME.pck --test-dir WORK/t
bash scripts/port_test.sh start WORK/t /Applications/Godot.app "SAVE_FOLDER"
bash scripts/port_test.sh send WORK/t shot
bash scripts/port_test.sh send WORK/t click 640 360 2
bash scripts/port_test.sh send WORK/t cursor 640 360 2
bash scripts/port_test.sh send WORK/t quit
```

- SAVE_FOLDER is a copy named after the game's directory under app_userdata. The harness refuses to merge.
  For custom saves, place the copy at the verified custom path under WORK/t/home first and omit SAVE_FOLDER.
- Start needs GUI access. In shells that reap background jobs, keep the start session open with
  `while kill -0 "$(cat WORK/t/pid)" 2>/dev/null; do sleep 1; done` and send from another session.
- Check WORK/t/run-*/log.txt for readiness and the viewport size. Wait for the scene to settle.
  Graphical actions print a capture path. Quit and stop request normal closure. Confirm process exit and
  lock removal before restarting. If the harness fails, close the verified test window normally.
- Compare the slot checksum before and after a visible change. A lock write alone proves nothing.
  Restart with the same directory and engine, omitting SAVE_FOLDER. Load the slot and verify the change.

## When a click does nothing

Use viewport coordinates. Scale from the capture if needed. The final number is seconds to wait after
release (default 1). The harness holds for 120 ms to give polling code time to see the press.

Try click first. Some games poll pointer position independently of injected events. In that case cursor
moves the window under the physical pointer. macOS may constrain the window. The harness skips the press
if the observed position misses by more than six viewport units. Check the log and try click or another
point inside the target. Check for animations, overlays and the input handler in the script listing.
