#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# tests/adderc/run.sh qemu|qemu-m4|t41 -- adderc, the compiler on the device
# (docs/onboard-compiler.md), in an emulator:
#   1. adderc built for this PC from the same source ($ADDER/scripts/adderc_host.sh,
#      this tree's run-time inside it, this board's name) compiles each
#      program of tests/adderc/progs; the card gets the sources, those programs
#      (NAME.h) and the same sources built the normal way by the Makefile
#      (NAME.l, from build/<board>/adct/)
#   2. at the shell of the board's image: each NAME.l and NAME.h runs; adderc in
#      /bin compiles NAME.ad on the device to /tmp/NAME, which runs and is
#      byte for byte NAME.h; every run prints tests/adderc/progs/NAME.expected
#   3. tools of user/hamnix (wc seq tr sort cat, cat with its import
#      lib/perror.ad) compiled on the device from their sources on the card;
#      each answers as its /bin build does, on the same lines
#   4. adderc's error messages name the file and the line
# On the Cortex-M4F (qemu-m4: single-precision FPU) adderc does float64 in
# software (--fp32), as the normal toolchain does with compiler-rt.
# t41: the Teensy 4.1's programs (build/teensy41/user, adderc among them in
# /bin, run in place, its tables in PSRAM) in a QEMU image with the Teensy's
# memory and 7 MB of PSRAM stand-in (tests/imxrt/t41image.sh).
# Exit status 0 when every check passed.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
KIND="${1:-qemu}"
FP=""
case "$KIND" in
qemu)    LB=build; BOARD=qemu-mps2; MACHINE=mps2-an500; ELF=build/hmicro.elf; O=build/adderc-test; CARD0=build/sd.img;;
qemu-m4) LB=build/qemu-m4; BOARD=qemu-m4; MACHINE=mps2-an386; ELF=build/qemu-m4/hmicro.elf; O=build/qemu-m4/adderc-test; CARD0=build/qemu-m4/sd.img; FP=--fp32;;
t41)     LB=build/teensy41; BOARD=teensy41; MACHINE=mps2-an500; O=build/imxrt/t41adderc; ELF=$O/hmicro.elf; CARD0=build/sd.img;;
*) echo "run.sh: qemu, qemu-m4 or t41"; exit 2;;
esac
TAG="[adderc $KIND]"
fails=0
ok()  { echo "$TAG ok: $1"; }
bad() { echo "$TAG FAIL: $1"; fails=$((fails+1)); }
mkdir -p $O
for f in $LB/user/adderc $CARD0; do [ -f $f ] || { bad "$f missing (make; make adct)"; exit 1; }; done
PROGS=""
for f in tests/adderc/progs/*.ad; do
    n=$(basename $f .ad)
    [ -f $LB/adct/$n ] || { bad "$LB/adct/$n missing (make adct)"; exit 1; }
    PROGS="$PROGS $n"
done
# arguments and adderc options of a program (the Makefile's HEAP_<name> is adderc's -H)
args() { case "$1" in adct_files) echo "one two";; esac; }
aopt() { case "$1" in adct_files) echo "-H 8192";; esac; }
# a tool's adderc options: what its Makefile variables say (sort grows: the
# Teensy's GROW_sort)
topt() { case "$1" in sort) echo "-g 262144";; esac; }

# 1. adderc for the PC, and the programs it writes
bash "$ADDER/scripts/adderc_host.sh" $O/host -- --board $BOARD $FP \
    --embed @adderc/user/rt/rt.ad=$(pwd)/user/rt/rt.ad --embed @adderc/kernel/rt.ad=$(pwd)/kernel/rt.ad > $O/host.log 2>&1 \
    || { bad "adderc does not build for the PC ($O/host.log)"; tail -5 $O/host.log; exit 1; }
for n in $PROGS; do
    $O/host/adderc $(aopt $n) tests/adderc/progs/$n.ad -o $O/$n.h > $O/$n.log 2>&1 \
        && ok "adderc (PC) compiles $n: $(stat -c %s $O/$n.h) bytes; the normal toolchain's $(stat -c %s $LB/adct/$n)" \
        || bad "adderc (PC) compiles $n ($(head -1 $O/$n.log))"
done

# the image (t41: the Teensy's memory, adderc among its /bin)
if [ $KIND = t41 ]; then
    B=$O; T=build/teensy41; AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
    CPU="--target=thumbv7em-none-eabihf -mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard -mthumb"
    T41_TAG="adderc t41"; T41_SWAPS=""; T41_OBJS=""; T41_PSRAM_MB=7
    PROGS_IMG="hamsh echo cat cmp wc ls rm seq tr sort adderc"
    PROGS_SAVE="$PROGS"; PROGS="$PROGS_IMG"
    . tests/imxrt/t41image.sh
    t41_image > $O/image.log 2>&1 || { bad "the Teensy-memory image ($O/image.log)"; tail -5 $O/image.log; exit 1; }
    PROGS="$PROGS_SAVE"
fi

# 2. the card and the session
cp $CARD0 $O/card.img && mmd -i $O/card.img ::adderc || { bad "card"; exit 1; }
for n in $PROGS; do
    mcopy -i $O/card.img tests/adderc/progs/$n.ad ::adderc/$n.ad && mcopy -i $O/card.img $LB/adct/$n ::adderc/$n.l \
        && { [ ! -f $O/$n.h ] || mcopy -i $O/card.img $O/$n.h ::adderc/$n.h; } || bad "card: $n"
done
# 4. tools of user/hamnix compiled on the device from their sources (with
# lib/perror.ad for cat), each run beside its /bin build on the same input
TOOLS="wc seq tr sort cat"
mmd -i $O/card.img ::adderc/src ::adderc/src/user ::adderc/src/user/hamnix ::adderc/src/lib || bad "card: src"
for n in $TOOLS; do mcopy -i $O/card.img user/hamnix/$n.ad ::adderc/src/user/hamnix/$n.ad || bad "card: $n.ad"; done
mcopy -i $O/card.img lib/perror.ad ::adderc/src/lib/perror.ad || bad "card: perror.ad"
toolruns() {  # the lines a tool is tried with: TOOL is replaced by its path
    case "$1" in
    wc)   echo "TOOL < /sd/adderc/adct_mem.ad"; echo "TOOL /sd/adderc/adct_flow.ad /sd/adderc/adct_mem.ad"; echo "echo one two three | TOOL -w";;
    seq)  echo "TOOL 5"; echo "TOOL 7 12"; echo "TOOL 9 3"; echo "TOOL";;
    tr)   echo "echo Hello World | TOOL a-z A-Z"; echo "echo mississippi | TOOL -s sp"; echo "echo hello there | TOOL -d el"; echo "echo abc | TOOL -c a _";;
    sort) echo "TOOL /sd/adderc/adct_flow.ad"; echo "TOOL -r /sd/adderc/adct_arith.ad"; echo "TOOL -n /sd/adderc/adct_mem.expected";;
    cat)  echo "TOOL /sd/adderc/adct_arith.expected /sd/adderc/adct_flow.expected"; echo "TOOL /sd/adderc/nothing-here"; echo "echo piped | TOOL";;
    esac
}
mcopy -i $O/card.img tests/adderc/progs/adct_mem.expected ::adderc/adct_mem.expected
mcopy -i $O/card.img tests/adderc/progs/adct_arith.expected ::adderc/adct_arith.expected
mcopy -i $O/card.img tests/adderc/progs/adct_flow.expected ::adderc/adct_flow.expected
S=$O/session.ses
{
    echo "!limit 300"
    for n in $PROGS; do
        echo "/sd/adderc/$n.l $(args $n)"
        echo "/sd/adderc/$n.h $(args $n)"
        echo "adderc $(aopt $n) /sd/adderc/$n.ad -o /tmp/$n"
        echo "/tmp/$n $(args $n)"
        echo "cmp /tmp/$n /sd/adderc/$n.h"
        echo "rm /tmp/$n"
    done
    echo "cd /sd/adderc/src"
    for n in $TOOLS; do
        echo "adderc $(topt $n) user/hamnix/$n.ad -o /tmp/$n"
        toolruns $n | while read -r l; do echo "${l//TOOL//bin/$n}"; echo "${l//TOOL//tmp/$n}"; done
        echo "rm /tmp/$n"
    done
    echo "cd /"
    # errors name the file and the line
    echo "echo 'def main(argc: int32, argv: Ptr[uint64]) -> int32:' > /tmp/bad.ad"
    echo "echo '    x: int32 = 1' >> /tmp/bad.ad"
    echo "echo '    return x +' >> /tmp/bad.ad"
    echo "adderc /tmp/bad.ad -o /tmp/bad"
    echo "echo 'def main(argc: int32, argv: Ptr[uint64]) -> int32:' > /tmp/bad2.ad"
    echo "echo '    return nosuch(argc)' >> /tmp/bad2.ad"
    echo "adderc /tmp/bad2.ad -o /tmp/bad2"
    echo "adderc -v /tmp/bad2"
} > $S
python3 -I tests/shell/diff/drive.py --qemu $ELF --machine $MACHINE --card $O/card.img $S $O/session.out
python3 -I tests/adderc/check.py $O/session.out "$TOOLS" $PROGS > $O/check.log 2>&1; rc=$?
sed "s/^/$TAG /" $O/check.log
[ $rc = 0 ] || fails=$((fails+1))
[ $fails = 0 ] && { echo "$TAG PASS"; exit 0; }
echo "$TAG $fails failure(s)"; exit 1
