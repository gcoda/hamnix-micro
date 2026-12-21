<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 David Hamner -->
# Periodic reservations: cyclic tasks (OBs) for any program

Out of scope for the wasm/PLC work of 2026-12-21; noted for later. Not
for the PLC alone: any process, native or wasm, may use it; programs that
do not are not changed or slowed.

**Today.** Fixed priorities 0 to 7, round robin within one with 10 ms
slices (handbook 6.1); every process runs at 4, the PLC as flick, a shell
or a player, and nothing in user space changes a priority
(`sched_set_prio`, `kernel/sched/core.ad`, is the kernel's own). A PLC
woken from its sleep waits behind every ready process of its priority.
System calls run on the thread's own kernel stack and can be preempted;
only critical sections (BASEPRI) and shared locks hold a woken thread off.

**What real-time means here.** Not speed: a known worst case, enforced.
A commercial PLC lets its main program (OB1) run free and its cycle float,
with a watchdog on the longest cycle; what needs a fixed interval (PID, a
sample rate) runs as a cyclic task (OB35) on a timer above it. The process
image (`lib/plcrt`) gives consistency, not timing.

**The idea.** Plan 9's way (its real-time scheduler took `period`, `cost`,
`admit` in `/proc/N/ctl`), cut down:

1. *Reservations in the kernel.* A thread may hold one: released every P,
   may run C of it.
   * While it has budget it runs in a band above every process; among
     reserved threads the shorter period goes first (rate monotonic, no
     deadline bookkeeping).
   * Budget spent: back to priority 4 until its next period, an overrun
     counted. A runaway task cannot freeze flick.
   * Admission: a reservation is refused when the sum of C/P would pass a
     fixed limit (50%): the rest of the system always keeps half.
   * A small table of its own (4 slots), not a field in every thread; with
     no reservation the scheduler pays one comparison (as notes do).
     Budget charged at the 1 ms tick, replenished from the timer queue,
     ended with the thread.
   * `echo 'rt 10ms 2ms' > /proc/N/ctl` (`rt off`), owner only, and an
     `rt: 10ms 2ms` line in a service definition: an unchanged program
     gets its share and keeps its own sleeps.

2. *`/dev/rt`: the wait for the next release.*
   ```
   fd = open("/dev/rt")
   write(fd, "10ms 2ms")       # this thread's reservation; refused: not admitted
   loop:
       read(fd, buf)           # blocks until the next release; returns
                               # "n 1234 late_us 40 overruns 0 maxrun_us 1800"
       ... one job ...
   ```
   Releases are on a fixed grid (no drift from a slow job); the counters
   come with every release, so no note is needed. open, write and read
   are WASI calls the runner already has: RuSTy, wasm-cc and Adder
   programs use it with no change to `wasm`.

3. *OBs in `lib/plcrt`, not in the kernel.* One reservation per process
   (wasm3 is one thread): several cyclic tasks in one program reserve at
   the shortest period with their summed budget, and plcrt runs each on
   its multiple, as the CODESYS runtime does on its OS. A free-running
   OB1 is an ordinary process with no reservation. Plcrt also enforces a
   longest cycle (outputs safe, a status ST sees) instead of only counting
   overruns.

4. *Fixed-interval PLC groups.* The `interval N ms` trigger in
   [plc-task-groups.md](plc-task-groups.md) builds on 1 and 2 directly.

5. *Measured, not assumed.* The `late_us` each read returns, over hours
   on the board with flick, music, card writes and the network busy, is
   the worst case to publish; `/proc/prof`'s late ticks name the critical
   sections to shorten.

**Size.** Kernel: the table, admission, the tick's charge, `/dev/rt`,
`rt` in `/proc/N/ctl`, kernel tests: a few hundred lines. Optional: `rt:`
in the shell's supervisor (`user/hamnix/hamsh.ad`). Untouched: existing
programs, the runner, the scheduler's ordinary path.

**Limits.** Periods in whole milliseconds (the tick). Soft real-time:
interrupt-masked critical sections and locks shared with others (the card,
9P) still delay a release; Modbus through netd (a process at 4) cannot be
inside the guarantee, it is a stale group. Timing finer than a
millisecond belongs to the chip's timers or FlexIO. On the Teensy the
wasm block is in PSRAM (`EXTMEM_wasm`): on-chip RAM, where it fits, makes
scan times steadier.

**Open point.** A cyclic task and OB1 in two processes share the process
image through a pipe, a file or `/srv`: the same question as an HMI
separate from the controller.

See also: [plc-task-groups.md](plc-task-groups.md),
[flick-launcher-handoff.md](flick-launcher-handoff.md).
