#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""swap_card.py BUILD_DIR MACHINE

A card pulled out, put in and changed while the system runs (fs/hvfs.ad
_fat_check; docs/namespaces.md "The card").  Until 2026-12-12 the card was
looked at once, at boot.

The QEMU boards' card is the RAM disk, which models a socket; the test is
the hand (tests/sd/cardsocket.py: the machine's memory written through
QEMU's debugger port while it runs).  A pull is without warning: no halt,
nothing synced; the card is saved as it leaves the socket.  After each
change of the socket the test lets a second of the GUEST's time pass
(`sleep 1` typed at the shell): an empty socket is looked at again no
sooner than a second after it was last found empty, and the shell looks
at /home, which is the card's here, with every line.

Run 1, booted with the build's card (so /home is the card's /sd/home):
  -  a file open for writing and one open for reading; the card pulled
  -  /sd and /home answer "no card in the socket", /dev/sd/ctl says
     "no card", the console said "the card was removed" once; a write to
     the open file fails with an I/O error, the read gives nothing
  -  the pulled card on the PC: what was written before the pull is
     there, fsck.fat finds nothing
  -  ANOTHER card put in (made here with mformat, no home on it): its
     file is read at the first access, /home is on it (made), the old
     open files stay dead, a new file is written
  -  that card changed for the first one with nothing between: the next
     access lists the first card; the second card as it left the socket
     holds its own files and nothing of the first (no stale sector), and
     passes fsck.fat
  -  something that is not a FAT volume put in: said once, /sd refuses;
     then the first card again
Run 2, booted with an EMPTY socket:
  -  /sd is a name already (ls / lists it), /home is memory (the boot line)
  -  a card put in: read at the next access; the console line says /home
     stays in memory until the next boot; a file saved in ~ before is
     still there, and is not on the card
  -  the card pulled, and put in again: its files once more

Exit status 0 if every check passed."""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import runlevel_card as rc  # noqa: E402
import cardsocket as cs  # noqa: E402

B = sys.argv[1]
W = os.path.join(B, "swap-card")
rc.W = W
fails = 0


def check(cond, msg):
    global fails
    print(("[swap] ok: " if cond else "[swap] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def out(o):
    return [l for l in o.split("\n") if l and not l.startswith("hamsh$ ") and l != "0 0 0"]


def mt(*a):
    m = subprocess.run(list(a), capture_output=True, text=True)
    return m.returncode, m.stdout + m.stderr


def fsck(img, what):
    f = shutil.which("fsck.fat") or "/usr/sbin/fsck.fat"
    if not os.path.exists(f):
        print("[swap] info: no fsck.fat on this PC: %s was read with mtools only" % what, flush=True)
        return
    c, o = mt(f, "-n", img)
    bad = [l for l in o.split("\n") if l.strip() and not l.startswith("fsck.fat") and not (l.startswith(img) and "clusters" in l)
           and "Filesystem is FAT32 according to" not in l and "less than the required minimum" not in l and "This may lead to problems" not in l]
    check(c == 0 and not bad, "fsck.fat -n on %s: status 0 and not a word (%r)" % (what, bad))


def settle(r):
    """A second of the guest's time; what the console said meanwhile."""
    return r.sh("sleep 1")


