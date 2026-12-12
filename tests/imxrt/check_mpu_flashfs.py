#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""check_mpu_flashfs.py ELF

On the Teensy 4.1 a process runs with two MPU regions that open flash to
it: none of the kernel's (region 0 is privileged-only for a process), and
region 4, the window of /bin, the programs that execute in place
(boards/teensy41/board.ad: board_mpu_xip_rbar, board_mpu_xip_rasr;
kernel/mpu.ad).  The flash file system, with the private keys of
/etc/ssh in it, is in the same chip: 0x607C0000..0x607FEFFF
(soc/imxrt1062/progflash.ad).  A program of the user none must reach it
only through the file system's checks (docs/users.md), so the window must
not cover it.

This computes the window from the linked image as the board's code does
(the smallest power-of-two region, aligned to its size, in which the ROM
table starts on a sub-region boundary and ends inside; the sub-regions the
table does not touch disabled) and checks that no enabled sub-region
reaches the flash file system's region, nor the bootloader's last sector.

Exit status 0 if every check passed."""
import subprocess
import sys

FS_LO, FS_HI = 0x607C0000, 0x60800000       # the flash file system's 63 sectors and the bootloader's one
fails = 0


def check(cond, msg):
    global fails
    print(("[mpufs] ok: " if cond else "[mpufs] FAIL: ") + msg)
    if not cond:
        fails += 1


syms = {}
for line in subprocess.run(["llvm-nm", sys.argv[1]], capture_output=True, text=True, check=True).stdout.split("\n"):
    f = line.split()
    if len(f) == 3:
        syms[f[2]] = int(f[0], 16)
lo, hi = syms.get("__romfs_start"), syms.get("__romfs_end")
check(lo is not None and hi is not None and 0x60000000 <= lo < hi < FS_LO,
      "the table of /bin lies in the program area, below the flash file system (%s..%s)" % (lo and hex(lo), hi and hex(hi)))
if lo is not None and hi is not None:
    s = 256
    while s < 0x80000000:
        base = lo & ~(s - 1)
        if (lo - base) % (s // 8) == 0 and hi <= base + s:
            break
        s <<= 1
    base = lo & ~(s - 1)
    sub = s // 8
    first, last = (lo - base) // sub, (hi - base + sub - 1) // sub
    open_lo, open_hi = base + first * sub, base + last * sub
    check(open_hi <= FS_LO or open_lo >= FS_HI,
          "the window a process has on flash, 0x%08x..0x%08x (a region of %d KB at 0x%08x, sub-regions %d..%d of 8), "
          "does not reach the flash file system at 0x%08x" % (open_lo, open_hi - 1, s // 1024, base, first, last - 1, FS_LO))
    check(open_lo >= 0x60000000 and open_hi - open_lo <= 2 * (hi - lo) + 2 * sub,
          "... and is the table and at most two partial sub-regions around it (%d KB open for %d KB of programs)" % ((open_hi - open_lo) // 1024, (hi - lo) // 1024))
print("[mpufs] %d failed" % fails)
sys.exit(1 if fails else 0)
