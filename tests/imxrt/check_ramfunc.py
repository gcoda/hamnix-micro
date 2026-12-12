#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""check_ramfunc.py ELF

The Teensy 4.1 image's code that runs while the flash chip cannot be read
(section .ramfunc: soc/imxrt1062/flexnor.c, linked into ITCM by
boards/teensy41/link.ld).  While the chip programs or erases, a fetch from
it returns nothing good, so that code must be whole in RAM:

  - the section is in ITCM, above the sound's memory, at most 2 KB, and
    its load address is inside the image in flash, below 0x607C0000
  - flexnor_op is in it
  - every branch and call in it goes to an address inside it (no call of a
    function in flash: no memcpy, no division helper), and there is no
    indirect call or jump table
  - it loads nothing relative to the program counter (no literal pool), and
    no constant it builds is an address in flash or in the kernel's RAM
  - the only device it names is FlexSPI1
  - the region's two bounds are in its code (0x7C0000 and 0x7FF000)

Exit status 0 if every check passed."""
import re
import struct
import subprocess
import sys

elf = sys.argv[1]
OBJDUMP, NM, READELF = "llvm-objdump", "llvm-nm", "llvm-readelf"
fails = 0


def check(cond, msg):
    global fails
    print(("[ramfunc] ok: " if cond else "[ramfunc] FAIL: ") + msg)
    if not cond:
        fails += 1


def run(*a):
    return subprocess.run(list(a), capture_output=True, text=True).stdout


sym = {}
for l in run(NM, elf).split("\n"):
    w = l.split()
    if len(w) == 3:
        sym[w[2]] = int(w[0], 16)
lo, hi, load = sym.get("__ramfunc_start", 0), sym.get("__ramfunc_end", 0), sym.get("__ramfunc_load", 0)
check(0 < lo < hi and hi - lo <= 2048 and lo >= sym.get("__audio_mem_end", 1 << 32) and hi <= 0x8000,
      "the section is %d bytes at 0x%x in ITCM, above the sound's memory and below 0x8000" % (hi - lo, lo))
check(0x60000000 < load and load + (hi - lo) <= 0x607C0000 and load + (hi - lo) <= sym.get("__flash_end", 0),
      "it is stored in the image at 0x%x, below the flash file system's region" % load)
check(lo <= (sym.get("flexnor_op", 0) & ~1) < hi, "flexnor_op is in it (0x%x)" % sym.get("flexnor_op", 0))

dis = run(OBJDUMP, "-d", "--triple=thumbv7em-none-eabi", "--no-show-raw-insn", "-j", ".ramfunc", elf)
bad, branches, indirect, pcrel, unknown, movt, n = [], 0, [], [], 0, set(), 0
for l in dis.split("\n"):
    m = re.match(r"^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$", l)
    if not m:
        continue
    n += 1
    op, args = m.group(2), m.group(3)
    if op == "<unknown>":
        unknown += 1
    if re.match(r"^(bl|b|cbz|cbnz|b(eq|ne|hs|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le|cs|cc))(\.w|\.n)?$", op):
        t = re.search(r"0x([0-9a-f]+)", args)
        if t:
            branches += 1
            if not lo <= int(t.group(1), 16) < hi:
                bad.append(l.strip())
    if op.startswith(("blx", "tbb", "tbh")) or (op.startswith("bx") and args.split()[0] != "lr"):
        indirect.append(l.strip())
    if (re.search(r"\bpc\b", args) and not op.startswith("pop")) or op.startswith("adr"):
        pcrel.append(l.strip())
    if op.startswith("movt"):
        movt.add(int(args.split("#")[1].split()[0], 0))
check(n > 300 and unknown == 0, "its %d instructions are all read (Thumb-2)" % n)
check(branches > 10 and not bad, "its %d branches and calls all go to addresses inside it (%r)" % (branches, bad[:3]))
check(not indirect, "no indirect call, no jump table (%r)" % indirect[:3])
check(not pcrel, "nothing is loaded relative to the program counter: no literal pool, no constant outside the instructions (%r)" % pcrel[:3])
# every 32-bit constant is built by movw/movt: the upper halves say what is named
flash = sorted(v for v in movt if 0x6000 <= v <= 0x607F)
ram = sorted(v for v in movt if 0x2000 <= v <= 0x202F)
periph = sorted(v for v in movt if 0x4000 <= v <= 0x403F)
check(not flash and not ram, "no constant in it is an address in flash or in the kernel's RAM (upper halves: %s)" % " ".join("%04x" % v for v in sorted(movt)))
check(periph == [0x402A], "the only device it names is FlexSPI1 (0x402Axxxx)")
check(0x7F in movt and ("#0xf000" in dis or "#61440" in dis) and (0xFF84 in movt or 0xFF80 in movt or 0x7C in movt),
      "the region's two bounds, 0x7C0000 and 0x7FF000, are constants of its code")
print("[ramfunc] %d failed" % fails)
sys.exit(1 if fails else 0)
