#!/bin/bash
# Use a private test directory made by build_godot_app.py --test-dir.
#   port_test.sh start DIR [GODOT_APP] [SAVE_FOLDER]
#   port_test.sh send DIR shot|quit
#   port_test.sh send DIR click|cursor X Y [WAIT]
#   port_test.sh stop DIR
set -eu
unset CDPATH
umask 077
cmd=${1:?usage: port_test.sh start|send|stop DIR ...}
dir=$(cd -P -- "${2:?missing DIR}" && pwd)
fail() { echo "$*" >&2; exit 1; }
running() {
  [ -f "$dir/pid" ] || return 1
  pid=$(cat "$dir/pid")
  [[ $pid =~ ^[1-9][0-9]*$ ]] && kill -0 "$pid" 2>/dev/null
}
# Replace control files without truncating a linked file.
record() {
  tmp=$(mktemp "$dir/.control.XXXXXXXX")
  printf '%s\n' "$2" > "$tmp"
  mv -f "$tmp" "$1"
}

case $cmd in
start)
  app=${3:-/Applications/Godot.app}
  saves=${4:-}
  running && fail "already running"
  home="$dir/home"
  mkdir -p "$home"
  links=$(find "$home" -type l -print -quit)
  [ -z "$links" ] || fail "linked test home"
  if [ -n "$saves" ]; then
    saves=$(cd -P -- "$saves" && pwd)
    links=$(find "$saves" ! -type d ! -type f -print -quit)
    [ -z "$links" ] || fail "unexpected file in saves"
    to="$home/Library/Application Support/Godot/app_userdata/${saves##*/}"
    [[ "$to/" != "$saves/"* ]] || fail "recursive copy"
    mkdir -p "${to%/*}"
    mkdir "$to" || fail "use a fresh test directory or omit SAVE_FOLDER"
    cp -R "$saves/." "$to/"
  fi
  run=$(mktemp -d "$dir/run-XXXXXXXX")
  record "$dir/run" "${run##*/}"
  record "$run/n" 0
  HOME="$home" CFFIXED_USER_HOME="$home" PORT_TEST_DIR="$run" nohup "$app/Contents/MacOS/Godot" \
    --main-pack "$dir/test.pck" >"$run/log.txt" 2>&1 &
  pid=$!
  record "$dir/pid" "$pid"
  for _ in $(seq 50); do
    kill -0 "$pid" 2>/dev/null || break
    if grep -q "PORT_TESTER ready" "$run/log.txt"; then echo "ready, log: $run/log.txt"; exit 0; fi
    sleep 0.2
  done
  echo "the harness did not start; last log lines:"; tail -15 "$run/log.txt"; exit 1
  ;;
send|stop)
  shift 2
  [ "$cmd" != stop ] || set -- quit
  case ${1:-} in
    shot|quit) [ "$#" = 1 ] || fail "unexpected arguments" ;;
    click|cursor)
      [ "$#" = 3 ] || [ "$#" = 4 ] || fail "expected X Y [WAIT]"
      for v in "$2" "$3" "${4:-1}"; do
        [[ $v =~ ^[0-9]+([.][0-9]+)?$ ]] || fail "invalid number"
      done
      set -- "$1" "$2" "$3" "${4:-1}" ;;
    *) fail "unknown action" ;;
  esac
  run=$(cat "$dir/run")
  [[ $run =~ ^run-[a-zA-Z0-9]+$ && ! -L "$dir/$run" ]] || fail "invalid run"
  run="$dir/$run"
  n=$(cat "$run/n")
  [[ $n =~ ^[0-9]{1,8}$ ]] || fail "invalid counter"
  n=$((10#$n + 1))
  record "$run/n" "$n"
  record "$run/cmd" "$n $*"
  for _ in $(seq 150); do
    if [ -f "$run/$n.done" ]; then
      [ ! -f "$run/$n.error" ] || fail "$(cat "$run/$n.error")"
      if [ -f "$run/$n.png" ]; then echo "$run/$n.png"; fi
      exit 0
    fi
    sleep 0.2
  done
  echo "no answer; last log lines:"; tail -15 "$run/log.txt"; exit 1
  ;;
*)
  fail "unknown command: $cmd"
  ;;
esac
