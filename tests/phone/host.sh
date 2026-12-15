#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# tests/phone/host.sh -- phoned's AT state machine and SMS codec on the PC:
# lib/phone compiled by the Adder compiler's LLVM lane for x86-64 with
# tests/phone/host/host_rt.c as the port (as tests/pycompat/host.sh does for
# the shell's engine).  Builds $B/phonehost.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
B="${B:-build/phonehost}"
CLANG="${CLANG:-clang}"
HOST_AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
mkdir -p "$B"
bash scripts/mkroot.sh "$B/root" mps2_an500 >/dev/null
( cd "$B/root" && "$HOST_AC" --backend=llvm -O2 tests/phone/host/phonehost.ad "$(pwd)/../phonehost.ll" ) > "$B/compile.log" 2>&1 \
    || { echo "[phonehost] FAIL: compile ($B/compile.log)"; grep -v '^; ADDER' "$B/compile.log" | tail -15; exit 1; }
"$CLANG" -O2 -w "$B/phonehost.ll" tests/phone/host/host_rt.c -o "$B/phonehost" > "$B/link.log" 2>&1 \
    || { echo "[phonehost] FAIL: link ($B/link.log)"; tail -15 "$B/link.log"; exit 1; }
