#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The uSDHC and SD card drivers against QEMU's uSDHC and SD card models
# (-M mcimx6ul-evk; see tests/imxrt/usdhc_qemu_main.ad).  Three runs:
#   sdsc   a 2 MiB card image   (QEMU: standard capacity, byte addresses)
#   sdhc   a 4 GiB sparse image (QEMU: high capacity, block addresses)
#   none   no card
#   swap   an 8 MiB card that the harness takes out when the test asks, then a
#          2 MiB card put in, then that changed for the first with nothing
#          between (QEMU's monitor: eject, blockdev-change-medium): the
#          driver's sd_alive, on which a card put in after boot rests
# After each run with a card, the image file is read here to check that the
# blocks the driver wrote landed at the right offsets.
# Prints "ok:" / "FAIL:" lines; exit status = number of failures.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
B=build/imxrt/a7; mkdir -p $B
fails=0
ok()  { echo "[usdhc] ok: $1"; }
bad() { echo "[usdhc] FAIL: $1"; fails=$((fails+1)); }
CPU="--target=thumbv7em-none-eabihf -mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard -mthumb"
bash scripts/mkroot.sh $B/root mps2_an500 soc/imxrt/delay.ad=tests/imxrt/qemu_a7/delay.ad || exit 1
(cd $B/root && "$AC" --backend=llvm --target=thumbv7em-none-eabihf tests/imxrt/usdhc_qemu_main.ad "$(pwd)/../t.ll") > $B/compile.log 2>&1 || { cat $B/compile.log; exit 1; }
clang $CPU -O2 -ffreestanding -fno-pic -ffunction-sections -fdata-sections -Wno-override-module -c $B/t.ll -o $B/t.o || exit 1
clang $CPU -ffreestanding -c arch/armv7m/aeabi.S -o $B/aeabi.o || exit 1
clang --target=armv7a-none-eabihf -mcpu=cortex-a7 -c tests/imxrt/qemu_a7/entry.S -o $B/entry.o || exit 1
ld.lld -T tests/imxrt/qemu_a7/link.ld --gc-sections -nostdlib -static -o $B/usdhc_test.elf $B/entry.o $B/aeabi.o $B/t.o || exit 1

