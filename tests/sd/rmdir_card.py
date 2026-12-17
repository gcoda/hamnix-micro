#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""rmdir_card.py BUILD_DIR MACHINE

Directories removed on the card, and the card's count of free clusters kept
(fs/fat.ad: fat_rmdir, FSInfo; user/hamnix/rm.ad: -r, -f; user/progs/rmdir.ad).
Until 2026-12-12 nothing could remove a folder on the card, and every card
the device had written failed a PC's fsck with "free cluster summary wrong".

One emulator run on the build's card (the QEMU boards' card is a FAT image
in RAM, as tests/sd/runlevel_card.py), then the saved card on the PC:

  -  rmdir: an empty directory (8.3 name, long name, nested); refused: one
     that holds something, a file, a name that is not there, the card's
     root; rm on a directory that holds something says to use -r
  -  rm -r: a tree three levels deep with long names and forty files (more
     than one listing buffer holds); rm -rf of a name that is not there;
     the same tree removed from memory (/tmp), where rm -r is new too
  -  a directory made, filled past its first cluster, emptied and removed:
     its clusters are free again (the count before and after)
  -  the card filled until a write is refused, then emptied
  -  on the PC: the names are gone (mtools), the FSInfo sector's count is
     the number of free entries in the FAT (counted here), fsck.fat -n
     finds nothing at all
  -  df (2026-12-16): the card's size and free bytes, and the memory file
     system's; a card whose FSInfo does not know its count: counted

