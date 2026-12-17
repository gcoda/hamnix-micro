#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""rtc_test.py KIT_BUILD_DIR TEENSY_BUILD_DIR

The Teensy 4.1's on-chip clock keeps the time across a restart
(soc/imxrt1062/snvs.ad, drivers/rtc/snvsdev.ad, drivers/rtc/cmos.ad;
docs/handbook.md, "Time").  Emulator only: the kit's system image
(tests/imxrt/kitsys.sh built it: the Teensy's kernel configuration and
programs on QEMU's mps2-an500, the RT1062's registers as models) with the
SNVS model, whose battery is 16 bytes of the emulator's memory that this
test carries from one emulator to the next, as a coin cell carries the
chip's low-power domain.  `date` is the Teensy's, run from the card.

  1  a battery that holds nothing: the clock is not set at boot; /dev/rtc
     says "unset"; date -s sets the system clock AND the chip; both go on
     counting; the battery is saved from the emulator's memory
  -  the battery on the PC: the counter is running and holds the time
  2  a new emulator (a restart, or a power-off with a coin cell) with that
     battery, in which 1000 s more have passed: the clock is set at boot,
     from the chip, without anybody setting it
  3  no battery (the cell was missing while the power was off): not set

Exit status 0 if every check passed."""
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import hm9p  # noqa: E402

K, T = sys.argv[1], sys.argv[2]
QEMU = os.environ.get("QEMU", "qemu-system-arm")
W = os.path.join(K, "rtc")
BAT = 0x20100000 - 0x40          # __rtc_model_bat (boards/mps2_an500/link.ld)
fails = 0
runs = []


def check(cond, msg):
    global fails
    print(("[rtc] ok: " if cond else "[rtc] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def out(o):
    """What the commands printed: not the shell's echo of the line typed (which this image's shell, at the panel's
    width, repaints over two rows with escape sequences)."""
    # (and not the display thread's line, which comes when the panel is up, some seconds after the boot)
    return [l for l in o.split("\n") if l and "\x1b" not in l and not l.startswith("hamsh$ ") and not l.startswith("panel: ") and l != "0 0 0"]


class Run:
    def __init__(self, card, bat):
        self.sock = os.path.join(W, "qmp.sock")
        if os.path.exists(self.sock):
            os.unlink(self.sock)
        # guest time, as tests/imxrt/kitsys.sh: a second of the clock model is a second of instructions or of sleep
        argv = ["setpriv", "--pdeathsig", "TERM", QEMU, "-M", "mps2-an500", "-nographic", "-monitor", "none", "-serial", "stdio", "-serial", "null", "-serial", "null",
                "-no-reboot", "-no-shutdown", "-icount", "shift=0,sleep=on", "-qmp", "unix:%s,server=on,wait=off" % self.sock,
                "-device", "loader,file=%s,addr=0x20200000" % card, "-kernel", os.path.join(K, "hmicro.elf")]
        if bat:
            argv += ["-device", "loader,file=%s,addr=0x%x" % (bat, BAT)]
        self.tr = hm9p.Transport.command(argv)
        runs.append(self.tr.proc)
        self.boot = self.tr.read_until(b"hamsh$ ", 120).decode("latin-1")
        self.boot += self.tr.read_until(b"ed-readline-first", 60).decode("latin-1")

    def sh(self, cmd, timeout=60):
        self.tr.write(cmd.encode() + b"\r")
        self.tr.write(b"wc < /dev/null\r")
        return self.tr.read_until(b"0 0 0", timeout).decode("latin-1").replace("\r", "")

    def end(self, save=None):
        self.tr.write(b"halt\r")
        self.tr.read_until(b"[hmicro] exit status 0", 60)
        time.sleep(0.3)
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
        r = {"return": 0}
        if save:
            r = cmd("pmemsave", val=BAT, size=16, filename=os.path.abspath(save))
        try:
            cmd("quit")
        except Exception:
            pass
        q.close()
        self.tr.proc.wait(timeout=20)
        return "return" in r


def main():
    os.makedirs(W, exist_ok=True)
    card = os.path.join(W, "card.img")
    if os.path.exists(card):
        os.unlink(card)
    c = subprocess.run("truncate -s 2M '%s' && mformat -i '%s' -F -c 1 -v RTC :: && mmd -i '%s' ::bin && mcopy -i '%s' '%s' ::bin/date"
                       % (card, card, card, card, os.path.join(T, "user", "date")), shell=True)
    check(c.returncode == 0, "a card with the Teensy's date program in /sd/bin")
    bat1, bat2 = os.path.join(W, "battery-after-run1.bin"), os.path.join(W, "battery-1000s-later.bin")
    set_at = 1797105600                 # 2026-12-12 20:00:00 UTC

    print("[rtc] --- run 1: a battery that holds nothing", flush=True)
    r = Run(card, None)
    o = out(r.sh("cat /dev/rtc /dev/time ; date ; echo d-$status"))
    check(len(o) == 4 and o[0] == "unset" and re.match(r"^0 0 \d+ 1000$", o[1]) and o[2] == "date: the clock is not set (date -s sets it)" and o[3] == "d-1",
          "boot: /dev/rtc says \"unset\", the system clock is not set, date says so (%r)" % o)
    o = out(r.sh("date -s '2026-12-12 20:00:00' ; cat /dev/rtc ; sleep 3 ; cat /dev/rtc /dev/time ; date"))
    ok = len(o) == 5 and o[0] == "2026-12-12 20:00:00 UTC"
    a = int(o[1]) if ok else 0
    b = int(o[2]) if ok else 0
    s = int(o[3].split()[0]) if ok else 0
    check(ok and 0 <= a - set_at <= 1 and 3 <= b - a <= 4 and abs(s - b) <= 1 and re.match(r"^2026-12-12 20:00:0[3-6] UTC$", o[4]),
          "date -s sets the system clock and the chip (/dev/rtc reads the seconds); three seconds later both have counted three (%r)" % o)
    o = out(r.sh("echo 1797100000 > /dev/rtc ; cat /dev/rtc ; date ; date -s '2026-12-12 20:00:10' ; cat /dev/rtc"))
    check(len(o) == 4 and abs(int(o[0]) - 1797100000) <= 1 and o[1].startswith("2026-12-12 20:00:") and abs(int(o[3]) - (set_at + 10)) <= 1,
          "a number written to /dev/rtc sets the chip alone (the system clock goes on); setting the system clock sets the chip again (%r)" % o)
    o = out(r.sh("cat /dev/rtc"))
    last = int(o[0])
    check(r.end(bat1), "halt; the model's battery (16 bytes of the emulator's memory) saved")
    mark, lpcr, lo, hi = struct.unpack("<IIII", open(bat1, "rb").read())
    count = lo | (hi << 32)
    check(mark == 0x534E5653 and (lpcr & 1) == 1 and 0 <= (count >> 15) - last <= 3,
          "the battery on the PC: the counter is running (SRTC_ENV) and holds the time, %d s since 1970 (the last reading was %d)" % (count >> 15, last))
    count += 1000 << 15
    with open(bat2, "wb") as f:
        f.write(struct.pack("<IIII", mark, lpcr, count & 0xFFFFFFFF, count >> 32))

    print("[rtc] --- run 2: a new emulator with that battery, 1000 s later", flush=True)
    r = Run(card, bat2)
    o = out(r.sh("cat /dev/rtc /dev/time ; date"))
    ok = len(o) == 3
    a = int(o[0]) if ok else 0
    s = int(o[1].split()[0]) if ok else 0
    check(ok and 1000 <= a - last <= 1010 and abs(s - a) <= 1 and re.match(r"^2026-12-12 20:1[67]:\d\d UTC$", o[2]),
          "the clock is set at boot from the chip, nobody set it: /dev/rtc and /dev/time agree, date shows 20:16 or 20:17, 1000 s after the last reading (%r)" % o)
    r.end()

    print("[rtc] --- run 3: no battery", flush=True)
    r = Run(card, None)
    o = out(r.sh("cat /dev/rtc ; date ; echo d-$status"))
    check(o == ["unset", "date: the clock is not set (date -s sets it)", "d-1"], "without the battery the chip holds no time and the clock is not set (%r)" % o)
    r.end()
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print("[rtc] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
