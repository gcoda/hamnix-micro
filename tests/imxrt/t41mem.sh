#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The Teensy 4.1's software in the Teensy's memory, in QEMU.
#
# Builds a QEMU mps2-an500 system image whose /bin holds the programs of
# build/teensy41/user/ -- the same files that go into the Teensy image, its
# sizes and --llvm-optsize included -- and whose kernel has the Teensy's
# table sizes (boards/teensy41/config.ad), linked with:
#   * a kernel heap of exactly the Teensy's (__heap_end - __heap_start of
#     build/teensy41/hmicro.elf: what DTCM leaves after data and stacks);
#   * a program arena of exactly the Teensy's 704 KB, 1 MB aligned like its
#     0x20200000, so processes get the same MPU blocks.
# Then types the shell session of `make test` (tests/run_all.sh, part 8) at
# it.  Differences from that session, because of the memory: a script is run
# with `source` as well as with `hamsh FILE`: the programs are RWPI and their
# code runs in place from the ROM table, as on the Teensy (this image's
# /bin is put on a 128 KB boundary in QEMU's code memory and the board's
# in-place window opened over it, as boards/teensy41/board.ad does), so a
# second shell's block (data and stack only) fits beside the first.
# What this does NOT emulate: the Teensy's clocks and peripherals, cache and
# bus timing, and the kernel's static data living in 256 KB of DTCM (the
# sizes are the same; QEMU's RAM is larger).
#
# Programs from the card (both runs): the card is build/sd.img with a /bin
# holding the Teensy's seq (not in this image's /bin: found by PATH), the
# QEMU board's seq (built for another board: refused) and a text file
# (not a program: refused); a program copied to the card and to /tmp runs.
#
# T41_PSRAM_MB=7: the same session with 7 MB of PSRAM (the stand-in of
# tests/imxrt/t41image.sh: the 6 MB of program memory 8 MB give) and more checks: /proc/meminfo and free show it,
# a program that may grow to 256 KB (sort) is placed in it, the shell is not
# (FASTMEM), a second shell goes there when on-chip RAM has no slot for it.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ADDER="${ADDER:-../adder}"
AC="$(cd "$ADDER" && pwd)/build/cutover/host_ac.elf"
T=build/teensy41
PS="${T41_PSRAM_MB:-0}"
B=build/imxrt/t41mem; [ "$PS" != 0 ] && B=build/imxrt/t41mem-psram
mkdir -p $B
QEMU="${QEMU:-qemu-system-arm}"
fails=0
ok()  { echo "[t41mem] ok: $1"; }
bad() { echo "[t41mem] FAIL: $1"; fails=$((fails+1)); }
expect() { if grep -Eq -- "$3" "$2"; then ok "$1"; else bad "$1 (no match for /$3/)"; fi; }
for f in $T/hmicro.elf $T/user/hamsh build/startup.o build/sd.img; do [ -f $f ] || { echo "FAIL: $f missing (make; make BOARD=teensy41)"; exit 1; }; done
CPU="--target=thumbv7em-none-eabihf -mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard -mthumb"
T41_TAG=t41mem; T41_SWAPS=""; T41_OBJS=""; [ "$PS" != 0 ] && T41_TAG=t41mem-psram
PROGS="hello ptest halt echo cat ls cp rm mkdir wc head grep ps hamsh uptime uname cmp sort sleep free"
. tests/imxrt/t41image.sh
t41_image || exit 1

# the card: build/sd.img and a /bin of programs to run from it
cp build/sd.img $B/card.img && mmd -i $B/card.img ::bin && mcopy -i $B/card.img $T/user/seq ::bin/seq \
    && mcopy -i $B/card.img build/user/seq ::bin/qseq && mcopy -i $B/card.img tests/sd/readme.txt ::bin/junk || exit 1