Exit status 0 if every check passed."""
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import runlevel_card as rc  # noqa: E402

B = sys.argv[1]
W = os.path.join(B, "rmdir-card")
rc.W = W
fails = 0


def check(cond, msg):
    global fails
    print(("[rmdir] ok: " if cond else "[rmdir] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def out(o):
    return [l for l in o.split("\n") if l and not l.startswith("hamsh$ ") and l != "0 0 0"]


def mt(*a):
    m = subprocess.run(list(a), capture_output=True, text=True)
    return m.returncode, m.stdout + m.stderr


def fsinfo(img):
    """(free count in the FSInfo sector, free entries counted in the FAT, next-free hint, clusters)."""
    d = open(img, "rb").read()
    spc, rsvd, nfats = d[13], struct.unpack_from("<H", d, 14)[0], d[16]
    total = struct.unpack_from("<H", d, 19)[0] or struct.unpack_from("<I", d, 32)[0]
    spf, info = struct.unpack_from("<I", d, 36)[0], struct.unpack_from("<H", d, 48)[0]
    clusters = (total - rsvd - nfats * spf) // spc
    fat = d[rsvd * 512:(rsvd + spf) * 512]
    free = sum(1 for c in range(2, clusters + 2) if struct.unpack_from("<I", fat, c * 4)[0] & 0x0FFFFFFF == 0)
    s = d[info * 512:(info + 1) * 512]
    ok = struct.unpack_from("<I", s, 0)[0] == 0x41615252 and struct.unpack_from("<I", s, 484)[0] == 0x61417272
    return (struct.unpack_from("<I", s, 488)[0] if ok else None), free, struct.unpack_from("<I", s, 492)[0], clusters


def fsck(img, what):
    f = shutil.which("fsck.fat") or "/usr/sbin/fsck.fat"
    if not os.path.exists(f):
        print("[rmdir] info: no fsck.fat on this PC: %s was checked with mtools and the FAT count only" % what, flush=True)
        return
    c, o = mt(f, "-n", img)
    # (the test card is smaller than FAT32's minimum, which fsck.fat says in three lines of every such card)
    bad = [l for l in o.split("\n") if l.strip() and not l.startswith("fsck.fat") and not (l.startswith(img) and "clusters" in l)
           and "Filesystem is FAT32 according to" not in l and "less than the required minimum" not in l and "This may lead to problems" not in l]
    check(c == 0 and not bad, "fsck.fat -n on %s: status 0 and not a word (the free-cluster summary is right) (%r)" % (what, bad))


def main():
    os.makedirs(W, exist_ok=True)
    card0, card1 = os.path.join(B, "sd.img"), os.path.join(W, "card-after.img")
    f0 = fsinfo(card0)
    check(f0[0] == f0[1], "the build's card (mformat): its FSInfo count is the FAT's free entries (%r)" % (f0,))

    r = rc.Run(card0)
    # df (2026-12-16): /proc/mounts has each file system's size and free
    # bytes; the card's are its clusters and the FSInfo count
    spc = open(card0, "rb").read()[13] * 512
    # (the boot makes /sd/home and its history file: a few clusters fewer)
    o = out(r.sh("cat /proc/mounts | grep sd0 ; df | grep -e sd0 -e tmpfs ; df -h | grep sd0"))
    w = o[0].split() if o else []
    fr = int(w[5]) // spc if len(w) == 6 and w[5].isdigit() else -1
    check(len(o) == 4 and w[4] == str(f0[3] * spc) and f0[1] - 8 <= fr <= f0[1]
          and o[2].split()[:5] == ["sd0", "vfat", str((f0[3] * spc + 1023) // 1024), str(((f0[3] - fr) * spc + 1023) // 1024), str((fr * spc + 1023) // 1024)]
          and o[2].endswith("% /sd") and o[3].split()[2].endswith("M"),
          "df: the card's size, used and free in 1K blocks are its clusters and its FSInfo count (%d of %d free; %d on the PC); -h with a unit (%r)" % (fr, f0[3], f0[1], o))
    o = out(r.sh("df | grep tmpfs ; x = 'y' * 100000 ; echo $x > /tmp/big ; df | grep tmpfs ; rm /tmp/big"))
    u = [int(l.split()[3]) for l in o if l.startswith("tmpfs")]
    check(len(u) == 2 and u[1] - u[0] >= 97 and o[0].split()[1:3] != ["-", "-"],
          "df: memory's file system (/): a file of 100,000 bytes adds as much to its used column (%r)" % o)
    # /proc/mounts is the reader's namespace (2026-12-17): /srv, a 9P mount,
    # a bind, an unmount, more binds than the old fixed list's eight lines;
    # df shows a 9P mount and /srv with "-", leaves binds of parts out but
    # for -a
    o = out(r.sh("mkdir /tmp/ex /tmp/b ; echo hi > /tmp/ex/f ; exportfs -s ex /tmp/ex &"))
    o = out(r.sh("sleep 1 ; mount /srv/ex /n/ex ; cat /n/ex/f ; bind /tmp/ex /tmp/b ; cat /proc/mounts"))
    mp = {l.split()[1]: l.split() for l in o if len(l.split()) == 6}
    check(o[:1] == ["hi"] and mp.get("/n/ex", [])[:6] == ["/srv/ex", "/n/ex", "9p", "rw", "-", "-"]
          and mp.get("/srv", [])[:6] == ["srv", "/srv", "srv", "rw", "-", "-"]
          and mp.get("/tmp/b", [])[:3] == ["#t/tmp/ex", "/tmp/b", "tmpfs"] and mp.get("/tmp/b", ["x"] * 6)[4].isdigit()
          and mp.get("/sd", [])[:3] == ["sd0", "/sd", "vfat"] and mp.get("/", [])[:3] == ["tmpfs", "/", "tmpfs"]
          and mp.get("/bin", [])[2:6] == ["romfs", "ro", "-", "-"],
          "/proc/mounts: the 9P mount (/srv/ex, 9p, - -), /srv, a bind of a part of the memory file system (its source, its sizes), / /sd /bin (%r)" % o)
    o = out(r.sh("df ; echo a-a ; df -a"))
    a = o.index("a-a") if "a-a" in o else len(o)
    d, da = o[:a], o[a + 1:]
    check(any(l.split() == ["/srv/ex", "9p", "-", "-", "-", "-", "/n/ex"] for l in d) and any(l.split() == ["srv", "srv", "-", "-", "-", "-", "/srv"] for l in d)
          and not any(l.startswith("#") for l in d) and any(l.startswith("#t/tmp/ex") and l.endswith("/tmp/b") for l in da)
          and len(da) > len(d),
          "df: the 9P mount and /srv with '-'; binds of parts of a server only with -a (%r)" % o)
    o = out(r.sh("unmount /n/ex ; grep -c /n/ex /proc/mounts ; for i in range(40): { mkdir /tmp/m$i ; bind /tmp/ex /tmp/m$i } ; wc -l < /proc/mounts ; df -a | grep -c /tmp/m ; tail -1 /proc/mounts"))
    check(len(o) == 4 and o[0] == "0" and o[1].isdigit() and int(o[1]) >= 48 and o[2] == "40" and o[3].split()[:2] == ["#t/tmp/ex", "/tmp/m39"],
          "unmount takes its line away; 40 binds more: every one a line of /proc/mounts and of df -a (the list had 8 at most) (%r)" % o)
    o = out(r.sh("mkdir /sd/E1 '/sd/An empty folder' /sd/E1/in ; rmdir /sd/E1/in ; echo a-$status ; rmdir /sd/E1 '/sd/An empty folder' ; echo b-$status ; ls /sd | grep -c -i -e E1 -e empty"))
    check(o == ["a-0", "b-0", "0"], "rmdir: a nested empty directory, then its parent and one with a long name; the card lists none of them (%r)" % o)
    o = out(r.sh("mkdir /sd/full ; echo x > /sd/full/f ; rmdir /sd/full ; echo c-$status ; rm /sd/full ; echo d-$status ; ls /sd/full"))
    check(o == ["rmdir: /sd/full: directory not empty", "c-1",
                "rm: cannot remove /sd/full: directory not empty (rm -r removes it and what is in it)", "d-1", "f"],
          "a directory that holds a file: rmdir and rm refuse and say why, the file is there (%r)" % o)
    o = out(r.sh("rmdir /sd/README.TXT ; echo e-$status ; rmdir /sd/none ; echo f-$status ; rmdir /sd ; echo g-$status ; rm -r /sd ; echo h-$status ; wc -l < /sd/README.TXT"))
    check(len(o) == 9 and o[0] == "rmdir: /sd/README.TXT: not a directory" and o[2] == "rmdir: /sd/none: no such directory"
          and [o[1], o[3], o[5], o[7]] == ["e-1", "f-1", "g-1", "h-1"] and o[8].split()[0] == "2",
          "rmdir of a file, of a name that is not there, of the card's root, rm -r of the root: refused, nothing touched (%r)" % o)
    mk = ("mkdir /sd/tree '/sd/tree/Second level, long' '/sd/tree/Second level, long/third' /sd/tree/side ; "
          "for i in range(40): { echo $i > \"/sd/tree/Second level, long/A file with a long name $i.text\" } ; "
          "echo t > /sd/tree/top.txt ; echo d > '/sd/tree/Second level, long/third/deep.txt' ; echo s > /sd/tree/side/s ; "
          "ls '/sd/tree/Second level, long' | wc -l")
    o = out(r.sh(mk, 120))
    check(o[-1].split()[0] == "41", "a tree made on the card: three levels, long names, forty files in one directory (%r)" % o[-1:])
    o = out(r.sh("rm -r /sd/tree ; echo i-$status ; ls /sd/tree ; rm -rf /sd/none /sd/full ; echo j-$status ; rm -r /sd/none ; echo k-$status ; ls /sd", 120))
    check(o[0] == "i-0" and "j-0" in o and "k-1" in o and o[-6:] == ["A long file name.text", "DOCS", "PATTERN.BIN", "PY", "README.TXT", "home"],
          "rm -r removes the tree; rm -rf a name that is not there (no word, status 0) and the directory with a file; "
          "rm -r of a missing name fails; the card lists what it had (%r)" % o)
    o = out(r.sh("mkdir /tmp/tree /tmp/tree/a /tmp/tree/a/b ; echo 1 > /tmp/tree/a/b/f ; echo 2 > /tmp/tree/g ; rm /tmp/tree ; echo l-$status ; rm -r /tmp/tree/ ; echo m-$status ; ls /tmp/tree", 60))
    check("l-1" in o and "m-0" in o and not any(l in ("a", "g") for l in o), "the same in memory (/tmp): rm refuses a directory that holds something, rm -r removes it (%r)" % o)
    # a directory longer than one cluster (512 bytes: 16 entries), emptied and removed
    o = out(r.sh("mkdir /sd/big ; for i in range(40): { echo $i > /sd/big/F$i.TXT } ; ls /sd/big | wc -l ; rm -r /sd/big ; echo n-$status ; mkdir /sd/big ; ls /sd/big | wc -l ; rmdir /sd/big ; echo o-$status", 120))
    check(len(o) == 4 and o[0].split()[0] == "40" and o[1] == "n-0" and o[2].split()[0] == "0" and o[3] == "o-0",
          "a directory of forty files (three clusters) removed; a new one of the same name is empty (%r)" % o)
    # the card filled, then emptied
    o = out(r.sh("mkdir /sd/fill ; for i in range(60): { cp /sd/PATTERN.BIN /sd/fill/P$i.BIN } ; echo copies-$(ls /sd/fill | wc -l) ; cp /sd/PATTERN.BIN /sd/fill/more.bin ; echo p-$status", 600))
    n = [l for l in o if l.startswith("copies-")]
    check(len(n) == 1 and 30 < int(n[0][7:].split()[0]) < 60 and "p-0" not in o and any("cp:" in l for l in o),
          "the card filled with copies of a 40,000-byte file until cp fails (%s files); one more is refused" % (n and n[0][7:].split()[0]))
    o = out(r.sh("cmp /sd/PATTERN.BIN /sd/fill/P7.BIN ; echo q-$status ; rm -r /sd/fill ; echo r-$status ; cp /sd/PATTERN.BIN /sd/AGAIN.BIN ; cmp /sd/PATTERN.BIN /sd/AGAIN.BIN ; echo s-$status ; rm /sd/AGAIN.BIN", 600))
    check(o == ["q-0", "r-0", "s-0"], "a copy made before the card was full is whole; rm -r frees the card; a file written after it is whole (%r)" % o)
    check(r.end(card1), "halt; the card's sectors saved from the emulator")

    c, o = mt("mdir", "-b", "-i", card1, "::")
    names = sorted(l.strip() for l in o.split("\n") if l.strip())
    check(c == 0 and names == sorted(["::/README.TXT", "::/A long file name.text", "::/DOCS/", "::/PATTERN.BIN", "::/PY/", "::/home/"]),
          "the saved card on the PC (mtools): the top directory holds what the build put there and home, nothing else (%r)" % names)
    f1 = fsinfo(card1)
    check(f1[0] == f1[1], "... its FSInfo count (%r) is the number of free entries in the FAT (%r)" % (f1[0], f1[1]))
    # home and its history file (this session's long lines) are new: a few clusters
    check(0 <= f0[1] - f1[1] <= 8, "... and everything the test made is free again: %d clusters free before, %d after (home and the history file)" % (f0[1], f1[1]))
    check(2 <= f1[2] < f1[3] + 2, "... the hint for the next free cluster is a cluster of the volume (%d)" % f1[2])
    fsck(card1, "the saved card")

    # a card whose FSInfo sector does not know its count (0xFFFFFFFF): df
    # counts the FAT's free entries once, and the count follows from then on
    card2 = os.path.join(W, "card-nocount.img")
    shutil.copy(card0, card2)
    with open(card2, "r+b") as f:
        d = f.read(512)
        info = struct.unpack_from("<H", d, 48)[0]
        f.seek(info * 512 + 488)
        f.write(struct.pack("<I", 0xFFFFFFFF))
    r = rc.Run(card2)
    o = out(r.sh("cat /proc/mounts | grep sd0 ; cp /sd/PATTERN.BIN /sd/P2.BIN ; cat /proc/mounts | grep sd0"))
    want = -(-40000 // spc)
    check(len(o) == 2 and fr >= 0 and o[0].split()[5:] == [str(fr * spc)] and o[1].split()[5:] == [str((fr - want) * spc)],
          "df on a card whose FSInfo does not know its free clusters: counted in the FAT, the same as the count kept above (%d), and a file of 40,000 bytes takes %d clusters from it (%r)" % (fr, want, o))
    r.end()
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:
        print("[rmdir] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in rc.runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
