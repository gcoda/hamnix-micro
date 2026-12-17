#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The Teensy 4.1's USB device driver (soc/imxrt1062/usbdc.ad) as a whole
# system in QEMU: the Teensy's memory, kernel and programs (as
# tests/imxrt/t41mem.sh and kitsys.sh build them), the driver against the
# register model of the RT1062's USB1 controller and PHY
# (tests/imxrt/models/usb_model.ad), the bus a link on QEMU's second UART to
# a USB host written in Python (tests/imxrt/usbsys_renode.py).  That host
# speaks the monitor protocol of the Renode model the retired Feather's USB
# tests were written against (tag feather-legacy), so those tests, now in
# tests/usb/, drive the Teensy's driver with RENODE pointing at it:
#
#   usb      tests/usb/usb_test.py: enumeration, the console on the USB
#            line (long output, a pasted block, short packets), more
#            requests and a stall, suspend and resume, the port closed and
#            opened, echoing hosts, the cable pulled and plugged in, 9P and
#            the host tool on the USB line (tests/9p/mux_test.py)
#   usbfn    tests/usb/usb_fn_test.py: `usb set serial drive mtp net`,
#            mass storage, MTP, CDC-NCM with netd, 9P on a second ACM line,
#            `usb boot`, MTP onto the card (`mtp /sd`; usbfn has the card
#            $B/card.img at /sd), back to serial
#   net      tests/usb/net_test.py: netd, the TCP/IP stack, over CDC-NCM
#   net9p    tests/9p/net9p_usb.py: network mounts and cpu over TCP through CDC-NCM,
#            the frames relayed to passt (docs/9p.md, "Network mounts and cpu")
#   t41      tests/imxrt/usb_t41_test.py: what the Teensy's driver has of its
#            own: full speed forced, data toggles, the cache's maintenance,
#            bus resets in a transfer, stalls and their clearing, zero-length
#            packets, large and odd transfers, and what it costs
#
# USBSYS_ONLY="usb usbfn" runs only those.  Exit status: failed parts.
# EMULATOR ONLY: the model is the same reading of NXP's manual as the driver.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
T=build/teensy41
B=build/imxrt/usbsys; mkdir -p $B
fails=0
ok()  { echo "[usbsys] ok: $1"; }
bad() { echo "[usbsys] FAIL: $1"; fails=$((fails+1)); }
for f in $T/hmicro.elf $T/user/hamsh $T/user/usb $T/user/usbdisk $T/user/mtpd $T/user/netd build/startup.o; do [ -f $f ] || { echo "FAIL: $f missing (make; make BOARD=teensy41)"; exit 1; }; done
CPU="--target=thumbv7em-none-eabihf -mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard -mthumb"
T41_TAG=usbsys
# with PSRAM (7 MB of tests/imxrt/t41image.sh's stand-in), as the kit has
# it: `usb set serial drive mtp net` starts usbdisk (its 64 KiB RAM disk),
# mtpd and netd beside the 448 KiB shell, and what PCs send to /tmp is file
# data; on-chip alone that does not fit (the shell's next program is
# refused, mtpd's files run out of kernel heap)
T41_PSRAM_MB=7
T41_SWAPS="boards/mps2_an500/devices.ad=tests/imxrt/usbsys/devices.ad soc/imxrt/reg.ad=tests/imxrt/models/reg.ad drivers/usb/dc.ad=soc/imxrt1062/usbdc.ad soc/imxrt1062/dmamap.ad=tests/imxrt/usbsys/dmamap.ad"
T41_OBJS=""
T41_BOARD_EXTRA=tests/imxrt/usbsys/board_patch.py
# every program of the Teensy's /bin (usb_test.py counts them)
PROGS="$(cd $T/user && ls | grep -v '\.' | tr '\n' ' ')"
. tests/imxrt/t41image.sh
t41_image || exit 1
export RENODE="$(pwd)/tests/imxrt/usbsys_renode.py" T41USB_ELF="$(pwd)/$B/hmicro.elf" USB_NO_MUX="${USB_NO_MUX:-0}"
# The card at /sd for usbfn (`mtp /sd`, tests/usb/usb_fn_test.py): a FAT32
# image of 2 MB as the kit tests' (tests/imxrt/kitsys.sh), with a file made
# on the PC whose name is outside ASCII (mtools in a UTF-8 locale); the
# test saves the card as the device left it (CardSave) and reads it as a PC
# would (its long-name slots, mtools, fsck.fat)
rm -f $B/card.img && truncate -s 2M $B/card.img && mformat -i $B/card.img -F -c 1 -v USBSYS :: && mmd -i $B/card.img ::music || exit 1
printf 'made on the PC\n' > $B/card-pc.txt && LC_ALL=C.UTF-8 mcopy -i $B/card.img $B/card-pc.txt "::music/Café – Ünïcödé.txt" || exit 1
want() { [ -z "${USBSYS_ONLY:-}" ] || [[ " $USBSYS_ONLY " == *" $1 "* ]]; }
part() {  # part NAME SCRIPT: one of the tests, its log in $B/NAME.out
    local name="$1" script="$2"
    want "$name" || return 0
    local card=""; [ "$name" = usbfn ] && card="$(pwd)/$B/card.img"
    T41USB_CARD="$card" python3 -I "$script" $T $B/$name > $B/$name.out 2>&1; local rc=$?
    local n; n=$(grep -cE '^\[[a-z0-9]+\] ok: ' $B/$name.out)
    if [ $rc = 0 ]; then ok "$name: $(tail -1 $B/$name.out) ($n checks)"
    else bad "$name: status $rc (see $B/$name.out)"; grep -E '\] FAIL' $B/$name.out | head -12 | sed 's/^/    /'; fi
    grep -h "HmNrfUsbd: RULE" $B/$name/renode.log 2>/dev/null | sort | uniq -c | head -8 | sed 's/^/    /'
}
part usb tests/usb/usb_test.py
part usbfn tests/usb/usb_fn_test.py
part net tests/usb/net_test.py
part net9p tests/9p/net9p_usb.py
[ -f tests/imxrt/usb_t41_test.py ] && part t41 tests/imxrt/usb_t41_test.py
echo "[usbsys] $fails failed"
exit $fails
