<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 David Hamner -->
# adderc: Adder compiled on the device

Roadmap, wave 3: "A small scripting language or Adder on the device: build
and run programs on the tablet itself: the self-hosting goal". The scripting
half is hamsh's language engine ([`hamsh-python.md`](hamsh-python.md)); this
is the compiler half. **Built 2026-12-13, emulators only** (QEMU's two boards
and the Teensy's memory in QEMU; not yet on the board).

```
hamsh$ adderc hello.ad -o /tmp/hello
hamsh$ /tmp/hello a b
hello from a loaded program
  arg: a
  arg: b
hamsh$ adderc /tmp/bad.ad -o /tmp/bad
/tmp/bad.ad:3: error: parse error
```

`adderc` is in `/bin` on every board. It reads one Adder file and every
module it imports and writes one Hamnix Micro program: no assembler, no
linker, nothing else on the device. The name is the one Hamnix gives its
own on-device compiler driver (Adder's `scripts/adderc`).

## 1. Which compiler

The Adder repository has a compiler written in Adder (the self-hosted one,
`adder/compiler/*.ad`), which is what builds this firmware: its LLVM lane
turns the source into LLVM IR, and clang does the rest on the PC. Two parts
of it could come to the device:

* the **front end** (lexer, parser, the checks, the layout of globals,
  classes and enums, and the SSA IR the LLVM lane is made from) is plain
  Adder and runs anywhere;
* the back ends cannot: the LLVM lane needs clang, and the hand-written x86
  back end is x86 (and frozen, with the language of before 2026-12-07).

So adderc is the front end, unchanged, with a **new back end**,
`adder/adderc/ssa_thumb.ad` in the Adder tree, that walks the same SSA IR
as the LLVM emitter and writes Thumb-2 (ARMv7-M) machine code and the finished
executable itself. Because the IR is the LLVM lane's, adderc accepts exactly
the language the LLVM lane accepts, the language this firmware is written
in, with the same rules (the 32-bit wrap, C's promotions and the literal
rules of 2026-12-08 are already in the IR) and the same answers.

How it was checked, before any of it ran on the device:

* Adder's execution fixtures (`tests/llvm_exec`, the reduced bugs of its
  differential fuzzer): adderc for the PC writes a static Linux ARM program
  of each (`--linux`), qemu-arm runs it; all 69 that run on the thumbv7em
  lane pass (Adder's `scripts/test_llvm_exec.sh`, lane `adderc`).
* the differential fuzzer (`tests/fuzz/difftest/run.py --lanes thumb,adderc
  --profile llvm`): 400 random programs, adderc's output identical to the LLVM
  lane's on thumbv7em in every one.
* here, `tests/adderc/run.sh` (section 4).

## 2. What it accepts, and what not yet

Everything the LLVM lane compiles for thumbv7em, with these exceptions:

| | |
|--|--|
| `extern "C"` functions | there is no C on the device; a call is an error ("no such function") |
| `asm_volatile("...")` | only `nop`, `dmb`, `dsb`, `isb`, `wfi`, `wfe`, `sev`, `bkpt` (there is no assembler) |
| `__syscallN` | refused, as on the LLVM lane for this target: use the `sys_*` functions |
| size | one program with its imports and the run-time: 20480 tokens, 10240 syntax nodes, 4096 SSA values and 128 blocks in one function, 2048 functions, 1024 globals, 128 KB of code. Past a limit adderc says which |

What the LLVM lane refuses for every target (`for` loops, methods and the
other constructs outside its subset) adderc refuses too, with the function
and the line of the construct:

```
prog.ad:69: error: this function uses a construct adderc cannot compile yet: main (SSA reason 9, at prog.ad:93)
```

A function that nothing reaches from the entry point is not compiled at all,
so a module may hold such functions.

**float64 on the Cortex-M4F** (qemu-m4, whose FPU has single precision
only; adderc built for that board passes `--fp32` itself): every float64
operation is a call to adderc's software float64 (`adder/adderc/adderc_softfp.ad`:
add, subtract, multiply, divide, compare, the conversions, round to nearest
even; Berkeley SoftFloat 3's algorithms written again in Adder), where the
normal toolchain links compiler-rt's. The answers are the hardware's: Adder's
fixtures and 300 random float64 programs of its fuzzer give the same output
with software float64 as the thumbv7em lane with the Cortex-M7's FPU. It
costs size: a program that uses float64 is about 45 KB.

## 3. How it works

**Calling convention.** Only code adderc wrote calls code adderc wrote, so it
has its own: every argument in an 8-byte slot on the caller's stack, the
result in r0:r1 (a float's bits too), every function saving {r4, lr} and
keeping sp fixed after its prologue. The routines that cannot be Adder are
machine code inside the back end: `hmicro_syscall` (the `svc`, with the
arguments where `kernel/syscall.ad` reads them), the heap bounds, the stack
size, the atomics of `lib/thread.ad`, and the entry point, which turns the
kernel's (argc, argv, envp) into a call of `hmicro_crt_start`.

**Code.** Every SSA value lives in an 8-byte stack slot; slots are reused once
a value is dead (liveness over the CFG, then a linear scan); constants and the
addresses of globals, functions and stack arrays are made again where they
are used. Values are the IR's 64-bit words; where the back end knows a value
is a 32-bit one (a narrowing, a narrow load, a comparison) it uses the 32-bit
instructions (`UDIV`, `SDIV`, `VCVT`). 64-bit division and the 64-bit integer
<-> float64 conversions are Adder functions in adderc's prelude
(`adder/adderc/adderc_prelude.ad`), compiled with the program when it needs
them. No registers are kept across operations yet: the code is correct, not
fast, and two to three times the size of the normal toolchain's at -O2
(the test programs: 9.6 to 14 KB against 3.4 to 6.7 KB).

**The executable** is what `user/rt/prog.ld` makes with ld.lld (handbook 5.4):
a position-independent ELF (`ET_DYN`, `EM_ARM`), one load segment (code,
then the note, the dynamic section and the relocations, then .data and .bss,
the heap after .bss), `R_ARM_RELATIVE` relocations for the data words that
hold an address, the stack size in `PT_GNU_STACK`, and the HMicro note with
the memory flags and the board the compiler was built for, so the loader
refuses it on another board as it refuses any other program. Globals get
their natural alignment. The same format on the Teensy, whose own `/bin` is
RWPI: a program from the card or `/tmp` is copied into RAM either way.

**The run-time** (`user/rt/rt.ad`, `kernel/rt.ad`) is compiled with every
program, from copies adderc carries inside itself (`@adderc/...`), so that
`hello.ad` compiles with nothing on the card. They are this tree's files,
put in when adderc is built, so they always match the kernel.

**Modules** are found as the normal build finds them (`from lib.x import y`
is `lib/x.ad`): relative to the current directory, then in each `-I DIR`,
then among the files adderc carries. A library tree on the card is used with
`adderc -I /sd/src prog.ad`.

**Options.** `-o OUT` (default: FILE without `.ad`), `-I DIR`, `-S BYTES`
stack (default 8192), `-H BYTES` heap for `sys_mmap` (default 0, the
Makefile's `HEAP_<name>`), `-g BYTES` how large the block may grow (the
grow note: the Makefile's `GROW_<name>`; `sort` needs it), `-m psram|fast` (the note's memory flags, the
Makefile's `EXTMEM_` / `FASTMEM_`), `-v` sizes and counts, `--board=NAME` and
`--fp32` (another board's programs), `--linux` (a static Linux ARM program,
for the tests on the PC).

## 4. Memory, and time

adderc's tables are .bss sized for the device (the PC's host compiler is
sized for the whole kernel): 3.36 MB, and a 128 KB stack. The merged source
and the tokens are dead once the program is parsed, and the code generator's
tables (the SSA values, the back end's per-value tables, the output image)
are needed only after that, so the two sets share one arena of about 1 MB.
The block is then 3.5 MB of data and stack, plus the code where it is copied
into RAM (369 KB on the QEMU boards; the Teensy runs its 235 KB in place
from flash):

| Board | block | where |
|--|--|--|
| QEMU mps2-an500 / an386 | 3.9 MB in a 4 MB MPU region | the 11 MB program arena |
| Teensy 4.1 | 3.5 MB in a 4 MB region | PSRAM (`EXTMEM_adderc`): with 8 MB of PSRAM, the one 4 MB-aligned place that is not file data; needs PSRAM |

Compiling a program of about 120 lines with the run-time (8000 tokens, 3800
nodes, 106 functions of which 14 are reached) takes 25 million instructions in
QEMU (`cat /dev/time` around it, `-icount shift=0`): some 40 ms of the
Teensy's 600 MHz with everything in cache; PSRAM will make it slower, not yet
measured.

## 5. How it is built, and kept in step

Nothing of the Adder tree is copied into this one. The Makefile runs
`$(ADDER)/scripts/adderc_concat.py`, which writes the compiler as one Adder
file (`build/<board>/adderc/adderc.ad`): the front-end modules as they are in
the Adder tree but for their buffer sizes, the back end, the import merging of
the host driver (`fused_driver_host_main.ad`, its Linux system calls mapped to
the `sys_*` functions), adderc's driver (`adderc_main.ad`) and a generated
module with the embedded files and the board name. Then the program is built
like any other (host_ac's LLVM lane, clang, ld.lld with `user/rt`), and goes
into `/bin`. A new Adder checkout or a change to `user/rt` rebuilds it.

**Licences.** The Adder sources are GPL-3.0-or-later, this tree
AGPL-3.0-or-later. adderc is built from both: GPLv3 section 13 and AGPLv3
section 13 allow a GPLv3 work to be combined with an AGPLv3 one, each part
keeping its licence, the combination conveyed under the AGPL's terms for its
AGPL part. Programs adderc writes contain this tree's run-time, as every
program does.

## 6. Tests

`tests/adderc/run.sh qemu|qemu-m4|t41`, in `make test` (section 15),
`make test-m4` and `make test-teensy` (step `t41adderc`):

1. adderc built for the PC from the same source (`$(ADDER)/scripts/adderc_host.sh`)
   compiles each program of `tests/adderc/progs` (arithmetic in every width,
   control flow and function pointers, pointers, arrays and structures, files
   and arguments and the heap through `user/rt`, float32, float64); the
   Makefile builds the same sources the normal way;
2. at the shell of the board's image: each normal-toolchain program and each
   PC-adderc program runs; adderc in `/bin` compiles every source on the device
   to `/tmp`; that program runs and is byte for byte the PC-adderc one; every
   run prints `NAME.expected` (made from the normal toolchain's output);
3. tools of `user/hamnix` compiled on the device from their sources on the
   card (`wc`, `seq`, `tr`, `sort`, and `cat` with its import `lib/perror.ad`,
   found from the current directory): each answers as its `/bin` build does
   on the same lines (16 lines in all, error cases among them);
4. error messages give file and line (a syntax error, an unknown function, no
   output name).

The `t41` case runs the Teensy's own programs (its RWPI `/bin` with adderc run
in place, adderc's tables in the PSRAM stand-in) in QEMU with the Teensy's
memory (`tests/imxrt/t41image.sh`, 7 MB of PSRAM).

## 7. On the board

Not tried yet. With a card in the Teensy:

```
hamsh$ adderc -v /sd/hello.ad -o /tmp/hello      # sizes and counts
hamsh$ /tmp/hello one two
hamsh$ cat /proc/blocks                           # adderc ran in psram
```

`tests/adderc/progs/*.ad` copied to the card are the programs of the tests;
each should print its `.expected`. A tool from its source: copy
`user/hamnix/wc.ad` to `/sd/src/user/hamnix/` and

```
hamsh$ cd /sd/src ; adderc user/hamnix/wc.ad -o /tmp/wc ; /tmp/wc /sd/src/user/hamnix/wc.ad
```

(the same three numbers as `/bin/wc` on that file).

## 8. Left

* registers across operations, compare-and-branch, 32-bit arithmetic where
  the IR's widths allow it: speed and size;
* programs with many imports: `ls` (its library closure is more than the 192
  KB of merged source adderc keeps) does not fit yet;
* the board; the time a compile takes from PSRAM.
