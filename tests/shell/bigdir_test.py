#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""bigdir_test.py BUILD_DIR MACHINE

A directory with more names than the kernel, or a tool, holds at once
(2026-12-16; docs/handbook.md, "How large a directory may be"): until then
the kernel cut every listing at 8 KB of names, and `ls`, `cp -r`, a 9P
client of exportfs and the PC over MTP were shown the beginning of a large
directory as if it were all of it.

On the RAM file system (/tmp, 900 names of 93 bytes: 84 KB, more than `ls`
sorts at once), the card's FAT (/sd, 1000 files) and the card's hmfs
(/n/card, 1000 files):

  ls           every name, once, in order; -r in the reverse order; -U and
               -l every name
  the shell    a glob, os.listdir, tab completion
  cp -r, rm -r the whole directory copied and removed
  9P           the directory mounted from exportfs lists every name
  a union      a name two members have is listed once

and cp -r says what it does not copy (a directory more than 8 deep) and
ends with status 1.

Prints "[bigdir] ok:" or "[bigdir] FAIL:" per check; exit status 1 on a
failure."""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sd"))
import runlevel_card as rc  # noqa: E402

B = sys.argv[1]
W = os.path.join(B, "bigdir")
rc.W = W
fails = 0
LONG = "-a-name-that-is-long-enough-to-need-more-than-the-memory-ls-has-for-names-0123456789.txt"


def check(cond, msg):
    global fails
    print(("[bigdir] ok: " if cond else "[bigdir] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def lines(o):
    return [l for l in o.split("\n") if l and "\x1b[K" not in l and not l.startswith("hamsh$ ") and l != "0 0 0"]


def val(o, key):
    for l in lines(o):
        if l.startswith(key + "="):
            return l[len(key) + 1:]
    return None


def listing(r, d, n, what, first, last):
    o = r.sh("ls %s > /tmp/l1 ; echo st=$status ; wc -l < /tmp/l1 ; sort /tmp/l1 > /tmp/l2 ; cmp /tmp/l1 /tmp/l2 ; echo same=$status ; "
             "sort -u /tmp/l1 | wc -l ; head -1 /tmp/l1 ; tail -1 /tmp/l1" % d, 300)
    ls = lines(o)
    check(val(o, "st") == "0" and ls.count(str(n)) == 2 and val(o, "same") == "0" and first in ls and last in ls,
          "%s: ls lists the %d names, each once, in order, status 0 (%r)" % (what, n, [l[-24:] for l in ls]))
    o = r.sh("ls -r %s > /tmp/l1 ; sort -r /tmp/l2 > /tmp/l3 ; cmp /tmp/l1 /tmp/l3 ; echo same=$status ; ls -U %s | wc -l ; ls -l %s | wc -l" % (d, d, d), 300)
    ls = lines(o)
    check(val(o, "same") == "0" and ls.count(str(n)) == 2,
          "%s: ls -r is the same list reversed; ls -U and ls -l have %d lines too (%r)" % (what, n, ls[-3:]))
    r.sh("rm /tmp/l1 /tmp/l2 /tmp/l3")


def main():
    os.makedirs(W, exist_ok=True)
    card = os.path.join(W, "card.img")
    shutil.copy(os.path.join(B, "sd.img"), card)
    r = rc.Run(card)
    o = r.sh("mkhmfs -s 1", 120)
    check("mounted at /n/card" in o, "mkhmfs -s 1: an hmfs at /n/card")
    r.sh("mkdir /tmp/big /sd/big /n/card/big ; s = \"%s\"" % LONG)
    r.sh("for i in range(900): { touch /tmp/big/${\"%04d\" % ((i * 7919) % 900)}$s }", 600)
    r.sh("for i in range(1000): { touch /sd/big/f$i.txt }", 900)
    r.sh("for i in range(1000): { touch /n/card/big/f$i.txt }", 900)
    listing(r, "/tmp/big", 900, "the RAM file system, 900 names of 93 bytes", "0000" + LONG, "0899" + LONG)
    listing(r, "/sd/big", 1000, "the card's FAT, 1000 files", "f0.txt", "f999.txt")
    listing(r, "/n/card/big", 1000, "the card's hmfs, 1000 files", "f0.txt", "f999.txt")

    o = r.sh("import os ; echo /sd/big/* > /tmp/g ; wc -w < /tmp/g ; echo /n/card/big/f9* > /tmp/g ; wc -w < /tmp/g ; rm /tmp/g ; print(len(os.listdir(\"/sd/big\")), len(os.listdir(\"/tmp/big\")))", 300)
    ls = lines(o)
    check("1000" in ls and "111" in ls and "1000 900" in ls, "the shell: a glob of the 1000 names, of the 111 that start with f9, os.listdir of 1000 and of 900 (%r)" % ls[-3:])
    r.tr.write(b"echo /sd/big/f998\t\r")
    o = r.sh("true")
    check("/sd/big/f998.txt" in lines(o), "the shell: Tab completes a name near the end of the 1000 (%r)" % lines(o)[-2:])

    o = r.sh("cp -r /sd/big /n/card/copy ; echo st=$status ; ls /n/card/copy | wc -l", 900)
    check(val(o, "st") == "0" and "1000" in lines(o), "cp -r of the 1000 files from the FAT to the hmfs: status 0, 1000 names there (%r)" % lines(o)[-2:])
    o = r.sh("rm -r /n/card/copy ; echo st=$status ; ls /n/card", 900)
    check(val(o, "st") == "0" and "copy" not in lines(o) and "big" in lines(o), "rm -r of the copy: status 0, gone (%r)" % lines(o)[-3:])
    o = r.sh("mkdir /tmp/d ; p = \"/tmp/d\" ; for i in range(10): { p = p + \"/\" + str(i) ; mkdir $p } ; touch $p/deep ; touch /tmp/d/0/near ; "
             "cp -r /tmp/d /tmp/e ; echo st=$status ; ls /tmp/e/0 ; rm -r /tmp/d /tmp/e", 120)
    ls = lines(o)
    check(val(o, "st") == "1" and any("not copied: more than 8 directories deep" in l for l in ls) and "near" in ls,
          "cp -r of a tree 10 directories deep: what is below the eighth is named as not copied, status 1; the rest is copied (%r)" % [l[-70:] for l in ls[-4:]])

    r.sh("exportfs -s big /sd/big &")
    o = r.sh("mount /srv/big /n/big ; ls /n/big > /tmp/l1 ; echo st=$status ; wc -l < /tmp/l1 ; sort -u /tmp/l1 | wc -l ; tail -1 /tmp/l1 ; unmount /n/big ; rm /srv/big /tmp/l1", 600)
    ls = lines(o)
    check(val(o, "st") == "0" and ls.count("1000") == 2 and "f999.txt" in ls, "9P: the FAT directory served by exportfs and mounted: ls lists the 1000 names, each once (%r)" % ls[-4:])

    o = r.sh("mkdir /tmp/u ; touch /tmp/u/extra /tmp/u/f7.txt ; bind -a /n/card/big /sd/big ; bind -a /tmp/u /sd/big ; ls /sd/big > /tmp/l1 ; wc -l < /tmp/l1 ; "
             "sort -u /tmp/l1 | wc -l ; grep -c extra /tmp/l1 ; unmount /sd/big ; ls /sd/big | wc -l", 900)
    ls = lines(o)
    check(ls.count("1001") == 2 and "1" in ls and "1000" in ls,
          "a union of the FAT directory, the hmfs directory with the same 1000 names and a third with one name more: 1001 names, each once (%r)" % ls[-4:])
    r.end()
    print("[bigdir] %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:           # a run that did not answer
        print("[bigdir] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in rc.runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
