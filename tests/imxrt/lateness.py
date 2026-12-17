#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""lateness.py PID MAXGAP_MS MAXSTALL_MS: a busy host, on purpose.

Every 0..MAXGAP ms (at random) the emulator PID is stopped (SIGSTOP) for
1..MAXSTALL ms and continued: what a host too busy to run it does to it.
Under -icount sleep=on an idle guest's clock follows the host's, so when it
runs again its clock has jumped on, and the sound model's bit clock, a
periodic timer whose periods ran out meanwhile, has not (kitsys.sh).  Ends
when PID has gone, and always leaves it running.  At the end it prints how
many stalls and how long in all.  tests/imxrt/kitsys.sh runs it with
KITSYS_LATENESS=MAXGAP:MAXSTALL; 40:30 (the emulator stopped about a third
of the time) made the sound checks that were timed by the system's clock
fail every time (2026-12-16)."""
import os
import random
import signal
import sys
import time

pid, gap, most = int(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3])
n, total, stopped = 0, 0.0, False


def cont(*_):
    if stopped:
        try:
            os.kill(pid, signal.SIGCONT)
        except OSError:
            pass
    print("lateness: %d stalls, %.1f s in all" % (n, total))
    sys.exit(0)


signal.signal(signal.SIGTERM, cont)
try:
    while True:
        time.sleep(random.uniform(0, gap) / 1000)
        s = random.uniform(1, most) / 1000
        try:
            stopped = True
            os.kill(pid, signal.SIGSTOP)
        except OSError:
            stopped = False
            break
        time.sleep(s)
        os.kill(pid, signal.SIGCONT)
        stopped = False
        n += 1
        total += s
finally:
    cont()
