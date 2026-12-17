#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Run hmfs's test image (tests/hmfs/hmtest_main.ad) in QEMU.
#   run.sh [BUILD_DIR [MACHINE]]      default: build mps2-an500
# Every check prints PASS or FAIL; the number of PASS lines must be the
# number of checks in the source.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
B="${1:-build}"; M="${2:-mps2-an500}"
setpriv --pdeathsig TERM timeout 1500 "${QEMU:-qemu-system-arm}" -M "$M" -nographic -monitor none -serial stdio -no-reboot -kernel $B/hmtest.elf </dev/null > $B/hmtest.out 2>&1
tr -d '\r' < $B/hmtest.out > $B/hmtest.txt
grep -v '^PASS ' $B/hmtest.txt
# test_basic and test_powercut run twice (the flash model, the card model)
src=tests/hmfs/hmtest_main.ad
twice="$(awk '/^def /{f=($2 ~ /^test_(basic|powercut)\(/)} f && /^ *check\(/{n++} END{print n+0}' $src)"
want=$(( $(grep -c '^ *check(' $src) + twice ))
npass="$(grep -c '^PASS ' $B/hmtest.txt)"; nfail="$(grep -c '^FAIL ' $B/hmtest.txt)"
st="$(sed -n 's/^\[hmicro\] exit status \([0-9]*\)$/\1/p' $B/hmtest.txt | tail -1)"
rc=0
[ "$nfail" = 0 ] && echo "ok: no FAIL lines" || { echo "FAIL: $nfail checks failed"; rc=1; }
[ "$npass" = "$want" ] && echo "ok: $npass PASS lines, all $want checks ran" || { echo "FAIL: $npass PASS lines, $want expected"; rc=1; }
[ "$st" = 0 ] && echo "ok: exit status 0" || { echo "FAIL: exit status ${st:-none}"; rc=1; }
exit $rc
