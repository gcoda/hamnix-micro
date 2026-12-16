#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""names_test.py BUILD_DIR MACHINE

Long names, through the shell's tools, on every file system of the QEMU
boards (2026-12-16; docs/handbook.md, "How long a name may be"): the RAM
file system (/tmp), the card's FAT (/sd) and the card's hmfs (/n/card).

For a name of 74, 200 and 240 bytes: cp, a redirection, touch, mkdir and mv
end with status 0 and the name is there, whole, with its content; cat of
the directory says it is one.  For a name that makes the path longer than
255 bytes, and for a name of 256 bytes: each of them ends with a status
that is not 0, says "too long", and nothing is made -- no file of the
name's beginning either (the shell cut a redirection's path at 255 bytes
until then and made that file, status 0).  And grep takes a pattern of 240
characters (it ran out of stack at 60).

Prints "[names] ok:" or "[names] FAIL:" per check; exit status 1 on a
failure."""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sd"))
import runlevel_card as rc  # noqa: E402

B = sys.argv[1]
W = os.path.join(B, "names")
rc.W = W
fails = 0
TOOLS = ("cp", "redir", "touch", "mkdir", "mv")


def check(cond, msg):
    global fails
    print(("[names] ok: " if cond else "[names] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def lines(o):
    return [l for l in o.split("\n") if l and not l.startswith("hamsh$ ") and l != "0 0 0"]


def name(tool, n):
    return (tool[0] + "%03d-" % n + "abcdefghijklmnopqrstuvwxyz" * 10)[:n - 4] + ".txt"


def command(tool, d, p):
    if tool == "cp":
        return "cp /tmp/src '%s'" % p
    if tool == "redir":
        return "echo source text > '%s'" % p
    if tool == "touch":
        return "touch '%s'" % p
    if tool == "mkdir":
        return "mkdir '%s'" % p
    return "cp /tmp/src %s/mvsrc ; mv %s/mvsrc '%s'" % (d, d, p)


def main():
    os.makedirs(W, exist_ok=True)
    card = os.path.join(W, "card.img")
    shutil.copy(os.path.join(B, "sd.img"), card)
    r = rc.Run(card)
    o = r.sh("mkhmfs -s 1", 120)
    check("mounted at /n/card" in o, "mkhmfs -s 1: an hmfs at /n/card")
    r.sh("echo source text > /tmp/src")
    for d, what in (("/tmp", "the RAM file system"), ("/sd", "the card's FAT"), ("/n/card", "the card's hmfs")):
        good, bad = [], []
        for n in (74, 200, 240):
            for tool in TOOLS:
                nm = name(tool, n)
                p = d + "/" + nm
                o = lines(r.sh(command(tool, d, p) + " ; echo st=$status"))
                st = [l for l in o if l.startswith("st=")][-1:]
                ls = lines(r.sh("ls %s" % d))
                o2 = lines(r.sh("cat '%s' ; echo cat=$status" % p))
                want = {"cp": "source text", "redir": "source text", "mv": "source text", "touch": None,
                        "mkdir": "cat: %s: is a directory" % p}[tool]
                okc = (want is None and "cat=0" in o2) or (want is not None and want in o2 and ("cat=1" in o2) == (tool == "mkdir"))
                if st == ["st=0"] and nm in ls and okc:
                    good.append("%s %d" % (tool, n))
                else:
                    bad.append("%s %d: %s, listed %s, cat %r" % (tool, n, st, nm in ls, [l[-40:] for l in o2[-2:]]))
                r.sh("rm -r '%s' ; rm %s/mvsrc" % (p, d))
        check(not bad, "%s (%s): names of 74, 200 and 240 bytes made by cp, >, touch, mkdir and mv: status 0, listed whole, the content there, cat of the directory says it is one (%d of 15)%s"
              % (d, what, len(good), "" if not bad else ": " + "; ".join(bad)))
        good, bad = [], []
        for n in (249, 256, 300):
            for tool in TOOLS:
                nm = name(tool, n)
                p = d + "/" + nm
                o = lines(r.sh(command(tool, d, p) + " ; echo st=$status"))
                st = [l for l in o if l.startswith("st=")][-1:]
                said = any("too long" in l for l in o)
                ls = lines(r.sh("ls %s" % d))
                made = [l for l in ls if l.startswith(nm[:12])]
                if st and st != ["st=0"] and said and not made:
                    good.append("%s %d" % (tool, n))
                else:
                    bad.append("%s %d: %s, said 'too long' %s, made %r" % (tool, n, st, said, [m[:16] + "..(%d)" % len(m) for m in made]))
                r.sh("rm -r %s/%s* ; rm %s/mvsrc" % (d, nm[:12], d))
        check(not bad, "%s: names of 249, 256 and 300 bytes (a path of more than 255, or a name of more than 255): each tool ends with a status that is not 0 and says \"too long\"; nothing is made, no cut name either (%d of 15)%s"
              % (d, len(good), "" if not bad else ": " + "; ".join(bad)))
    pat = "abcdefghijklmnopqrstuvwxyz0123" * 8
    o = lines(r.sh("echo %s > /tmp/g ; echo %sx >> /tmp/g ; grep -c '^%s$' /tmp/g ; echo st=$status" % (pat, pat, pat)))
    check("1" in o and "st=0" in o, "grep with a pattern of 242 characters: one line matches, status 0 (a pattern of 60 ran grep out of its stack) (%r)" % [l[-60:] for l in o[-2:]])
    r.end()
    print("[names] %d failed" % fails)
    return 1 if fails else 0


sys.exit(main())