# Guest time, not the host's (as tests/imxrt/kitsys.sh, which says how):
# the checks below that read the board's clock (50 ms slept reads 45 to
# 90 ms, a sleep of 0.3 s is a wait of 295 to 309 ms in /proc/prof) then
# measure the kernel, not how late a busy PC ran the emulator's timers.
QFLAGS="-M mps2-an500 -nographic -monitor none -serial stdio -no-reboot -icount shift=0,sleep=on"
rm -f $B/uart.in; mkfifo $B/uart.in; : > $B/shell.out
setpriv --pdeathsig TERM timeout 400 "$QEMU" $QFLAGS -device loader,file=$B/card.img,addr=0x20200000 -kernel $B/hmicro.elf <$B/uart.in >$B/shell.out 2>$B/shell.err &
QPID=$!; exec 9>$B/uart.in
wait_for() { local n="${2:-1}" i=0; while [ "$(grep -cF -- "$1" $B/shell.out 2>/dev/null)" -lt "$n" ]; do i=$((i+1)); [ $i -gt 600 ] && return 1; kill -0 $QPID 2>/dev/null || return 1; sleep 0.1; done; }
say() { printf "$1" >&9; }
m=0
sh() { m=$((m+1)); say "$1\\r"; say 'wc < /dev/null\r'; wait_for "0 0 0" $m || { bad "no answer to command #$m ($1)"; return 1; }; }
shn() { say "$1\\r"; }
if wait_for "hamsh\$ " && wait_for "ed-readline-first"; then
    sh 'echo hello from hamsh'
    sh 'ls /bin'
    sh 'ls /bin | wc'
    sh 'ls /bin | grep ha'
    sh 'ls /bin | grep h | head -2 | wc'
    sh 'echo builtin in a pipeline | wc'
    sh 'echo first line > /tmp/note'
    sh 'echo second line >> /tmp/note'
    sh 'cat /tmp/note'
    sh 'wc < /tmp/note'
    sh 'cat /tmp/note | grep second > /tmp/found'
    sh 'cat /tmp/found'
    sh 'cp /tmp/note /tmp/copy'
    sh 'mkdir /tmp/dir'
    sh 'ls /tmp'
    sh 'rm /tmp/note'
    sh 'head -1 < /tmp/copy'
    shn '/bin/hello with two'
    sh 'echo status was $status'
    sh 'cat /bin/hello | wc'
    sh 'no-such-command'
    shn 'ptest peek 20000000'
    sh 'echo after the fault $status'
    shn 'ptest loop'; sleep 1; say '\x03'
    sh 'echo interrupted $status'
    sh 'ls /sd'
    sh 'cat /sd/README.TXT'
    sh 'cp /sd/PATTERN.BIN /tmp/pattern'
    sh 'cat /tmp/pattern | wc'
    sh 'cp /tmp/pattern /sd/BACK.BIN'
    sh 'cat /sd/BACK.BIN | wc'
    sh 'rm /sd/BACK.BIN'
    sh "echo 'echo script started' > /tmp/s.hsh"
    sh "echo 'ls /bin | wc > /tmp/count' >> /tmp/s.hsh"
    sh "echo 'cat /tmp/count' >> /tmp/s.hsh"
    sh "echo 'n = 6 * 7' >> /tmp/s.hsh"
    sh "echo 'for w in [\"alpha\", \"beta\"] { echo script word \$w }' >> /tmp/s.hsh"
    sh "echo 'if n == 42 { echo script n is \$n }' >> /tmp/s.hsh"
    sh "echo 'echo script piped | wc' >> /tmp/s.hsh"
    sh 'source /tmp/s.hsh'
    sh 'cp /tmp/s.hsh /tmp/s2.hsh'
    sh "echo 'cat /proc/blocks' >> /tmp/s2.hsh"
    sh "echo 'exit 5' >> /tmp/s2.hsh"
    shn 'hamsh /tmp/s2.hsh'
    sh 'echo second shell status $status'
    sh 'for i in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12] { echo loop $i | wc }'
    sh 'ls /tmp | wc'
    sh 'cat /proc/meminfo'
    sh 'ps'
    # the everyday commands of 2026-12-01
    sh 'uptime'
    sh 'uname -a'
    sh 'which uptime history'
    sh 'echo same start > /tmp/c1 ; echo same > /tmp/c2 ; cmp /tmp/c1 /tmp/c2'
    # programs from the card (docs/handbook.md 5.4)
    sh 'echo path is $PATH'
    sh 'seq 7 9'
    sh 'which seq'
    sh '/sd/bin/qseq 1 2 ; echo foreign status $status'
    sh '/sd/bin/junk ; echo junk status $status'
    sh 'cp /sd/bin/seq /tmp/seq2 ; /tmp/seq2 11 12'
    sh 'cp /bin/uname /sd/bin/myuname ; myuname'
    sh 'rm /sd/bin/myuname /tmp/seq2 /tmp/pattern /tmp/copy'
    # where the memory is: the shell, and sort (may grow to 256 KB), which
    # reads the list itself
    sh 'sort /proc/blocks'
    if [ "$PS" != 0 ]; then
        # a process's second segment with the Teensy's MPU plan (region 10:
        # region 4 is the flash window), on-chip while it is small and there
        # is room, else in PSRAM; a second shell's Python heap that outgrows
        # what on-chip RAM leaves it goes there
        sh 'ptest seg'
        sh "echo 'x = [7] * 300000' > /tmp/big.py ; echo 'print(\"big\", len(x), sum(x))' >> /tmp/big.py ; echo 'cat /proc/blocks' >> /tmp/big.py"
        sh 'hamsh /tmp/big.py'
        sh 'cat /proc/blocks'
        # /proc/prof: samples of a Python loop, named on the PC (tools/prof.py)
        sh "echo 't = 0' > /tmp/spin.py ; echo 'for i in range(300000): t = t + i' >> /tmp/spin.py ; echo 'print(\"spun\", t)' >> /tmp/spin.py"
        sh 'echo start > /proc/prof'
        sh 'hamsh /tmp/spin.py'
        sh 'echo stop > /proc/prof'
        sh 'cat /proc/prof'
        # ... and the waits of 20 ms or more: sleep's 300 ms
        sh 'echo start > /proc/prof ; sleep 0.3 ; echo stop > /proc/prof ; grep wait /proc/prof'
    fi
    # a heap in pieces (docs/handbook.md 5.3c) with the Teensy's MPU plan
    # (regions 10 to 14) and memory: the allocator's chain with a child
    # process behind the block, megabytes with the PSRAM, what 704 KB allow
    # without; then a second shell given more values than its block can
    # hold: without PSRAM it lies in the 192 KB at the arena's top, a dead
    # end (where the placement of before 2026-12-12 put every second
    # shell), and its arrays go to a piece
    if [ "$PS" != 0 ]; then
        sh 'ptest wall ; echo wall $status'
    else
        sh 'ptest wall small ; echo wall $status'
    fi
    sh "echo 't = 0' > /tmp/de.hsh ; for i in range(400) { echo 't = t + 1 + 2 + 3' >> /tmp/de.hsh }"
    sh "echo 'echo deadend \$t' >> /tmp/de.hsh ; echo 'cat /proc/blocks' >> /tmp/de.hsh ; wc -l < /tmp/de.hsh"
    if [ "$PS" = 0 ]; then
        # the arena of 2026-12-12 made again with real processes: seven
        # small ones fill +448 KB to +672 KB, the four at +512 KB to +640 KB
        # are killed: a second shell is then given the 128 KB at +512 KB (no
        # place lets it grow to its 448 KB, so it gets the first gap at
        # 512 KB alignment, as every shell did before 2026-12-12), with a
        # process right behind it, as netd was
        for k in 1 2 3 4 5 6 7; do sh 'ptest keep &'; done
        sh 'echo walls ; cat /proc/blocks'
        for p in $(tr -d '\r' < $B/shell.out | sed -n '/^walls$/,$p' | awk '$5 == "ptest" && $2 >= "60880000" && $2 < "608a0000" { print $1 }'); do sh "kill $p"; done
        sleep 0.5
        sh 'echo walls-left ; cat /proc/blocks'
    fi
    sh 'hamsh /tmp/de.hsh'
    if [ "$PS" = 0 ]; then
        for p in $(tr -d '\r' < $B/shell.out | sed -n '/^walls-left$/,$p' | awk '$5 == "ptest" { print $1 }' | sort -u); do sh "kill $p"; done
        sleep 0.5
    fi
    sh 'echo after-pieces ; grep -c "(piece)" /proc/blocks ; grep ProgArenaFailed /proc/meminfo'
    # the kernel's clock in microseconds (system call 531): read directly
    # (ptest ticks), and through Python: two readings around a 50 ms sleep
    sh 'ptest ticks'
    sh "echo 'import time' > /tmp/tk.py ; echo 'a = time.ticks_us()' >> /tmp/tk.py ; echo 'time.sleep_ms(50)' >> /tmp/tk.py ; echo 'b = time.ticks_us()' >> /tmp/tk.py ; echo 'c = time.ticks_ms()' >> /tmp/tk.py ; echo 'd = time.ticks_diff(b, a)' >> /tmp/tk.py ; echo 'print(\"slept\", 45000 <= d <= 90000, abs(time.ticks_diff(c * 1000, b)) < 5000)' >> /tmp/tk.py"
    sh 'hamsh /tmp/tk.py'
    sh 'free'
    # the kernel heap by class and pool (mm/slab.ad): all of it, and a
    # pipe's ring while the pipe is there
    sh 'cat /proc/kheap'
    sh 'cat /proc/kheap | grep pipe'
    sh 'cat /proc/meminfo'
    say 'halt 0\r'