def main():
    os.makedirs(W, exist_ok=True)
    card_a = os.path.join(B, "sd.img")
    card_b = os.path.join(W, "card-b.img")
    a_pulled, b_pulled, a_end = (os.path.join(W, n) for n in ("a-pulled.img", "b-pulled.img", "a-end.img"))
    note = os.path.join(W, "b.txt")
    with open(note, "w") as f:
        f.write("this is card B\n")
    if os.path.exists(card_b):
        os.unlink(card_b)
    c = subprocess.run("truncate -s 2M '%s' && mformat -i '%s' -F -c 1 -v CARDB -N 0b0b0b0b :: && mcopy -i '%s' '%s' ::B.TXT" % (card_b, card_b, card_b, note), shell=True)
    check(c.returncode == 0, "a second card made on the PC (mformat): one file, no home directory")
    junk = os.path.join(W, "not-fat.img")
    with open(junk, "wb") as f:
        f.write(b"\x55" * 4096)

    print("[swap] --- run 1: booted with the build's card", flush=True)
    r = cs.Socket(card_a)
    check("home: /home is /sd/home, on the card" in r.boot, "boot: /home is the card's")
    o = out(r.sh('f = open("/sd/open.txt", "w")')) + out(r.sh('f.write("before the pull\\n")')) + out(r.sh('f.flush()'))
    o += out(r.sh('g = open("/sd/PATTERN.BIN", "rb")')) + out(r.sh('print(len(g.read(64)))')) + out(r.sh("echo saved > ~/kept.txt ; cat /sd/home/kept.txt"))
    check(o == ["16", "64", "saved"], "a file on the card open for writing (16 bytes written), one open for reading (64 read), a file saved in ~ (%r)" % o)
    r.pull(a_pulled)
    t = settle(r)
    o = out(r.sh("ls /sd ; echo a-$status ; cat /sd/README.TXT ; echo b-$status ; cat /dev/sd/ctl ; echo new > /sd/new.txt ; echo c-$status ; mkdir /sd/d ; echo d-$status ; cat ~/kept.txt ; echo e-$status ; ls / | grep -c '^sd$'"))
    check(t.count("sd: the card was removed") == 1 and "sd: the card was removed" not in "\n".join(o),
          "the card pulled: the console says \"sd: the card was removed\" once")
    check("a-0" not in o and "cat: cannot open /sd/README.TXT: no card in the socket" in o and "b-1" in o and "state no card" in o
          and "c-0" not in o and "d-0" not in o and "e-0" not in o and o[-1] == "1",
          "/sd and ~ refuse: cat says \"no card in the socket\", /dev/sd/ctl \"state no card\"; nothing is made; / still lists sd (%r)" % o)
    o = out(r.sh('f.write("after the pull\\n")')) + out(r.sh('print(len(g.read(64)))'))
    check(any("Errno 5" in l for l in o) and o[-1] == "0", "the open files are dead: the write fails with an I/O error (errno 5), the read gives nothing (%r)" % o[-2:])
    c, o = mt("mtype", "-i", a_pulled, "::open.txt")
    c2, o2 = mt("mtype", "-i", a_pulled, "::home/kept.txt")
    check(c == 0 and o == "before the pull\n" and c2 == 0 and o2 == "saved\n", "the pulled card on the PC: open.txt has what was written before the pull, home/kept.txt too (%r, %r)" % (o, o2))
    fsck(a_pulled, "the card as it was pulled (no halt, a file open for writing)")

    r.insert(card_b)
    t = settle(r)
    check(t.count("sd: a card was put in: /sd, and /home on it") == 1 and "removed" not in t, "another card put in: the console says so once, and that /home is on it")
    o = out(r.sh("cat /sd/B.TXT ; ls /sd ; cat /dev/sd/ctl ; ls /sd/README.TXT ; echo f-$status"))
    check(o[:3] == ["this is card B", "B.TXT", "home"] and "state mounted at /sd" in o and "f-0" not in o,
          "its file is read, it has a home directory now, nothing of the first card is listed (%r)" % o)
    o = out(r.sh('f.write("on the wrong card\\n")')) + out(r.sh('print(len(g.read(64)))')) + out(r.sh("f.close()"))
    o2 = out(r.sh("ls /sd ; echo on-b > ~/b-home.txt ; echo second > '/sd/A new file on B.txt' ; cat ~/b-home.txt"))
    check(any("Errno 5" in l for l in o) and "0" in o and "open.txt" not in o2 and o2[-1] == "on-b",
          "the files that were open on the first card stay dead on this one; new files are written, in ~ too (%r)" % o2)

    r.swap(a_pulled, b_pulled)
    t = settle(r)
    o = out(r.sh("ls /sd ; cat /sd/open.txt ~/kept.txt ; cat /sd/B.TXT ; echo g-$status"))
    check(t.count("sd: the card was removed") == 1 and t.count("sd: a card was put in") == 1, "that card changed for the first with nothing between: removed and put in, said once each")
    check(o[:8] == ["README.TXT", "A long file name.text", "DOCS", "PATTERN.BIN", "PY", "home", "open.txt", "before the pull"] and "saved" in o and "g-0" not in o,
          "the first card is listed and read; the second card's file is not there (%r)" % o)
    c, o = mt("mdir", "-b", "-i", b_pulled, "::")
    names = sorted(l.strip() for l in o.split("\n") if l.strip())
    c2, o2 = mt("mtype", "-i", b_pulled, "::home/b-home.txt")
    check(c == 0 and names == sorted(["::/B.TXT", "::/home/", "::/A new file on B.txt"]) and o2 == "on-b\n",
          "the second card as it left the socket (PC, mtools): its own file, home and the new file; nothing of the first card (%r)" % names)
    d = open(b_pulled, "rb").read()
    # (the lines typed are in its home's history file, with \n as two characters; the files' data ends in a line feed)
    check(b"before the pull\n" not in d and b"after the pull\n" not in d and b"on the wrong card\n" not in d and b"put on the FAT32 image by the build" not in d,
          "... and no sector of it holds the first card's data or what the dead file was given")
    fsck(b_pulled, "the second card as it was pulled")

    r.swap(junk)
    t = settle(r)
    o = out(r.sh("cat /sd/README.TXT ; cat /dev/sd/ctl"))
    check(t.count("sd: a card was put in, but it holds no FAT32 volume this system can use") == 1
          and o == ["cat: cannot open /sd/README.TXT: no FAT volume on the card", "sectors 4096", "state no FAT volume"],
          "something that is no FAT volume put in: said once; /sd says \"no FAT volume on the card\" (%r)" % o)
    r.swap(a_pulled)
    settle(r)
    o = out(r.sh("wc -l < /sd/README.TXT ; echo again >> /sd/open.txt ; cat /sd/open.txt"))
    check(o[0].split()[0] == "2" and o[1:] == ["before the pull", "again"], "the first card once more: read and appended to (%r)" % o)
    check(r.end(a_end), "halt; the card saved")
    fsck(a_end, "the first card at the end")

    print("[swap] --- run 2: booted with an empty socket", flush=True)
    r = cs.Socket(cs.empty_image(os.path.join(W, "empty.img")))
    check("home: /home is in memory (no card)" in r.boot, "boot: /home is in memory (no card)")
    o = out(r.sh("ls / | grep -c '^sd$' ; cat /sd/README.TXT ; cat /dev/sd/ctl ; echo ram > ~/in-memory.txt ; cat ~/in-memory.txt"))
    check(o == ["1", "cat: cannot open /sd/README.TXT: no card in the socket", "sectors 4096", "state no card", "ram"],
          "/sd is a name from the boot on; it says \"no card in the socket\"; a file saved in ~ is in memory (%r)" % o)
    # (nothing looks at the socket here until a name on /sd is used: /home is memory)
    r.insert(card_a)
    t = settle(r)
    o = out(r.sh("wc -l < /sd/README.TXT ; cat ~/in-memory.txt ; ls /sd/home ; echo h-$status ; echo late > /sd/late.txt ; cat /sd/late.txt ; cat /proc/mounts | grep -c sd0"))
    check("put in" not in t and o[0] == "sd: a card was put in: /sd (/home stays in memory until the next boot)",
          "a card put in: at the first use of /sd the console says /sd is there and /home stays in memory until the next boot")
    check(o[1].split()[0] == "2" and o[2] == "ram" and "h-0" not in o and o[-2:] == ["late", "1"] and len(o) == 7,
          "the card is read and written at that first use; ~ is still memory and holds the file; the card got no home directory (%r)" % o)
    r.pull(os.path.join(W, "late-pulled.img"))
    settle(r)
    o = out(r.sh("cat /sd/late.txt ; cat ~/in-memory.txt"))
    check(o == ["sd: the card was removed", "cat: cannot open /sd/late.txt: no card in the socket", "ram"], "pulled: said at the next use, /sd refuses, ~ is untouched (%r)" % o)
    r.insert(os.path.join(W, "late-pulled.img"))
    settle(r)
    o = out(r.sh("cat /sd/late.txt"))
    check(o[-1:] == ["late"] and len(o) == 2, "put in again: the file written before the pull is there (%r)" % o)
    r.end()
    fsck(os.path.join(W, "late-pulled.img"), "the card put in after the boot, as it was pulled")
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:
        print("[swap] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in rc.runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
