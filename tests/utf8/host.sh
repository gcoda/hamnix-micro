#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# tests/utf8/host.sh -- lib/utf8.ad on the PC: tests/utf8/utf8host.ad
# compiled by the Adder compiler's LLVM lane for x86-64, with
# tests/phone/host/host_rt.c as its port (lines in, lines out).  Builds
# $B/utf8host.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
B="${B:-build/utf8host}"
CLANG="${CLANG:-clang}"
HOST_AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
mkdir -p "$B"
bash scripts/mkroot.sh "$B/root" mps2_an500 >/dev/null
( cd "$B/root" && "$HOST_AC" --backend=llvm -O2 tests/utf8/utf8host.ad "$(pwd)/../utf8host.ll" ) > "$B/compile.log" 2>&1 \
    || { echo "[utf8host] FAIL: compile ($B/compile.log)"; grep -v '^; ADDER' "$B/compile.log" | tail -15; exit 1; }
"$CLANG" -O2 -w "$B/utf8host.ll" tests/phone/host/host_rt.c -o "$B/utf8host" > "$B/link.log" 2>&1 \
    || { echo "[utf8host] FAIL: link ($B/link.log)"; tail -15 "$B/link.log"; exit 1; }
