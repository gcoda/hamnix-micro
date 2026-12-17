#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Build and run tests/imxrt/flexnor_main.ad: the Teensy 4.1's flash region
# driver (soc/imxrt1062/progflash.ad, soc/imxrt1062/flexnor.c) against the
# model of FlexSPI1 and the flash chip, in QEMU mps2-an500.  flexnor.c is
# compiled as for the board but without FLEXNOR_RAM, so its register
# accesses go to the model (and with a short bound on the status reads: the
# test also tries a chip that never becomes idle).  Then the C-and-Adder
# link rule (tests/check_c_link.sh) on the objects.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
B=build/imxrt/flexnor; mkdir -p $B
CPU="--target=thumbv7em-none-eabihf -mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard -mthumb"
for o in startup aeabi cpu romfs; do [ -f build/$o.o ] || { echo "FAIL: build/$o.o missing (run make first)"; exit 1; }; done
bash scripts/mkroot.sh $B/root mps2_an500 soc/imxrt/reg.ad=tests/imxrt/models/reg.ad soc/imxrt/delay.ad=tests/imxrt/models/delay.ad || exit 1
(cd $B/root && "$AC" --backend=llvm --target=thumbv7em-none-eabihf tests/imxrt/flexnor_main.ad "$(pwd)/../flexnor.ll") > $B/compile.log 2>&1 || { cat $B/compile.log; exit 1; }
clang $CPU -O2 -ffreestanding -fno-pic -ffunction-sections -fdata-sections -Wno-override-module -c $B/flexnor.ll -o $B/flexnor_main.o || exit 1
clang $CPU -O2 -std=c11 -ffreestanding -nostdlibinc -fno-pic -ffunction-sections -fdata-sections -Wall -Wextra -Werror -isystem lib/cshim/include -fno-builtin -fno-jump-tables -DFLEXNOR_POLLS=3000u -c soc/imxrt1062/flexnor.c -o $B/flexnor_c.o || exit 1
bash tests/check_c_link.sh $B/flexnor.ll $B/flexnor_main.o build/startup.o build/aeabi.o build/cpu.o -- $B/flexnor_c.o && echo "ok: C and Adder meet only through extern \"C\" (tests/check_c_link.sh)" || { echo "FAIL: the C-and-Adder link rule"; exit 1; }
ld.lld -T boards/mps2_an500/link.ld --gc-sections -nostdlib -static -o $B/flexnor.elf build/startup.o build/aeabi.o build/cpu.o build/romfs.o $B/flexnor_main.o $B/flexnor_c.o || exit 1
setpriv --pdeathsig TERM timeout 120 qemu-system-arm -M mps2-an500 -nographic -monitor none -serial stdio -no-reboot -kernel $B/flexnor.elf </dev/null > $B/flexnor.out 2>&1
tr -d '\r' < $B/flexnor.out > $B/flexnor.txt
cat $B/flexnor.txt
want="$(grep -cE '^ +check\(' tests/imxrt/flexnor_main.ad)"
npass="$(grep -c '^PASS ' $B/flexnor.txt)"; nfail="$(grep -c '^FAIL ' $B/flexnor.txt)"
st="$(sed -n 's/^\[hmicro\] exit status \([0-9]*\)$/\1/p' $B/flexnor.txt | tail -1)"
rc=0
[ "$nfail" = 0 ] && echo "ok: no FAIL lines" || { echo "FAIL: $nfail checks failed"; rc=1; }
[ "$npass" = "$want" ] && echo "ok: $npass PASS lines, all $want checks ran" || { echo "FAIL: $npass PASS lines, $want checks in the source"; rc=1; }
[ "$st" = 0 ] && echo "ok: exit status 0" || { echo "FAIL: exit status ${st:-none}"; rc=1; }
exit $rc
