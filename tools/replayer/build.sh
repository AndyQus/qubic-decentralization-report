#!/bin/sh
# Builds the BPP-9000 replayer from qubic/core's own reference scorer.
#
# The core's headers are fetched at a pinned tag, not vendored. Its platform layer
# targets UEFI/MSVC, so four headers are copied with their includes pointed at
# platform_shim.h; nothing else in them changes. Proven bit-exact on 2026-11-18:
# test/data/gt_ant_production.csv chain 11 depth 0 -> 5966/0, and a live epoch-240
# solution (tick 91,912,670) -> 4332, the error the node logged. Re-proven for
# v1.317.1 (new network: 128 neurons, 2 neighbours, no start state) on 2026-12-16:
# chains 0 and 11, depths 0-3 -> 4248/4242/4242/4242 and 4256/4246/4218/4218, shift 0,
# and a live epoch-244 lineage of 36 nodes matched every logged error. Linked statically,
# so the binary runs on the python:slim runtime image whatever its glibc.
#
# v1.319.0 (epoch 246) dropped the neurons' LUTs and walks 50,000 mutations: that
# build uses fastwalk.h (checked by check_fastwalk.cpp and the golden values).
#
# Usage: sh build.sh [core-tag-or-full-commit]   (needs git and clang++ >= 18)
# CHECK=1 also builds and runs check_fastwalk (about a minute).
set -eu
TAG="${1:-a0d2f2590f5675101d4944df66b6b1a3a79227a3}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
C="$WORK/core"
git init -q "$C"
git -C "$C" fetch -q --depth 1 "${CORE_REPO:-https://github.com/qubic/core}" "$TAG"
git -C "$C" -c advice.detachedHead=false checkout -q FETCH_HEAD
{ echo "#pragma once"; grep -E "^static constexpr .* BPP9000_[A-Z_]+ = " "$C/src/public_settings.h" | grep -v HASH; } > "$WORK/bpp9000_settings_shim.h"
sed -e 's|#include <lib/platform_common/qintrin.h>|#include "platform_shim.h"|' \
    -e 's|#include "platform/memory.h"||' -e 's|#include "platform/assert.h"||' \
    "$C/src/kangaroo_twelve.h" > "$WORK/kangaroo_twelve.h"
cp "$C/src/mining/rating.h" "$C/test/score_common_reference.h" "$WORK/"
sed -e 's|#include "../src/mining/score_common.h"|#include "platform_shim.h"|' \
    -e 's|#include "../src/mining/rating.h"|#include "rating.h"|' \
    -e 's|#include "../src/mining/task_file.h"||' \
    -e 's|std::vector<unsigned char> poolVec;|PoolView poolVec;|' \
    "$C/test/score_bpp9000_reference.h" > "$WORK/score_bpp9000_reference.h"
cp "$HERE"/*.cpp "$HERE"/*.h "$WORK/"
DEFS=""
grep -q curLut "$WORK/score_bpp9000_reference.h" || DEFS="-DQDR_WIRING_ONLY=1"
# Two builds: AVX2 (~15 s per walk) and plain x86-64 (~22 s) for hosts without
# AVX2, where the first would die on an illegal instruction. qdr/colony.py picks
# by /proc/cpuinfo. Both reproduce the reference values above.
"${CXX:-clang++-18}" -std=c++20 -O3 -mavx -mavx2 $DEFS -static -I"$WORK" "$WORK/replay_bpp9000.cpp" -o "${OUT:-$HERE/replay}"
"${CXX:-clang++-18}" -std=c++20 -O3 -march=x86-64 $DEFS -static -I"$WORK" "$WORK/replay_bpp9000.cpp" -o "${OUT:-$HERE/replay}-portable"
if [ -n "${CHECK:-}" ] && [ -n "$DEFS" ]; then
  "${CXX:-clang++-18}" -std=c++20 -O3 -mavx -mavx2 $DEFS -static -I"$WORK" "$WORK/check_fastwalk.cpp" -o "$WORK/check"
  "$WORK/check"
fi
rm -rf "$WORK"
echo "built ${OUT:-$HERE/replay} from qubic/core $TAG"
