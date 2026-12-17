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

Names outside ASCII (2026-12-17), on the same three and the flash's norfs:
the tools make names in UTF-8 (CJK, accents, an emoji), listed whole; 256
bytes of them are refused; ls lists in byte order; a glob's '?' is one
character, and a folder with a name of 200 bytes keeps its globs (they
were refused past 127); Tab completes such names, never to half a
character.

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


def utf(o):
    return lines(o.encode("latin-1").decode("utf-8", "replace"))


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
    # Names outside ASCII (2026-12-17): the system's names are UTF-8 bytes,
    # passed through as they are by the RAM file system, hmfs and norfs, and
    # written as UTF-16 by the card's FAT.  On each: the five tools make a
    # name with accents, CJK and an emoji, listed whole; a name of 256 bytes
    # (128 é) is refused; ls lists in byte order (UTF-8's is the characters'
    # order); a glob's '?' is one character; a name of 200 bytes leaves the
    # folder's globs working
    o = r.sh("mkflashfs -f", 120)
    flash = "/n/flash" if "norfs" in o or "mounted at /n/flash" in o else None
    uni = "\u65e5\u672c\u8a9e Caf\u00e9 \u00fcber \U0001F600 %s.txt"
    for d, what, big in (("/tmp", "the RAM file system", 200), ("/sd", "the card's FAT", 200), ("/n/card", "the card's hmfs", 200), (flash, "the flash's norfs", 0)):
        if d is None:
            check(False, "no /n/flash after mkflashfs -f: %r" % o[-200:])
            continue
        r.sh("mkdir %s/u" % d)
        u = d + "/u"
        good, bad = [], []
        for tool in TOOLS:
            nm = uni % tool if big else "\u00e9t\u00e9 \U0001F600 %s" % tool
            p = u + "/" + nm
            o2 = utf(r.sh(command(tool, u, p) + " ; echo st=$status"))
            ls = utf(r.sh("ls %s" % u))
            if "st=0" in o2 and nm in ls:
                good.append(tool)
            else:
                bad.append("%s: %r" % (tool, [l[-50:] for l in o2[-2:]]))
            r.sh("rm -r '%s' ; rm %s/mvsrc" % (p, u))
        o2 = utf(r.sh("echo x > %s/%s ; echo st=$status" % (u, "\u00e9" * 128)))
        refused = "st=0" not in o2 and any("too long" in l for l in o2)
        names = ["\u00e9t\u00e9", "zebra", "Zebra", "\u65e5\u672c", "caf\u00e9", "cafe", "\u00c9t\u00e9", "\U0001F600"]
        r.sh(" ; ".join("echo %d > '%s/%s'" % (k, u, n) for k, n in enumerate(names) if d != "/sd" or n != "Zebra"))
        if d == "/sd":
            names.remove("Zebra")                   # (FAT ignores the case of ASCII letters: Zebra is zebra)
        ls = [l for l in utf(r.sh("ls %s" % u)) if l in names]
        g = utf(r.sh("echo %s/caf?  ; echo %s/?t? ; echo %s/*\u672c" % (u, u, u)))
        okg = (len(g) >= 3 and sorted(g[0].split()) == sorted(["%s/cafe" % u, "%s/caf\u00e9" % u])
               and sorted(g[1].split()) == sorted(["%s/\u00e9t\u00e9" % u, "%s/\u00c9t\u00e9" % u]) and g[2] == "%s/\u65e5\u672c" % u)
        okl = True
        if big:
            r.sh("touch %s/%s" % (u, "\u65e5" * 66 + "xy"))          # 200 bytes
            g2 = utf(r.sh("echo %s/z* ; echo st=$status" % u))
            okl = g2[:2] == ["%s/zebra" % u, "st=0"]
        check(not bad and refused and ls == sorted(names, key=lambda x: x.encode()) and okg and okl,
              "%s (%s): names in UTF-8 (%s) made by cp, >, touch, mkdir and mv, listed whole; 128 \u00e9 (256 bytes) refused, \"too long\"; ls in byte order %r; '?' is one character (%r)%s%s"
              % (d, what, "200 bytes with CJK, accents, an emoji" if big else "norfs's 63 bytes: accents and an emoji", ls, g[:3],
                 "; a glob in a folder with a name of 200 bytes works" if big else "", "" if not bad else ": " + "; ".join(bad)))
        r.sh("rm -r %s" % u)
    # Tab completion of such names: the common part of two names that
    # differ in an accent ends before that character, not inside it
    r.sh("mkdir /tmp/tc ; touch /tmp/tc/caf\u00e9.txt /tmp/tc/caf\u00e8.txt /tmp/tc/\u65e5\u672c\u8a9e.txt")
    o = utf(r.sh("echo /tmp/tc/caf\t"))
    o2 = utf(r.sh("echo /tmp/tc/\u65e5\t"))
    check("/tmp/tc/caf" in o and not [l for l in o if "\ufffd" in l] and "/tmp/tc/\u65e5\u672c\u8a9e.txt" in o2,
          "Tab: café.txt and cafè.txt complete to \"caf\" (not caf and half an accent); 日 completes to 日本語.txt (%r %r)" % (o[-2:], o2[-1:]))
    r.sh("rm -r /tmp/tc")
    pat = "abcdefghijklmnopqrstuvwxyz0123" * 8
    o = lines(r.sh("echo %s > /tmp/g ; echo %sx >> /tmp/g ; grep -c '^%s$' /tmp/g ; echo st=$status" % (pat, pat, pat)))
    check("1" in o and "st=0" in o, "grep with a pattern of 242 characters: one line matches, status 0 (a pattern of 60 ran grep out of its stack) (%r)" % [l[-60:] for l in o[-2:]])
    r.end()
    print("[names] %d failed" % fails)
    return 1 if fails else 0


sys.exit(main())
