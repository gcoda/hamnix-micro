#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# tests/time/tz_host.sh -- lib/tz.ad (time zones, the calendar) on the PC:
# tests/time/tz_host.ad compiled by the Adder compiler's LLVM lane for
# x86-64 and run; tests/time/tz_check.py compares what it prints with the
# C library.  Exit status 0 when every line agrees.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
B="${B:-build/tz-host}"
CLANG="${CLANG:-clang}"
HOST_AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
mkdir -p "$B"
bash scripts/mkroot.sh "$B/root" mps2_an500 >/dev/null
( cd "$B/root" && "$HOST_AC" --backend=llvm tests/time/tz_host.ad "$(pwd)/../tz.ll" ) > "$B/compile.log" 2>&1 \
    || { echo "[tz] FAIL: compile ($B/compile.log)"; tail -5 "$B/compile.log"; exit 1; }
"$CLANG" -O2 -w "$B/tz.ll" "$ADDER/scripts/adder_llvm_runtime.c" -o "$B/tz" > "$B/link.log" 2>&1 \
    || { echo "[tz] FAIL: link ($B/link.log)"; tail -5 "$B/link.log"; exit 1; }
"$B/tz" > "$B/tz.out" || { echo "[tz] FAIL: the program ended with status $?"; exit 1; }
python3 -I tests/time/tz_check.py "$B/tz.out"
