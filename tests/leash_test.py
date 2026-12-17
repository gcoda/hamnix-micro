#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""leash_test.py BUILD: the emulators of the tests die with their driver.

Every test that starts QEMU (or the USB host's stand-in, which starts one)
starts it through `setpriv --pdeathsig TERM`: the kernel sends the emulator
SIGTERM when the process that started it ends, however it ends (killed with
SIGKILL, or by a `timeout` around it).  Before 2026-12-16 an emulator outlived
a killed driver: one on a pipe or a FIFO waits for input for ever, and 39 of
them were found running, some for two days, after test loops had been
stopped.  For a bash driver the leash is put before its `timeout`, which
passes the SIGTERM on to QEMU.

Checked here:
  * every place in tests/ that starts an emulator has the leash (a new one
    without it fails this check)
  * a Python driver (tests/shell/diff/drive.py) and a bash driver
    (tests/flash/run.sh, QEMU behind `timeout`) killed with SIGKILL while
    their QEMU runs: the QEMU is gone within 5 s
  * the same bash driver with the leash taken out: its QEMU is still there
    after the driver is killed (the check above can fail; that QEMU is then
    ended by this test, by its PID)
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
fails = 0
LEASH = "setpriv --pdeathsig TERM"


def ok(m):
    print("[leash] ok: " + m)


def bad(m):
    global fails
    fails += 1
    print("[leash] FAIL: " + m)


# ---- every launch has the leash ---------------------------------------
# the emulator at a command's start in a shell script (after `timeout N`, or
# first on the line), or as the first word of an argument list in Python
SH = re.compile(r'(^\s*|[;&|]\s*|\btimeout\s+\d+\s+)("\$QEMU"|"\$\{QEMU[^"]*\}"|\$QEMU\b|qemu-system-[a-z0-9]+)(\s)')
SH_STR = re.compile(r'"\$QEMU \$QFLAGS')        # a command line handed to a Python driver as a string
PY = re.compile(r'\[\s*(?:"setpriv", "--pdeathsig", "TERM",\s*)?(os\.environ\.get\("(QEMU|QEMU_A7|T41USB_QEMU)"[^)]*\)|QEMU|self\.qemu|RENODE)\s*,')


def lint():
    missing, n = [], 0
    for top, _, files in os.walk(os.path.join(ROOT, "tests")):
        for f in files:
            p = os.path.join(top, f)
            if not (f.endswith(".sh") or f.endswith(".py")) or f == "leash_test.py":
                continue
            for i, line in enumerate(open(p, errors="replace"), 1):
                s = line.strip()
                if s.startswith("#"):
                    continue
                if f.endswith(".sh") and (SH.search(line) or SH_STR.search(line)) or PY.search(line):
                    # (a Python list in a shell script's here-document counts as Python)
                    if "=" in s.split("qemu")[0] and not PY.search(line) and not SH_STR.search(line) and "timeout" not in s:
                        continue                # QEMU="${QEMU:-qemu-system-arm}": a setting, not a start
                    n += 1
                    if "pdeathsig" not in line:
                        missing.append("%s:%d" % (os.path.relpath(p, ROOT), i))
    if n >= 20 and not missing:
        ok("every one of the %d places in tests/ that starts an emulator starts it with `%s`" % (n, LEASH))
    else:
        bad("emulators started without `%s` (%d places found): %s" % (LEASH, n, " ".join(missing) or "too few places found"))


# ---- a killed driver takes its QEMU with it -----------------------------
def qemus(mark):
    """PIDs of the QEMUs whose command line names `mark` (a directory of this test's own)."""
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            a = open("/proc/%s/cmdline" % d, "rb").read().split(b"\0")
        except OSError:
            continue
        if a and os.path.basename(a[0]).startswith(b"qemu-system") and any(mark.encode() in x for x in a):
            out.append(int(d))
    return out


def run_and_kill(argv, mark, cwd, what, leashed=True):
    drv = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           start_new_session=True)
    t0 = time.monotonic()
    q = []
    while time.monotonic() - t0 < 60 and not q and drv.poll() is None:
        time.sleep(0.1)
        q = qemus(mark)
    if not q:
        drv.kill()
        drv.wait()
        bad("%s: its QEMU never started" % what)
        return
    time.sleep(0.5)                     # QEMU running, its driver in the middle of its work
    drv.send_signal(signal.SIGKILL)
    drv.wait()
    t0 = time.monotonic()
    left = q
    while time.monotonic() - t0 < 5 and left:
        time.sleep(0.1)
        left = [p for p in q if p in qemus(mark)]
    if leashed:
        if left:
            bad("%s killed (SIGKILL): its QEMU %s is still running 5 s later" % (what, left))
        else:
            ok("%s killed (SIGKILL) while its QEMU ran: the QEMU (pid %s) ended %.1f s later" % (what, q[0], time.monotonic() - t0))
    else:
        if left:
            ok("%s without the leash, killed: its QEMU (pid %s) is still there (so the check above can fail)" % (what, left[0]))
        else:
            bad("%s without the leash: its QEMU ended with the driver anyway (the check proves nothing)" % what)
    for p in left:
        try:
            os.kill(p, signal.SIGKILL)  # this test's own QEMU, by its PID
        except OSError:
            pass


def main(argv):
    b = os.path.abspath(argv[0] if argv else os.path.join(ROOT, "build"))
    lint()
    w = tempfile.mkdtemp(prefix="leash-", dir=b)
    try:
        # the Python driver: drive.py, the shell on a pipe, a session that waits
        shutil.copy(os.path.join(b, "hmicro.elf"), os.path.join(w, "hmicro.elf"))
        with open(os.path.join(w, "wait.ses"), "w") as f:
            f.write("sleep 60\n")
        run_and_kill([sys.executable, "-I", os.path.join(ROOT, "tests/shell/diff/drive.py"), "--qemu", os.path.join(w, "hmicro.elf"),
                      os.path.join(w, "wait.ses"), os.path.join(w, "drive.out")], w, ROOT, "tests/shell/diff/drive.py (Python)")
        # the bash driver: flash/run.sh, QEMU behind `timeout 900`
        shutil.copy(os.path.join(b, "fstest.elf"), os.path.join(w, "fstest.elf"))
        run_and_kill(["bash", os.path.join(ROOT, "tests/flash/run.sh"), w], w, ROOT, "tests/flash/run.sh (bash, QEMU behind timeout)")
        # ... and the same without the leash
        src = open(os.path.join(ROOT, "tests/flash/run.sh")).read()
        if LEASH + " " not in src:
            bad("tests/flash/run.sh has no `%s` to take out" % LEASH)
        else:
            os.makedirs(os.path.join(w, "tests/flash"))
            with open(os.path.join(w, "tests/flash/run.sh"), "w") as f:
                f.write(src.replace(LEASH + " ", ""))
            run_and_kill(["bash", os.path.join(w, "tests/flash/run.sh"), w], w, ROOT, "tests/flash/run.sh (bash)", leashed=False)
    finally:
        for p in qemus(w):
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        shutil.rmtree(w, ignore_errors=True)
    print("[leash] %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
