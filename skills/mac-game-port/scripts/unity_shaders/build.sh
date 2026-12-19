#!/bin/bash
# Run inside a fresh work directory. Optionally supply a local Git checkout.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$PWD/HLSLcc"
COMMIT=3ea1fcd6bd0ac445bc078de0bf32f0950188577b
if [ -n "${1:-}" ]; then
    git clone --local --no-hardlinks --no-checkout -q "$1" "$SRC"
else
    git init -q "$SRC"
    git -C "$SRC" fetch -q --depth=1 https://github.com/Unity-Technologies/HLSLcc.git "$COMMIT"
fi
git -C "$SRC" checkout -q --detach "$COMMIT"
git -C "$SRC" apply "$HERE/hlslcc-unity-player.patch"
cmake -S "$SRC" -B "$SRC/build" -DHLSLCC_LIBRARY_SHARED=OFF -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 >/dev/null
cmake --build "$SRC/build" -j8 >/dev/null
c++ -std=c++14 -O2 -I"$SRC/include" -I"$SRC/src/internal_includes" -I"$SRC/src/cbstring" -I"$SRC/src" \
    "$HERE/dxbc2msl.cpp" "$SRC/build/libhlslcc.a" -o dxbc2msl
clang -fobjc-arc -O2 -Wno-deprecated-declarations "$HERE/mslcheck.m" -framework Foundation -framework Metal -o mslcheck