mkimg() {  # mkimg <file> <bytes>
    python3 -I - "$1" "$2" <<'PY'
import sys
path, size = sys.argv[1], int(sys.argv[2])
blocks = size // 512
def blk(lba):
    return bytes(((lba * 31 + o * 7 + 1) & 255) for o in range(512))
with open(path, 'wb') as f:
    f.truncate(size)
    for lba in list(range(0, 4096)) + list(range(blocks - 64, blocks)):
        f.seek(lba * 512); f.write(blk(lba))
PY
}
verify_img() {  # verify_img <file>: blocks written by the test, and their neighbours
    python3 -I - "$1" <<'PY'
import sys
f = open(sys.argv[1], 'rb')
def blk(lba, x=0):
    return bytes((((lba * 31 + o * 7 + 1) & 255) ^ x) for o in range(512))
def at(lba):
    f.seek(lba * 512); return f.read(512)
bad = []
for lba in [2000] + list(range(3000, 3008)):
    if at(lba) != blk(lba, 0xA5): bad.append('%d not written' % lba)
for lba in (3500, 3501):
    if at(lba) != blk(lba, 0x5A): bad.append('%d not written' % lba)
for lba in (1999, 2001, 2999, 3008, 3499, 3502, 0, 4095):
    if at(lba) != blk(lba): bad.append('%d changed' % lba)
print('image: ' + ('; '.join(bad) if bad else 'the written blocks are at the right offsets, the neighbours untouched'))
sys.exit(1 if bad else 0)
PY
}
run() {  # run <name> [drive args]
    local log=$B/$1.log
    setpriv --pdeathsig TERM timeout 60 qemu-system-arm -M mcimx6ul-evk -m 128M -nographic -monitor none -serial stdio ${2:-} -kernel $B/usdhc_test.elf </dev/null >$log 2>$log.err &
    local pid=$! i=0
    while ! grep -q '\[usdhc-test\] done' $log 2>/dev/null; do
        i=$((i+1)); [ $i -gt 400 ] && break
        kill -0 $pid 2>/dev/null || break
        sleep 0.1
    done
    kill $pid 2>/dev/null; wait $pid 2>/dev/null
    tr -d '\r' < $log > $log.txt
    sed 's/^/    /' $log.txt
    local nf; nf="$(sed -n 's/^\[usdhc-test\] done \([0-9]*\)$/\1/p' $log.txt)"
    [ -n "$nf" ] || { bad "$1: the test did not finish"; return; }
    [ "$(grep -c '^FAIL ' $log.txt)" = 0 ] && [ "$nf" = 0 ] && ok "$1: $(grep -c '^PASS ' $log.txt) checks pass" || bad "$1: $nf checks fail"
}
mkimg $B/sdsc.img $((2*1024*1024))
run sdsc "-drive if=sd,index=0,format=raw,file=$B/sdsc.img"
grep -q 'INFO card v2=1 hc=0 ' $B/sdsc.log.txt && ok "sdsc: identified as a version 2 standard-capacity card" || bad "sdsc: not identified as v2 SDSC"
grep -q ' sectors=4096 ' $B/sdsc.log.txt && ok "sdsc: 4096 sectors from the CSD (version 1.0 layout)" || bad "sdsc: wrong capacity"
verify_img $B/sdsc.img && ok "sdsc: image file checked from the host" || bad "sdsc: image file"
mkimg $B/sdhc.img $((4*1024*1024*1024))
run sdhc "-drive if=sd,index=0,format=raw,file=$B/sdhc.img"
grep -q 'INFO card v2=1 hc=1 ' $B/sdhc.log.txt && ok "sdhc: identified as a high-capacity card" || bad "sdhc: not identified as SDHC"
grep -q ' sectors=8388608 ' $B/sdhc.log.txt && ok "sdhc: 8388608 sectors from the CSD (version 2.0 layout)" || bad "sdhc: wrong capacity"
verify_img $B/sdhc.img && ok "sdhc: image file checked from the host" || bad "sdhc: image file"
rm -f $B/sdhc.img
run none ""
grep -q 'INFO sd_init rc=10 (negated) at CMD41' $B/none.log.txt && ok "none: no card is reported as such (CMD55/ACMD41 time out)" || bad "none: unexpected result"
# the swap run: QEMU with its monitor on a socket, the card changed when the
# test's "hand:" lines ask for it
mkimg $B/swap8.img $((8*1024*1024))
mkimg $B/swap2.img $((2*1024*1024))
rm -f $B/qmp.sock
timeout 90 python3 -I - "$B" > $B/swap.log.txt 2> $B/swap.log.err <<'PY'
import json, os, socket, subprocess, sys, time
B = sys.argv[1]
sock = os.path.join(B, "qmp.sock")
q = subprocess.Popen(["setpriv", "--pdeathsig", "TERM", os.environ.get("QEMU_A7", "qemu-system-arm"), "-M", "mcimx6ul-evk", "-m", "128M", "-nographic", "-monitor", "none", "-serial", "stdio",
                      "-qmp", "unix:%s,server=on,wait=off" % sock, "-drive", "if=sd,index=0,id=card,format=raw,file=%s/swap8.img" % B,
                      "-kernel", "%s/usdhc_test.elf" % B], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
try:
    for i in range(100):
        if os.path.exists(sock):
            break
        time.sleep(0.05)
    m = socket.socket(socket.AF_UNIX); m.connect(sock); f = m.makefile("rw"); f.readline()
    def cmd(c, **a):
        f.write(json.dumps({"execute": c, "arguments": a}) + "\n"); f.flush()
        while True:
            r = json.loads(f.readline())
            if "return" in r or "error" in r:
                if "error" in r:
                    print("INFO monitor: %s -> %r" % (c, r["error"]))
                return r
    cmd("qmp_capabilities")
    while True:
        line = q.stdout.readline().decode("latin-1").replace("\r", "")
        if not line:
            break
        sys.stdout.write(line); sys.stdout.flush()
        if line.startswith("[usdhc-test] hand: pull"):
            cmd("eject", device="card", force=True)
        elif line.startswith("[usdhc-test] hand: insert"):
            cmd("blockdev-change-medium", device="card", filename="%s/swap2.img" % B, format="raw")
        elif line.startswith("[usdhc-test] hand: change"):
            cmd("blockdev-change-medium", device="card", filename="%s/swap8.img" % B, format="raw")
        elif line.startswith("[usdhc-test] done"):
            break
finally:
    q.kill(); q.wait()
PY
sed 's/^/    /' $B/swap.log.txt
nf="$(sed -n 's/^\[usdhc-test\] done \([0-9]*\)$/\1/p' $B/swap.log.txt)"
if [ -n "$nf" ] && [ "$nf" = 0 ] && [ "$(grep -c '^FAIL ' $B/swap.log.txt)" = 0 ] && ! grep -q '^INFO monitor' $B/swap.log.txt; then ok "swap: $(grep -c '^PASS ' $B/swap.log.txt) checks pass"; else bad "swap: the run did not finish or checks fail (${nf:-no end})"; fi
grep -q '^PASS change: it holds what was written to it' $B/swap.log.txt && ok "swap: a card pulled, another put in, the card changed between two looks: each noticed, nothing written to the wrong card" || bad "swap: not every step passed"
python3 -I - $B/swap2.img $B/swap8.img <<'PY' && ok "swap: image files checked from the host (block 2000 of each card is its own, block 2001 untouched)" || bad "swap: image files"
import sys
def blk(lba, x=0):
    return bytes((((lba * 31 + o * 7 + 1) & 255) ^ x) for o in range(512))
def at(p, lba):
    with open(p, "rb") as f:
        f.seek(lba * 512); return f.read(512)
two, eight = sys.argv[1], sys.argv[2]
ok = at(two, 2000) == blk(2000, 0x3C) and at(eight, 2000) == blk(2000, 0xA5) and at(two, 2001) == blk(2001) and at(eight, 2001) == blk(2001)
sys.exit(0 if ok else 1)
PY
echo "[usdhc] $fails failures"
exit $fails
