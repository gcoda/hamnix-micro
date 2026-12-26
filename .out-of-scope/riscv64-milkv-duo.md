<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 David Hamner -->
# RISC-V (64-bit) and the Milk-V Duo

Out of scope; noted for later (assessed 2026-12-21). A new architecture
port, larger than the Cortex-M33 and M0+ ports in `docs/porting.md`
section 7. Rough estimate: one to two months to a shell on the board,
most of it compiler and architecture work, not board work.

**The boards** (milkv.io/docs/duo/overview). Duo (CV1800B, end of life):
two T-Head C906, 1 GHz and 700 MHz, 64 MB DRAM. Duo 256M (SG2002, 256 MB)
and Duo S (SG2000, 512 MB): the same, with the big core selectable as a
Cortex-A53 instead. Boot from microSD (also SD NAND, eMMC). No Cortex-M
anywhere.

**Target: the C906 in machine mode, with PMP as the MPU.** Not the A53: an
application core (MMU, GIC, no MPU) is as much work as RISC-V and exists
only on two of the three boards. The C906 is RV64 only (no 32-bit mode).

**Facts found.**

* PMP: 8 entries; NAPOT regions are power-of-two sized and aligned to their
  size, the PMSAv7 model `kernel/mpu.ad` and `mm/parena.ad` are built on.
  No sub-regions: parena's k/8 blocks need TOR (two entries per region).
  Granularity believed to be 4 KB on the C906; check its manual.
* No MMU in this design, so addresses are physical, and all of the Duo's
  RAM (from 0x80000000) and devices are below 4 GB: the ~130 `uint32`
  address variables and ~160 pointer-to-`uint32` casts truncate nothing.
* Adder already carries values as i64 (`cast[Ptr[T]](cast[uint64](x))`,
  ~280 places) and has x86_64 and aarch64 LLVM targets
  (`../adder/compiler/ssa_llvm.ad`, `cg_llvm_target`); some pointer
  fields are already `uint64` (`kernel/sched/core.ad:95,212`).
* 64 MB or more: the QEMU board's sizes, PIE programs (LLVM has no RISC-V
  ROPI/RWPI; not needed). ~1,600 `Ptr` struct fields grow 4 to 8 bytes;
  no code change, only 26 uses of `sizeof`.
* QEMU `virt` (riscv64) models a 16550 UART (the Duo's is a DesignWare
  8250), CLINT, PLIC and PMP: most of the port can be tested there first.

**Where 32-bit is written into the code.**

1. Structs shared with assembly at fixed offsets: `Thread`
   (`kernel/sched/core.ad:128-144`; `sp`, `usp`, `kstack_top`, `klo`,
   `ulo`, `uhi` as `uint32`, `svc_regs` as ARM r4-r11).
2. Hand-built frames with 4-byte slots (`kernel/proc.ad:1115`): found one
   by one; the QEMU board turns them into crashes.
3. The loader: ELF32, `EM_ARM`, `R_ARM_RELATIVE` only
   (`kernel/proc.ad:718,827`).
4. MPU arithmetic (replaced by PMP anyway).

**Already behind functions (no core change).** `cpu_irq_save` /
`cpu_irq_restore` (~570 uses), `cpu_wfi`, `cpu_irq_enable` / `_disable`:
a RISC-V `kernel/cpu.ad` reimplements them on `mstatus.MIE`. New files:
`arch/riscv64/`, the board and `soc/` directories, UART / SD / timer
drivers, `user/rt/crt.S` and the system-call stubs (`ecall`).

**Core files that need edits.**

* `kernel/mpu.ad`: its interface leaks PMSAv7 names (`mpu_proc_rasr`,
  `mpu_proc_rbar`, `mpu_piece_rasr`, called from `kernel/proc.ad` and
  `kernel/sched/core.ad`); make them neutral (`mpu_proc_region(base, size)`).
* `kernel/sched/core.ad`: the `Thread` layout, the PendSV switch request,
  direct System Control Block access.
* `kernel/proc.ad`: ELF64 + `R_RISCV_RELATIVE`, the first frame.
* SCB registers (`0xE000...`) read or written directly in `trap.ad`,
  `fault.ad`, `exit.ad`, `start.ad`, `tickless.ad`, `systick.ad`,
  `sched/core.ad`: behind `arch_pend_switch()`, `arch_fault_info()` and the like.

**The plan.**

1. *Separate the arch layer on ARM alone*: the neutral MPU interface and
   the arch functions above; `make test`, `make test-m4`, `make test-teensy`
   unchanged. A few hundred lines moved; worth doing without the port.
2. *Adder `riscv64-unknown-none-elf`* (separate tree, `../adder`): triple,
   datalayout, inline-asm clobbers, `__syscallN` and `Percpu` refused, as
   the thumbv7em lane does. About a week.
3. *`arch/riscv64/`*: start-up, `mtvec` trap entry, `ecall` system calls,
   a context switch without PendSV (CLINT software interrupt, or switch on
   trap return), critical sections without BASEPRI (`mstatus.MIE` or the
   PLIC threshold), faults from `mcause` / `mtval`, PMP behind the neutral
   MPU interface; fence.i after code is loaded.
4. *A `qemu-rv64` board on `virt`* with `make test-rv64`: the 64-bit
   cleanup happens here.
5. *The Duo board* (buy a Duo 256M only once 4 passes):
   * boot: the stock chain is FSBL, OpenSBI, U-Boot, and U-Boot runs in
     S-mode, which cannot set PMP. Either replace OpenSBI in `fip.bin`
     with our image (M-mode), or run on the 700 MHz small core, which the
     FSBL starts in M-mode for its FreeRTOS firmware;
   * UART (8250), CLINT timer, PLIC; SD (standard SDHCI, close to the
     i.MX uSDHC driver); later Ethernet (DesignWare MAC, larger);
   * T-Head cache maintenance instructions for DMA and loaded code.

**Cheaper alternative for "a second cheap board":** the RP2350
(Cortex-M33) in `docs/porting.md` section 7: stays 32-bit ARM, needs mostly
the compiler triple and a PMSAv8 `kernel/mpu.ad`.