else
    bad "the shell never printed its prompt"
fi
wait $QPID; rc=$?; exec 9>&-; rm -f $B/uart.in
sed 's/\r*$//; s/.*\r//; s/\x1b\[[0-9;?]*[A-Za-z]//g' < $B/shell.out > $B/shell.txt
S=$B/shell.txt
sed 's/^/    /' $S
NPROG=$(echo $PROGS | wc -w)
grep -q '^\[hmicro\] exit status 0$' $S && ok "'halt 0' ended the run with status 0" || bad "the run did not end with status 0 (timeout rc $rc)"
expect "hamsh runs as a process (its banner)" $S "^hamsh . Hamnix shell"
expect "a built-in" $S '^hello from hamsh$'
expect "ls /bin" $S '^hamsh$'
expect "ls | wc counts the $NPROG programs" $S "^$NPROG $NPROG [0-9]+\$"
expect "ls | grep" $S '^halt$'
expect "a four-stage pipeline (four children beside the shell)" $S '^2 2 [0-9]+$'
expect "a built-in as the first stage of a pipeline" $S '^1 4 22$'
expect "> and >> to a file, read back" $S '^second line$'
expect "< from a file" $S '^2 4 23$'
expect "cp, mkdir, ls /tmp" $S '^copy$'
expect "head" $S '^first line$'
expect "arguments and exit status of a program" $S '^status was 3$'
expect "a binary file through a pipe" $S "^[0-9]+ [0-9]+ $(stat -c %s $T/user/hello)\$"
expect "unknown command" $S '^hamsh: command not found: no-such-command$'
expect "a faulting program is ended, the shell carries on" $S '^after the fault 139$'
expect "Ctrl-C ends a looping program" $S '^interrupted 130$'
expect "the FAT volume" $S '^PATTERN\.BIN$'
n40k="$(grep -c '^157 627 40000$' $S)"
[ "$n40k" = 2 ] && ok "cp card -> tmpfs -> card, 40000 bytes each way (tmpfs: 10 chunks of the Teensy's 4 KiB)" || bad "40000-byte copies counted $n40k times"
expect "script by source: started" $S '^script started$'
expect "script: for loop" $S '^script word beta$'
expect "script: arithmetic and if" $S '^script n is 42$'
expect "script: built-in into a pipe" $S '^1 2 13$'
expect "a second shell (hamsh FILE) runs a script beside the first and ends with its status" $S '^second shell status 5$'
[ "$(grep -c '^script n is 42$' $S)" = 2 ] && ok "the script ran twice: by source and by a second shell" || bad "the script ran $(grep -c '^script n is 42$' $S) times, expected 2"
shkb="$(awk '$NF=="hamsh" && $5=="proc" {print $6; exit}' $S)"
[ -n "$shkb" ] && [ "$shkb" -lt 256 ] && ok "the shell's block is ${shkb} KB at the prompt (its code is not in it: run in place)" || bad "the shell's block is '${shkb}' KB (expected under 256 with its code in flash)"

