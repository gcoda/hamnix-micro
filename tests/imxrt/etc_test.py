#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""etc_test.py ETCSYS_BUILD_DIR TEENSY_BUILD_DIR

A flash /etc on the Teensy 4.1 (docs/flash.md, "The Teensy 4.1";
soc/imxrt1062/progflash.ad, soc/imxrt1062/flexnor.c): the flash file system
in the last 252 KB of the chip the system runs from, so that /etc/runlevel,
/etc/hamsh.rc and the keys in /etc/ssh last without a card.

Emulator only.  The image is the kit's system image with the flash region
driver over the model of FlexSPI1 and the chip (tests/imxrt/kitsys.sh with
KITSYS_FLASH=1; tests/imxrt/etcsys_patch.py); the chip's region is 252 KB
of the emulator's memory that this test loads and saves, as the chip keeps
its content from one start to the next.  mkflashfs is the Teensy's, run
from the card.  What an emulator cannot show is whether PJRC's loader
leaves that region alone when it writes a new image: docs/flash.md says how
to look at that on a board.

  1  a blank chip (all FF): the boot line says so and nothing is written;
     mkflashfs; mkdir /n/flash/etc.  The chip is saved
  -  the chip on the PC: tools/norfs.py finds a sound file system
  2  a new emulator with that chip: mounted at boot, /etc has the flash
     in front; `init default 4`, /etc/hamsh.rc, a key file in /etc/ssh: all
     written to the flash through /etc
  3  again (a restart; a new image changes nothing here either: the chip's
     region is not part of the image): the level is 4, the start-up script
     ran, the key file is what it was
  4  a chip that holds something else (an Arduino sketch's EEPROM data,
     say): reported, not mounted, not one byte changed by the boot or by a
     refused mkflashfs; mkflashfs -f takes it
  In every run the model's counters: no program or erase outside the
  region, none with interrupts on, no read of the chip while it was busy.

A busy host on purpose, as tests/imxrt/kitsys.sh takes them:
KITSYS_LATENESS=GAP:STALL stops each emulator for 1..STALL ms every 0..GAP
ms (tests/imxrt/lateness.py); KITSYS_LAG=MS waits 0..MS ms after each
command's answer before the next.  Every wait is for the guest's output
(read_until); the time limits only end a run that hangs.

