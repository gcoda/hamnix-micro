#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""cli_check.py --elf ELF --img CARD [--machine M] [--sdaddr A] [--cases FILE]

The command line as a demanding Linux user meets it (the QA pass of
2026-12-15): every case of tests/shell/cli_cases.txt is typed at the
shell's prompt in the emulator, and what it printed and its exit status are
compared with what the file says.  The file's lines:

    # text        a comment
    == NAME       the cases below belong to NAME (printed with a failure)
    $ COMMAND     typed at the prompt (one line)
    ? N           the status the command above left in $status (default: not looked at)
    = TEXT        a line of its output is exactly TEXT
    ~ REGEX       REGEX is found in its output (the lines joined by newlines)
    ! REGEX       REGEX is not found in its output
    > N           it printed exactly N lines
    @keys BYTES   send these bytes as they are (a Python bytes literal without
                  the b'': \\x03 is Ctrl-C), with no Enter, and go on
    @until REGEX  wait until REGEX is found in the bytes the terminal was
                  sent since the last $ or @until (^ and $ are a line's;
                  the lines end in \\r\\n; for what @keys typed)

After a "$" line the test types `echo "<<" $status ">>"` and waits for its
answer, so every wait is for something the device prints.  A command that
gives no answer in the time limit fails, is sent Ctrl-C twice, and the
session goes on.  Prints "[cli] ok:" / "[cli] FAIL:" lines and a count;
exit status 1 on any failure.
"""
import ast
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pycompat"))
from qemush import Emu, clean  # noqa: E402

opt = {"elf": None, "img": None, "machine": "mps2-an500", "sdaddr": "0x20200000",
       "cases": os.path.join(HERE, "cli_cases.txt")}
args = sys.argv[1:]
while args:
    a = args.pop(0)
    if a.startswith("--") and a[2:] in opt and args:
        opt[a[2:]] = args.pop(0)
    else:
        sys.exit(__doc__)
if not opt["elf"] or not opt["img"]:
    sys.exit(__doc__)
LIMIT = float(os.environ.get("CLI_LIMIT", "120"))
MARK = rb"<< (\d+) >>\r?\n"
ASK = "echo '<<' $status '>>'"

cases = []          # [group, command, [(kind, text)], line number]
group = ""
for ln, raw in enumerate(open(opt["cases"], encoding="utf-8"), 1):
    line = raw.rstrip("\n")
    if not line.strip() or line.startswith("#"):
        continue
    if line.startswith("== "):
        group = line[3:].strip()
    elif line.startswith("$ "):
        cases.append([group, line[2:], [], ln])
    elif line.startswith("@keys ") or line.startswith("@until "):
        cases.append([group, None, [(line.split(" ", 1)[0], line.split(" ", 1)[1])], ln])
    elif line[:2] in ("? ", "= ", "~ ", "! ", "> ") and cases and cases[-1][1] is not None:
        cases[-1][2].append((line[0], line[2:]))
    else:
        sys.exit("%s:%d: not a line of a case: %r" % (opt["cases"], ln, line))

emu = Emu(opt["elf"], opt["machine"], opt["img"], sdaddr=opt["sdaddr"], icount=True)
if not emu.start():
    print("[cli] FAIL: the shell did not start")
    emu.stop()
    sys.exit(1)

fails = 0
checks = 0
since = len(emu.buf)


def bad(c, what, out=None):
    global fails
    fails += 1
    print("[cli] FAIL: %s (line %d): %s: %s" % (c[0], c[3], c[1], what), flush=True)
    if out is not None:
        for l in out[:25]:
            print("[cli]     | " + l)


nsync = 0


def resync():
    # after a command that did not answer: Ctrl-C, let what was typed ahead
    # run dry, then a line whose answer is nobody else's
    global nsync
    emu.send(b"\x03\x03\r")
    quiet = 0
    while quiet < 20:
        quiet = 0 if emu.pump(0.1) else quiet + 1
    nsync += 1
    p = len(emu.buf)
    emu.send(b"echo sync-%d-ok\r" % nsync)
    emu.wait(rb"sync-%d-ok\r?\n" % nsync, 30, p)
    emu.wait(rb"hamsh\$ $", 5, p)


for c in cases:
    if c[1] is None:
        kind, text = c[2][0]
        if kind == "@keys":
            emu.send(ast.literal_eval("b'" + text + "'"))
        else:
            checks += 1
            if not emu.wait(b"(?m)" + text.encode(), LIMIT, since):
                bad([c[0], "@until " + text, None, c[3]], "not seen", clean(bytes(emu.buf[since:])))
                resync()
            since = len(emu.buf)
        continue
    p0 = len(emu.buf)
    since = p0
    emu.send(c[1].encode() + b"\r")
    if any(k == "@" for k, _ in c[2]):
        continue
    emu.send(ASK.encode() + b"\r")
    m = emu.wait(MARK, LIMIT, p0)
    checks += 1
    if not m:
        bad(c, "no answer in %g s" % LIMIT, clean(bytes(emu.buf[p0:])))
        resync()
        continue
    emu.wait(rb"hamsh\$ $", 5, m.end())
    out = []
    first = True
    for l in clean(bytes(emu.buf[p0:m.start()])):
        # the command as it was echoed (behind a prompt printed before it
        # was typed) and the prompt's lines are not output
        if first and l == c[1].rstrip():
            first = False
            continue
        first = False
        if l.startswith("hamsh$") or l.startswith("> "):
            continue
        out.append(l)
    while out and out[-1] == "":
        out.pop()
    while out and out[0] == "":
        out.pop(0)
    text = "\n".join(out)
    okc = True
    for kind, want in c[2]:
        if kind == "?" and m.group(1).decode() != want.strip():
            okc = False
            bad(c, "status %s, expected %s" % (m.group(1).decode(), want.strip()), out)
        elif kind == "=" and want not in out:
            okc = False
            bad(c, "no line %r" % want, out)
        elif kind == "~" and not re.search(want, text, re.M):
            okc = False
            bad(c, "no match for /%s/" % want, out)
        elif kind == "!" and re.search(want, text, re.M):
            okc = False
            bad(c, "/%s/ is there" % want, out)
        elif kind == ">" and len(out) != int(want):
            okc = False
            bad(c, "%d lines, expected %s" % (len(out), want.strip()), out)
    if okc and os.environ.get("CLI_VERBOSE"):
        print("[cli] ok: %s: %s" % (c[0], c[1]), flush=True)

emu.stop()
print("[cli] %d commands and waits, %d failed" % (checks, fails))
if fails == 0:
    print("[cli] ok: all %d" % checks)
sys.exit(1 if fails else 0)