expect "uptime" $S '^up [0-9]+ (sec|min), [0-9]+ processes, idle [0-9]+\.[0-9]%$'
expect "uname -a" $S '^Hamnix Micro 0\.[0-9]+ '
expect "which: a program" $S '^/bin/uptime$'
expect "which: a built-in" $S '^history: shell built-in$'
expect "cmp" $S '^/tmp/c1 /tmp/c2 differ: byte 5, line 1$'
n12="$(grep -cE '^1 2 [78]$' $S)"
[ "$n12" = 12 ] && ok "a loop of 12 pipelines, 24 processes one after another (the shell's arenas and collector at the Teensy sizes)" || bad "the loop of 12 pipelines printed $n12 counts"
expect "PATH: /bin, then the card's and the flash's /bin" $S '^path is /bin:/sd/bin:/n/flash/bin$'
expect "a program on the card found by PATH (/sd/bin/seq, not in /bin)" $S '^9$'
expect "which finds it there" $S '^/sd/bin/seq$'
expect "a program built for another board is refused, with the reason" $S '^/sd/bin/qseq: exec: built for qemu-mps2, this is teensy41$'
expect "... status 126" $S '^foreign status 126$'
# a heap in pieces (docs/handbook.md 5.3c)
if [ "$PS" != 0 ]; then
    expect "heap in pieces: a program with a child process behind its block takes 3 MB in 30 allocations" $S '^chain: 3000000 bytes in 30 allocations$'
    expect "heap in pieces: ... and one allocation of 3 MB" $S '^chain: one allocation of 3000000 bytes, one piece$'
