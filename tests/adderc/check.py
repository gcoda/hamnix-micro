#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""check.py SESSION.out TOOLS NAME... -- the checks of tests/adderc/run.sh on the
transcript drive.py wrote (blocks: `=== command`, what it printed, `--- status N`).

For each NAME, in the order run.sh typed them: NAME.l (the normal toolchain),
NAME.h (adderc on the PC) and /tmp/NAME (adderc on the device) each print
tests/adderc/progs/NAME.expected (its last line is the exit status), adderc on the
device succeeds and its output is byte for byte NAME.h (cmp is silent).
Then each of TOOLS ("wc seq ..."): adderc compiles user/hamnix/TOOL.ad on the
device, and every line it is tried with answers the same with /bin/TOOL and
/tmp/TOOL (output and status; the path of the program itself, where it
prints it, read as TOOL).  Then the benchmark (tests/adderc/bench.ad): the
same lines from both builds.  Then the error messages."""
import re, sys

out, tools, names = sys.argv[1], sys.argv[2].split(), sys.argv[3:]
blocks = []
cur = None
for line in open(out, errors="replace").read().replace("\r", "").split("\n"):
    if line.startswith("=== "):
        cur = [line[4:], [], None]
        blocks.append(cur)
    elif line.startswith("--- ") and cur is not None:
        cur[2] = line[4:]
        cur = None
    elif cur is not None:
        cur[1].append(line)
fails = 0


def ok(m):
    print("ok: " + m)


def bad(m):
    global fails
    fails += 1
    print("FAIL: " + m)


def text(b):
    # the shell echoes the command line first
    lines = [l for l in b[1] if not l.startswith("hamsh$ ")]
    return "\n".join(lines).strip("\n")


def take(prefix):
    while blocks:
        b = blocks.pop(0)
        if b[0].startswith(prefix):
            return b
        bad("unexpected command in the transcript: %r" % b[0])
    bad("no command %r in the transcript" % prefix)
    return None


for n in names:
    exp = open("tests/adderc/progs/%s.expected" % n).read().strip("\n")
    for what, prefix in (("the normal toolchain's", "/sd/adderc/%s.l" % n), ("adderc's (PC)", "/sd/adderc/%s.h" % n)):
        b = take(prefix)
        if b is None:
            continue
        got = text(b) + "\nstatus " + (b[2] or "").replace("status ", "")
        if got == exp:
            ok("%s %s prints what it should" % (what, n))
        else:
            bad("%s %s printed:\n%s\n--- wanted:\n%s" % (what, n, got, exp))
    b = take("adderc ")
    if b is not None:
        if b[2] == "status 0" and text(b) == "":
            ok("adderc on the device compiles %s" % n)
        else:
            bad("adderc on the device compiling %s: %s (%s)" % (n, text(b), b[2]))
    b = take("/tmp/%s" % n)
    if b is not None:
        got = text(b) + "\nstatus " + (b[2] or "").replace("status ", "")
        if got == exp:
            ok("%s compiled on the device prints what it should" % n)
        else:
            bad("%s compiled on the device printed:\n%s\n--- wanted:\n%s" % (n, got, exp))
    b = take("cmp ")
    if b is not None:
        if b[2] == "status 0" and text(b) == "":
            ok("%s from adderc on the device is byte for byte adderc's on the PC" % n)
        else:
            bad("cmp %s: %s (%s)" % (n, text(b), b[2]))
    take("rm ")

take("cd /sd/adderc/src")
for tl in tools:
    b = take("adderc ")
    if b is not None:
        if b[2] == "status 0" and text(b) == "":
            ok("adderc on the device compiles user/hamnix/%s.ad" % tl)
        else:
            bad("adderc on the device compiling %s: %s (%s)" % (tl, text(b), b[2]))
    nsame = 0
    while blocks and not blocks[0][0].startswith("rm "):
        b1 = blocks.pop(0)
        if not blocks:
            bad("%s: the transcript ends early" % tl)
            break
        b2 = blocks.pop(0)
        t1 = text(b1).replace("/bin/" + tl, tl)
        t2 = text(b2).replace("/tmp/" + tl, tl)
        if b1[0].replace("/bin/", "/tmp/") != b2[0]:
            bad("%s: the transcript is out of step at %r" % (tl, b2[0]))
        elif t1 == t2 and b1[2] == b2[2]:
            nsame += 1
        else:
            bad("%s: %r answered\n%s (%s)\nbut /bin's\n%s (%s)" % (tl, b2[0], t2, b2[2], t1, b1[2]))
    if nsame > 0:
        ok("%s compiled on the device answers as /bin/%s on %d lines" % (tl, tl, nsame))
    take("rm ")
take("cd /")
# the benchmark: the same lines from the normal toolchain's program and from
# the one adderc made here
b = take("adderc /sd/adderc/bench.ad")
if b is not None:
    if b[2] == "status 0" and text(b) == "":
        ok("adderc on the device compiles the benchmark")
    else:
        bad("adderc on the device compiling the benchmark: %s (%s)" % (text(b), b[2]))
b1 = take("/sd/adderc/bench.l")
b2 = take("/tmp/bench")
if b1 is not None and b2 is not None:
    if len(text(b1).split("\n")) == 9 and text(b1) == text(b2) and b1[2] == b2[2] == "status 0":
        ok("the benchmark compiled on the device prints the normal toolchain's 9 lines")
    else:
        bad("the benchmark: adderc's printed\n%s (%s)\nthe normal toolchain's\n%s (%s)" % (text(b2), b2[2], text(b1), b1[2]))
take("rm ")
for _ in range(3):
    take("echo ")
b = take("adderc /tmp/bad.ad")
if b is not None:
    if text(b) == "/tmp/bad.ad:3: error: parse error" and b[2] == "status 1":
        ok("a syntax error: '/tmp/bad.ad:3: error: parse error', status 1")
    else:
        bad("a syntax error gave %r (%s)" % (text(b), b[2]))
for _ in range(2):
    take("echo ")
b = take("adderc /tmp/bad2.ad")
if b is not None:
    want = "/tmp/bad2.ad:2: error: no such function (not in the program, its imports or the run-time): nosuch"
    if text(b) == want and b[2] == "status 1":
        ok("an unknown function: " + want)
    else:
        bad("an unknown function gave %r (%s)" % (text(b), b[2]))
b = take("adderc -v /tmp/bad2")
if b is not None:
    if text(b) == "adderc: give the output's name with -o" and b[2] == "status 2":
        ok("no -o for a name without .ad: said so")
    else:
        bad("no -o: %r (%s)" % (text(b), b[2]))
if blocks:
    bad("%d commands more than checked: %r" % (len(blocks), blocks[0][0]))
print("%d failure(s)" % fails)
sys.exit(1 if fails else 0)