Exit status 0 if every check passed."""
import json
import os
import random
import re
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import hm9p  # noqa: E402

K, T = sys.argv[1], sys.argv[2]
QEMU = os.environ.get("QEMU", "qemu-system-arm")
W = os.path.join(K, "etc")
CHIP, SIZE = 0x20100000, 0x3F000      # __flash_model_start: the region's 63 sectors
fails = 0
runs = []


def check(cond, msg):
    global fails
    print(("[etc] ok: " if cond else "[etc] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def out(o):
    return [l for l in o.split("\n") if l and "\x1b" not in l and not l.startswith("hamsh$ ") and not l.startswith("panel: ") and l != "0 0 0"]


class Run:
    def __init__(self, card, chip):
        self.sock = os.path.join(W, "qmp.sock")
        if os.path.exists(self.sock):
            os.unlink(self.sock)
        argv = ["setpriv", "--pdeathsig", "TERM", QEMU, "-M", "mps2-an500", "-nographic", "-monitor", "none", "-serial", "stdio", "-serial", "null", "-serial", "null",
                "-no-reboot", "-no-shutdown", "-icount", "shift=0,sleep=on", "-qmp", "unix:%s,server=on,wait=off" % self.sock,
                "-device", "loader,file=%s,addr=0x20200000" % card, "-device", "loader,file=%s,addr=0x%x" % (chip, CHIP),
                "-kernel", os.path.join(K, "hmicro.elf")]
        self.tr = hm9p.Transport.command(argv)
        runs.append(self.tr.proc)
        if os.environ.get("KITSYS_LATENESS"):
            gap, stall = os.environ["KITSYS_LATENESS"].split(":")
            runs.append(subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "lateness.py"), str(self.tr.proc.pid), gap, stall],
                                         stdout=subprocess.DEVNULL))
        self.boot = self.tr.read_until(b"hamsh$ ", 120).decode("latin-1")
        self.boot += self.tr.read_until(b"ed-readline-first", 60).decode("latin-1")
        self.boot = self.boot.replace("\r", "")

    def sh(self, cmd, timeout=120):
        self.tr.write(cmd.encode() + b"\r")
        self.tr.write(b"wc < /dev/null\r")
        o = self.tr.read_until(b"0 0 0", timeout).decode("latin-1").replace("\r", "")
        if os.environ.get("KITSYS_LAG"):
            time.sleep(random.uniform(0, int(os.environ["KITSYS_LAG"])) / 1000)
        return o

    def end(self, save):
        self.tr.write(b"halt\r")
        # the status line is the guest's last word: printed with interrupts
        # off after everything was written (kernel/exit.ad); the reset that
        # follows stops the emulator (-no-reboot -no-shutdown: the loader
        # does not load the chip again), so the chip is saved from here on
        # without a wait (a 0.3 s sleep of the host's until 2026-12-22)
        self.tr.read_until(b"[hmicro] exit status 0", 60)
        q = socket.socket(socket.AF_UNIX)
        q.connect(self.sock)
        f = q.makefile("rw")
        f.readline()

        def cmd(c, **a):
            f.write(json.dumps({"execute": c, "arguments": a}) + "\n")
            f.flush()
            while True:
                r = json.loads(f.readline())
                if "return" in r or "error" in r:
                    return r
        cmd("qmp_capabilities")
        r = cmd("pmemsave", val=CHIP, size=SIZE, filename=os.path.abspath(save))
        try:
            cmd("quit")
        except Exception:
            pass
        q.close()
        self.tr.proc.wait(timeout=20)
        return "return" in r


def counters(r):
    o = out(r.sh("cat /dev/model/nor"))
    w = o[-1].split() if o else []
    return dict(zip(w[0::2], (int(x) for x in w[1::2])))


def clean(c):
    return bool(c) and all(c.get(k, 1) == 0 for k in ("outside", "irq_on", "fetch", "bad", "refused", "failed"))


def main():
    os.makedirs(W, exist_ok=True)
    card = os.path.join(W, "card.img")
    if os.path.exists(card):
        os.unlink(card)
    c = subprocess.run("truncate -s 2M '%s' && mformat -i '%s' -F -c 1 -v ETC :: && mmd -i '%s' ::bin && mcopy -i '%s' '%s' ::bin/mkflashfs"
                       % (card, card, card, card, os.path.join(T, "user", "mkflashfs")), shell=True)
    check(c.returncode == 0, "a card with the Teensy's mkflashfs in /sd/bin (nothing else of the test is on the card)")
    blank, chip1, chip2, chip3 = (os.path.join(W, n) for n in ("blank.img", "chip-after-run1.img", "chip-after-run2.img", "chip-after-run3.img"))
    with open(blank, "wb") as f:
        f.write(b"\xff" * SIZE)

    print("[etc] --- run 1: a blank chip", flush=True)
    r = Run(card, blank)
    check(re.search(r"flash: program flash, the last 252 KB, 252 KB: not mounted \(.*\); nothing was written to it", r.boot) is not None,
          "boot: the flash device is the program flash's last 252 KB; it holds no file system; nothing was written")
    c0 = counters(r)
    o = out(r.sh("cat /dev/flashctl | head -3 ; ls /n/flash ; echo l-$status"))
    check(c0.get("programs") == 0 and c0.get("erases") == 0 and "l-0" not in o and any("258048 bytes, sectors of 4096, pages of 256" in l for l in o),
          "... not one program or erase command was sent; /dev/flashctl: 258048 bytes, sectors of 4096, pages of 256 (%r)" % o[:1])
    o = out(r.sh("mkflashfs ; echo mk-$status ; mkdir /n/flash/etc ; echo keep > /n/flash/note ; cat /n/flash/note ; ls /n/flash"))
    c1 = counters(r)
    check("mk-0" in o and o[-3:] == ["keep", "etc", "note"] and c1.get("programs", 0) > 0 and clean(c1),
          "mkflashfs makes the file system; a directory etc and a file on it; the chip was programmed, never outside the region, never with interrupts on, never read while busy (%r)" % (c1,))
    check(r.end(chip1), "halt; the chip's region saved from the emulator")
    m = subprocess.run([sys.executable, "-I", os.path.join(HERE, "..", "..", "tools", "norfs.py"), "check", chip1], capture_output=True, text=True)
    m2 = subprocess.run([sys.executable, "-I", os.path.join(HERE, "..", "..", "tools", "norfs.py"), "ls", chip1], capture_output=True, text=True)
    check(m.returncode == 0 and "etc" in m2.stdout and "note" in m2.stdout, "the chip on the PC (tools/norfs.py, which shares no code with the kernel): a sound file system with etc and note (%r)" % (m.stdout + m.stderr).strip()[-120:])

    print("[etc] --- run 2: a new emulator with that chip", flush=True)
    r = Run(card, chip1)
    check(re.search(r"flash: program flash, the last 252 KB, 252 KB: file system mounted at /n/flash, \d+ of 63 sectors free", r.boot) is not None,
          "boot: the file system is mounted at /n/flash (63 sectors)")
    o = out(r.sh("cat /proc/self/ns | grep -c '#n/etc' ; cat /n/flash/note ; init default 4 ; cat /n/flash/etc/runlevel"))
    check(len(o) >= 4 and o[0] == "1" and o[1] == "keep" and o[-1] == "4" and any("/etc/runlevel" in l for l in o),
          "/etc has the flash's etc in front; `init default 4` writes /etc/runlevel, which is on the flash (%r)" % o)
    o = out(r.sh("echo 'echo rc-ran-from-flash' > /etc/hamsh.rc ; mkdir /etc/ssh ; echo 'stand-in for the host key 3f9a' > /etc/ssh/host_ed25519 ; ls /n/flash/etc /n/flash/etc/ssh"))
    c2 = counters(r)
    check(o == ["/n/flash/etc:", "hamsh.rc", "runlevel", "ssh", "/n/flash/etc/ssh:", "host_ed25519"] and clean(c2),
          "a start-up script, a directory and a key file made in /etc are the flash's (%r)" % o)
    check(r.end(chip2), "halt; the chip saved")

    print("[etc] --- run 3: a restart with that chip", flush=True)
    r = Run(card, chip2)
    o = out(r.sh("runlevel ; cat /etc/ssh/host_ed25519 ; cat /etc/hamsh.rc ; echo again >> /etc/ssh/host_ed25519 ; wc -l < /etc/ssh/host_ed25519"))
    c3 = counters(r)
    check("rc-ran-from-flash" in r.boot and o[:3] == ["runlevel 4", "stand-in for the host key 3f9a", "echo rc-ran-from-flash"] and o[-1].split()[0] == "2" and clean(c3),
          "the boot shell ran /etc/hamsh.rc from the flash and entered level 4; the key file is what was written; it can be appended to (%r)" % o)
    check(r.end(chip3), "halt; the chip saved")
    m = subprocess.run([sys.executable, "-I", os.path.join(HERE, "..", "..", "tools", "norfs.py"), "check", chip3], capture_output=True, text=True)
    check(m.returncode == 0, "the chip on the PC after three runs: still a sound file system")

    print("[etc] --- run 4: a chip that holds something else", flush=True)
    other, other_after, other_f = (os.path.join(W, n) for n in ("other.img", "other-after.img", "other-formatted.img"))
    with open(other, "wb") as f:
        f.write((b"EEPROM data of an Arduino sketch " * 8192)[:SIZE - 4096] + b"\xff" * 4096)
    r = Run(card, other)
    o = out(r.sh("mkflashfs ; echo mk-$status ; ls /n/flash ; echo l-$status"))
    c4 = counters(r)
    check("not mounted" in r.boot and "mk-0" not in o and "l-0" not in o and c4.get("programs") == 0 and c4.get("erases") == 0,
          "it is reported and not mounted; mkflashfs without -f is refused; no program or erase command was sent (%r)" % o[:2])
    check(r.end(other_after) and open(other, "rb").read() == open(other_after, "rb").read(), "halt; the chip is byte for byte what it was")
    r = Run(card, other)
    o = out(r.sh("mkflashfs -f ; echo mk-$status ; echo new > /n/flash/f ; cat /n/flash/f", 300))
    c5 = counters(r)
    check("mk-0" in o and o[-1] == "new" and c5.get("erases", 0) >= 62 and clean(c5),
          "mkflashfs -f erases it (%d sector erases) and makes the file system; a file is written and read" % c5.get("erases", 0))
    r.end(other_f)
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print("[etc] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