else
    expect "heap in pieces: a program with a child process behind its block takes its allocations from pieces (80 KB in the 704 KB arena)" $S '^chain: 80000 bytes in 2 allocations$'
    expect "heap in pieces: ... and one allocation of 60 KB" $S '^chain: one allocation of 60000 bytes, one piece$'
fi
expect "heap in pieces: ProgArenaFailed counted the 60 MB asked for on purpose and nothing else (no try: system call 521's flag, 533's least size)" $S '^chain: ProgArenaFailed counted 1 refusal\(s\): the 60 MB'
expect "heap in pieces: the block could not grow" $S '^chain: the block cannot grow: the memory behind it is taken$'
expect "heap in pieces: every check of the chain held (status 0): contents, a system call on a piece, every piece given back, too much refused" $S '^wall 0$'
expect "a second shell runs a script of 402 lines (its tokens and syntax nodes all at once)" $S '^deadend 2400$'
if [ "$PS" = 0 ]; then
    W="$(sed -n '/^walls-left$/,/^deadend/p' $S)"
    echo "$W" | grep -qE '^ +[0-9]+ 608a0000 +[0-9]+ ram +ptest$' && ! echo "$W" | grep -qE '^ +[0-9]+ 608[89][0-9a-f]{4} +[0-9]+ ram +ptest$' \
        && ok "the arena of 2026-12-12: 128 KB free at +512 KB, a process behind them at +640 KB" || bad "the walls are not where the test wants them: $(echo "$W" | grep ptest | tr '\n' ';')"
    D="$(sed -n '/^deadend 2400$/,/^after-pieces$/p' $S)"
    echo "$D" | grep -qE '^ +[0-9]+ 60880000 +(1[0-2][0-9]{4}|[0-9]{5}) ram +hamsh$' && ok "... the second shell was put in that dead end (the first gap at 512 KB alignment), its block 128 KB at most" || bad "the second shell is not in the dead end: $(echo "$D" | grep hamsh | tr '\n' ';')"
    echo "$D" | grep -qE '^ +[0-9]+ 608[0-7][0-9a-f]{4} +[0-9]+ ram +hamsh \(piece\)$' && ok "... and ran from there: its arrays in a piece (before 2026-12-14: hamsh: out of memory)" || bad "the second shell has no piece: $(echo "$D" | grep hamsh | tr '\n' ';')"
fi
grep -A1 '^after-pieces$' $S | grep -q '^0$' && ok "heap in pieces: no piece left when the programs have ended" || bad "pieces left: $(grep -A1 '^after-pieces$' $S | tail -1)"
if [ "$PS" != 0 ]; then
    [ "$(grep -A2 '^after-pieces$' $S | sed -n 's/^ProgArenaFailed: *//p')" = 1 ] && ok "ProgArenaFailed counts one refusal: the 60 MB asked for on purpose (a block that cannot grow, a larger piece than there is room for: not counted)" || bad "ProgArenaFailed after the pieces: $(grep -A2 '^after-pieces$' $S | tail -1)"
else
    # (without PSRAM the Python engine of the shell in the dead end asks its
    # second segment for half as much again before it asks for what it
    # needs, and in 704 KB the first is refused: counted, as before)
    echo "[t41mem] info: without PSRAM, after the pieces: $(grep -A2 '^after-pieces$' $S | tail -1)"
fi
expect "system call 531 (the kernel's clock in microseconds) read directly: no error, 50 ms slept reads 45-90 ms, readings within the millisecond (ptest ticks)" $S '^ticks: ok$'
expect "time.ticks_us() and ticks_ms() around time.sleep_ms(50): 45-90 ms apart, and they agree" $S '^slept True True$'
expect "a file that is not a program is refused, with the reason" $S '^/sd/bin/junk: exec: not a 32-bit little-endian ELF file$'
expect "... status 126" $S '^junk status 126$'
expect "a program copied from the card to /tmp runs from there (its code loaded into RAM)" $S '^12$'
expect "installed: cp /bin/uname /sd/bin/myuname; myuname" $S '^Hamnix Micro$'
if [ "$PS" != 0 ]; then
    for l in "made, reads as zeros" "a system call takes the segment's bytes" "/proc/self/mem reads it" "/proc/blocks lists it" \
        "grown, contents kept, new bytes zero" "a vfork child shares it, its exec leaves it" "shrunk where it lies" \
        "more than 64 MB refused" "freed" "gone from /proc/blocks" \
        "placed where it can grow to its reach: 400 KB to 3 MB without moving"; do
        expect "second segment: $l" $S "^seg: $l\$"
    done
    expect "a second shell's Python heap of over 1 MB runs" $S '^big 300000 2100000$'
    # (in its second segment until 2026-12-12; the second shell is now in
    # PSRAM itself, kernel/proc.ad _block_alloc, and its block grows there)
    expect "... which is in PSRAM: the shell's block grown past 1 MB there, or its second segment" $S '^ +[0-9]+ 60[2-7][0-9a-f]{5} +(1[0-9]{6}|[2-9][0-9]{6}) psram hamsh|^ +[0-9]+ 60[2-7][0-9a-f]{5} +[0-9]+ psram hamsh \(seg\)$'
    expect "/proc/prof lists the waits of 20 ms or more: sleep 0.3, its timer (no wait queue), ended by the time-out" $S '^wait (29[5-9]|30[0-9]) tid [0-9]+ wq 00000000 reason 1$'
    expect "/proc/prof: a Python loop sampled at every tick" $S '^prof samples [1-9][0-9]+ in_handlers [0-9]+ lost 0 running 0$'
    top="$(sed -n '/^prof samples/,/^0 0 0$/p' $S | python3 -I tools/prof.py $B/hmicro.elf $T/user/hamsh.elf 2>&1 | sed -n 3p)"
    [[ "$top" == *"hamsh:lib_py_vm__run" ]] && ok "/proc/prof named on the PC (tools/prof.py): most samples in the engine's dispatch loop ($top)" || bad "/proc/prof: the most samples not in hamsh:lib_py_vm__run: $top"
    expect "psram: /proc/meminfo: 7 MB of PSRAM" $S '^ExtRAM: +7168 kB$'
    expect "psram: 6 MB of it program memory" $S '^ExtArena: +6144 kB$'
    expect "psram: a quarter, in whole MB, the kernel's second pool: pipes, 9P messages, files in / (less the heap's own words)" $S '^KernelExt: +102[0-4] kB$'
    expect "psram: free shows the kernel's two pools" $S '^kernel-psram: +102[0-4] +[0-9]+ +[0-9]+$'
    expect "psram: free shows the pools" $S '^psram: +6144 +[0-9]+ +[0-9]+$'
    expect "psram: free: on-chip program memory" $S '^ram: +704 +[0-9]+ +[0-9]+$'
    expect "psram: sort (may grow to 256 KB) is placed in PSRAM" $S '^ +[0-9]+ 60[2-7][0-9a-f]{5} +[0-9]+ psram sort$'
    expect "psram: cat (small) in on-chip RAM" $S '^ +[0-9]+ 60[89a][0-9a-f]{5} +[0-9]+ ram +cat$'
    expect "psram: the shell in on-chip RAM (FASTMEM), at the arena's start" $S '^ +[0-9]+ 60800000 +[0-9]+ ram +hamsh$'
    # (until 2026-12-12 it went to the 512 KB slot at the arena's top, where
    # it could grow to 192 KB and no further: a shell is placed where it can
    # grow to its 448 KB first, kernel/proc.ad _block_alloc)
    expect "psram: a second shell (FASTMEM) where it can grow to its 448 KB: the PSRAM, on-chip RAM having no such place beside the first" $S '^ +[0-9]+ 60[2-7][0-9a-f]{5} +[0-9]+ psram hamsh$'
    expect "psram: /proc/kheap: the external pool" $S '^external: 10[0-9]{5} bytes, free [0-9]+ in [0-9]+ pieces, the largest [0-9]+; files leave 32768$'
    expect "psram: /proc/kheap: a pipe's ring is in the external pool, none of it on-chip" $S '^pipe +0 +[0-9]+ +4112 +1 external$'
    expect "psram: /proc/kheap: the data of files in / is in the external pool, none of it on-chip" $S '^file-data +0 +[0-9]+ +[1-9][0-9]* +[0-9]+ external$'
    expect "psram: /proc/kheap: kernel stacks on-chip only" $S '^kstack +[1-9][0-9]* +[0-9]+ +0 +[0-9]+ on-chip$'
    expect "psram: /proc/kheap: nothing fell back on-chip, no external block freed with interrupts masked" $S '^spilled [0-9]+ bulk-on-chip 0 masked-on-chip [0-9]+ bad-free 0$'
else
    expect "no psram: no Ext lines in /proc/meminfo" $S '^ProgArena: +704 kB$'
    expect "no psram: /proc/kheap: no external pool" $S '^external: none$'
    expect "no psram: /proc/kheap: a pipe's ring is in the kernel heap, as before" $S '^pipe +4112 +[0-9]+ +0 +1 external$'
    expect "no psram: /proc/kheap: the data of files in / is in the kernel heap, as before" $S '^file-data +[1-9][0-9]* +[0-9]+ +0 +[0-9]+ external$'
    expect "no psram: /proc/kheap: nothing counted between the pools" $S '^spilled 0 bulk-on-chip 0 masked-on-chip 0 bad-free 0$'
    grep -q '^ExtRAM:' $S && bad "no psram: an ExtRAM line" || ok "no psram: /proc/meminfo has no ExtRAM line"
    expect "no psram: sort in on-chip RAM" $S '^ +[0-9]+ 60[89a][0-9a-f]{5} +[0-9]+ ram +sort$'
fi
nmark="$(grep -c '^0 0 0$' $S)"
[ "$nmark" = "$m" ] && ok "all $m commands were answered" || bad "$nmark of $m commands answered"
echo "[t41mem] $fails failures"
exit $fails
