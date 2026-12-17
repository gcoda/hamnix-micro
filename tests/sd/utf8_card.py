#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""utf8_card.py BUILD_DIR MACHINE

Names outside ASCII on the card (fs/fat.ad, 2026-12-17; docs/handbook.md,
/sd).  A card made on the PC as a PC makes one (mkfs.fat, then mtools in a
UTF-8 locale) with names such as "Café – Ünïcödé 日本.mp3", a folder
"Música 音楽", an emoji beyond U+FFFF, names mtools keeps in 8.3 alone
("ÉTÉ.TXT", "naïve.txt": code page 850's bytes and case flags, no long name) and a long name of more than 255
bytes of UTF-8 (100 CJK characters: found by its 8.3 name), then two
emulator runs on it:

  1  ls lists every name in UTF-8, in byte order; cat opens each, by its
     name and ignoring case where VFAT does; the device makes files and a
     folder with such names (cp, >, mkdir), removes one, and refuses a name
     of 256 bytes aloud; the card's sectors are saved
  -  on the PC: mtools lists the device's names exactly, reads their
     content, the gone one is gone; every 8.3 alias the device wrote is a
     valid one (no byte above 127, none reserved, unique in its folder);
     fsck.fat -n finds nothing
  2  a new emulator on the saved card: the same names, the same content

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
W = os.path.join(B, "utf8-card")
rc.W = W
fails = 0
ENV = dict(os.environ, LANG="C.UTF-8", LC_ALL="C.UTF-8")

CAFE = "Café – Ünïcödé 日本.mp3"
DIR = "Música 音楽"
NAIVE = "naïve résumé.txt"
EMOJI = "emoji \U0001F600\U0001F3B5 tune.txt"         # (19 UTF-16 units; 17 as mtools writes it: two slots either way)
GREEK = "Ελληνικά.txt"
LONG = "日" * 100 + ".txt"                    # 304 bytes of UTF-8, 104 units of UTF-16
DEV1 = "Ünïcödé 日本 dev.txt"
DEVDIR = "Ordner ✓"
DEV2 = "\U0001F600 emoji.txt"
DEVCP = "Café copy.mp3"
DEVLONG = "é" * 120 + ".txt"                 # 244 bytes


def check(cond, msg):
    global fails
    print(("[utf8card] ok: " if cond else "[utf8card] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def lines(o):
    o = o.encode("latin-1").decode("utf-8", "replace")
    return [l for l in o.split("\n") if l and not l.startswith("hamsh$ ") and l != "0 0 0"]


def mt(*a):
    m = subprocess.run(list(a), capture_output=True, env=ENV)
    return m.returncode, (m.stdout + m.stderr).decode("utf-8", "replace")


def entries(img, cluster=None):
    """A folder of a FAT32 image (the root, or the one at `cluster`): its 8.3
    entries as dicts: sfn (11 bytes), attr, clu, long (the long name its
    checked slots give, decoded from UTF-16 here, or None), slots (their
    places in the image, first physical first)."""
    d = open(img, "rb").read()
    spc, rsvd, nfats = d[13], struct.unpack_from("<H", d, 14)[0], d[16]
    spf, root = struct.unpack_from("<I", d, 36)[0], struct.unpack_from("<I", d, 44)[0]
    fat = rsvd * 512
    data = (rsvd + nfats * spf) * 512
    c = cluster or root
    out, run = [], []
    while 2 <= c < 0x0FFFFFF8:
        base = data + (c - 2) * spc * 512
        for i in range(spc * 16):
            at = base + 32 * i
            e = d[at:at + 32]
            if e[0] == 0:
                return out
            if e[0] == 0xE5:
                run = []
            elif e[11] == 0x0F:
                run.append(at)
            elif not e[11] & 8:
                ck = 0
                for b in e[:11]:
                    ck = (((ck & 1) << 7) + (ck >> 1) + b) & 0xFF
                long = None
                if run and all(d[x + 13] == ck for x in run):
                    u = b"".join(d[x + 1:x + 11] + d[x + 14:x + 26] + d[x + 28:x + 32] for x in reversed(run))
                    u = [struct.unpack_from("<H", u, 2 * k)[0] for k in range(len(u) // 2)]
                    u = u[:u.index(0)] if 0 in u else [x for x in u if x != 0xFFFF]
                    long = b"".join(struct.pack("<H", x) for x in u).decode("utf-16-le", "surrogatepass")
                out.append({"sfn": e[:11], "attr": e[11], "clu": struct.unpack_from("<H", e, 20)[0] << 16 | struct.unpack_from("<H", e, 26)[0],
                            "long": long, "slots": run})
                run = []
        c = struct.unpack_from("<I", d, fat + 4 * c)[0] & 0x0FFFFFFF
    return out


def put_long(img, ent, name):
    """Write `name` into the long-name slots of entry `ent` (as many units as they hold): mtools (4.0) writes a
    character beyond U+FFFF as its low 16 bits, so the card's names with emoji are written here, as Windows and
    Linux write them (a surrogate pair)."""
    u = list(struct.unpack("<%dH" % (len(name.encode("utf-16-le")) // 2), name.encode("utf-16-le")))
    n = len(ent["slots"])
    assert len(u) <= 13 * n
    u = u + ([0] if len(u) < 13 * n else []) + [0xFFFF] * 13 * n
    with open(img, "r+b") as f:
        for k, at in enumerate(reversed(ent["slots"])):          # ordinal k + 1
            w = u[13 * k:13 * k + 13]
            b = struct.pack("<13H", *w)
            f.seek(at + 1)
            f.write(b[:10])
            f.seek(at + 14)
            f.write(b[10:22])
            f.seek(at + 28)
            f.write(b[22:26])


def sfn(e):
    n = e[:8].rstrip(b" ").decode("cp850")
    x = e[8:].rstrip(b" ").decode("cp850")
    return n + ("." + x if x else "")


def alias_ok(e):
    bad = set(b'"*+,/:;<=>?[\\]|') | set(range(0, 33)) | set(range(127, 256))
    stem, ext = e[:8].rstrip(b" "), e[8:].rstrip(b" ")
    return (stem and all(c not in bad for c in stem + ext) and b" " not in stem and b" " not in ext)


def fsck(img, what):
    f = shutil.which("fsck.fat") or "/usr/sbin/fsck.fat"
    if not os.path.exists(f):
        print("[utf8card] info: no fsck.fat on this PC: %s was checked with mtools only" % what, flush=True)
        return
    c, o = mt(f, "-n", img)
    bad = [l for l in o.split("\n") if l.strip() and not l.startswith("fsck.fat") and not (l.startswith(img) and "clusters" in l)
           and "Filesystem is FAT32 according to" not in l and "less than the required minimum" not in l and "This may lead to problems" not in l]
    check(c == 0 and not bad, "fsck.fat -n on %s: status 0 and not a word (%r)" % (what, bad))


def make_card(card):
    src = os.path.join(W, "src")
    os.makedirs(src, exist_ok=True)
    mk = shutil.which("mkfs.fat") or "/usr/sbin/mkfs.fat"
    if os.path.exists(card):
        os.unlink(card)
    if os.path.exists(mk):
        # (2 MB: the QEMU boards' card; fewer clusters than FAT32 asks for, as the build's card)
        c, o = mt(mk, "-C", "-F", "32", "-s", "1", "-S", "512", "-n", "UTF8CARD", card, "2048")
    else:
        print("[utf8card] info: no mkfs.fat on this PC: the card is made with mformat", flush=True)
        open(card, "wb").truncate(2 << 20)
        c, o = mt("mformat", "-i", card, "-F", "-c", "1", "::")
    files = [(CAFE, b"cafe tune\n"), ("ÉTÉ.TXT", b"summer\n"), ("naïve.txt", b"lower\n"), (LONG, b"long cjk\n"), (GREEK, b"greek\n"),
             (DIR + "/" + NAIVE, b"naive\n"), (DIR + "/" + EMOJI, b"emoji\n")]
    ok = c == 0 and mt("mmd", "-i", card, "::" + DIR)[0] == 0
    for n, body in files:
        p = os.path.join(src, "f")
        open(p, "wb").write(body)
        # (mtools cannot write a long name of more than about 260 bytes of
        # UTF-8: it is made under one of as many units, then written in)
        ok = ok and mt("mcopy", "-i", card, p, "::" + (n if n != LONG else "L" * 100 + ".txt"))[0] == 0
    lg = [e for e in entries(card) if e["long"] == "L" * 100 + ".txt"]
    if lg:
        put_long(card, lg[0], LONG)
    d = [e for e in entries(card) if e["long"] == DIR]
    m = [e for e in entries(card, d[0]["clu"]) if e["long"] and e["long"].startswith("emoji ")] if d else []
    if m:
        put_long(card, m[0], EMOJI)
    return ok and len(m) == 1 and len(lg) == 1, files


def main():
    os.makedirs(W, exist_ok=True)
    card0, card1 = os.path.join(W, "card-pc.img"), os.path.join(W, "card-after.img")
    ok, files = make_card(card0)
    root = entries(card0)
    ete = [e for e in root if (e["sfn"] == b"\x90T\x90     TXT" or e["sfn"] == b"NA\xd8VE   TXT") and e["long"] is None]
    longs = [sfn(e["sfn"]) for e in root if e["long"] == LONG]
    d = [e for e in root if e["long"] == DIR]
    em = [e for e in entries(card0, d[0]["clu"]) if e["long"] == EMOJI] if d else []
    check(ok and len(ete) == 2 and len(longs) == 1 and len(em) == 1,
          "the card made on the PC: mkfs.fat, mtools in UTF-8 (\"ÉTÉ.TXT\" and \"naïve.txt\" kept as 8.3 alone, code page 850's 0x90 and 0xD8, the second with its case flags; the long names of the 100 CJK characters (alias %r) and of the emoji (surrogate pairs) written in by the test: mtools cannot)" % longs)
    lalias = longs[0] if longs else "?"

    print("[utf8card] --- run 1: the card from the PC", flush=True)
    r = rc.Run(card0)
    ls = lines(r.sh("ls /sd"))
    want = sorted([CAFE, DIR, "ÉTÉ.TXT", "naïve.txt", lalias, GREEK, "home"], key=lambda s: s.encode())
    check([l for l in ls if l in want] == want, "ls /sd: the names in UTF-8 (the 8.3-only names in code page 850, naïve.txt by its case flags, the long name of 304 bytes by its alias), in byte order (%r)" % ls)
    o = lines(r.sh("ls '/sd/%s'" % DIR))
    check(o == sorted([NAIVE, EMOJI], key=lambda s: s.encode()), "ls of the folder %r: %r (an emoji beyond U+FFFF read from its surrogate pair)" % (DIR, o))
    got, bad = [], []
    for n, body in files:
        p = n if n != LONG else lalias
        o = lines(r.sh("cat '/sd/%s'" % p))
        (got if o == [body.decode().strip()] else bad).append("%s: %r" % (p, o))
    check(not bad, "cat of each by its name: %d of %d%s" % (len(got), len(files), "" if not bad else ": " + "; ".join(bad)))
    o = lines(r.sh("cat /sd/été.txt ; cat '/sd/CAFÉ – ÜNÏCÖDÉ 日本.MP3' ; cat '/sd/música 音楽/NAÏVE RÉSUMÉ.TXT' ; echo st=$status"))
    check(o[:1] == ["summer"] and "st=1" in o and "cafe tune" not in o and "naive" not in o,
          "case: été.txt finds ÉTÉ.TXT (code page 850 upper case); in long names case is ignored in ASCII letters only (%r)" % o)
    r.sh("echo dev one > '/sd/%s'" % DEV1)
    r.sh("mkdir '/sd/%s' ; echo dev two > '/sd/%s/%s'" % (DEVDIR, DEVDIR, DEV2))
    r.sh("cp '/sd/%s' '/sd/%s' ; echo long > /sd/%s" % (CAFE, DEVCP, DEVLONG))
    o = lines(r.sh("rm '/sd/%s' ; echo st=$status" % GREEK))
    o2 = lines(r.sh("echo x > /sd/%s ; echo st=$status" % ("é" * 128)))
    ls = lines(r.sh("ls /sd ; ls '/sd/%s' ; cat '/sd/%s' '/sd/%s/%s' '/sd/%s' /sd/%s" % (DEVDIR, DEV1, DEVDIR, DEV2, DEVCP, DEVLONG)))
    check("st=0" in o and GREEK not in ls and all(n in ls for n in (DEV1, DEVDIR, DEV2, DEVCP, DEVLONG)) and ls[-4:] == ["dev one", "dev two", "cafe tune", "long"],
          "the device makes names in UTF-8 on the card (>, mkdir, cp; 120 é: 244 bytes) and reads them back; rm of one (%r)" % [l[:40] for l in ls[-6:]])
    check("st=0" not in o2 and any("too long" in l for l in o2) and not [l for l in ls if l.startswith("éééé") and l != DEVLONG],
          "a name of 128 é (256 bytes): refused, \"too long\", nothing made (%r)" % o2)
    check(r.end(card1), "halt; the card's sectors saved from the emulator")

    print("[utf8card] --- the card on the PC", flush=True)
    c, o = mt("mdir", "-b", "-/", "-i", card1, "::")
    names = set(l.rstrip("/").split("::/", 1)[-1] for l in o.split("\n") if l.startswith("::/"))
    want = {DEV1, DEVDIR, DEVCP, DEVLONG, CAFE, DIR, DIR + "/" + NAIVE}
    check(c == 0 and want <= names and GREEK not in names, "mtools lists the device's names exactly as it made them, and not the one removed (%r)" % sorted(want - names))
    bad = []
    for n, body in ((DEV1, b"dev one\n"), (DEVCP, b"cafe tune\n"), (DEVLONG, b"long\n")):
        m = subprocess.run(["mtype", "-i", card1, "::" + n], capture_output=True, env=ENV)
        if m.stdout != body:
            bad.append((n, m.stdout, m.stderr[:80]))
    check(not bad, "mtype reads what the device wrote under each name (%r)" % bad)
    # what mtools cannot say (a character beyond U+FFFF, which it cuts to
    # 16 bits) and the aliases: the card's directories read here
    root = entries(card1)
    sub = [e for e in root if e["long"] == DEVDIR]
    inner = entries(card1, sub[0]["clu"]) if sub else []
    e2 = [e for e in inner if e["long"] == DEV2]
    m = subprocess.run(["mtype", "-i", card1, "::%s/%s" % (DEVDIR, sfn(e2[0]["sfn"]) if e2 else "?")], capture_output=True, env=ENV)
    check(len(e2) == 1 and len(e2[0]["slots"]) == 1 and m.stdout == b"dev two\n",
          "the device's %r in the folder it made: its long name UTF-16 with a surrogate pair (%r), the file read on the PC by its alias" % (DEV2, [e["long"] for e in inner]))
    pc = set(e["sfn"] for e in entries(card0))
    mine = [e["sfn"] for e in root + inner if e["sfn"] not in pc and e["sfn"][:1] != b"." and e["sfn"] != b"HOME       "]
    check(len(mine) == 5 and all(alias_ok(e) for e in mine) and len(set(e["sfn"] for e in root)) == len(root),
          "the device's 8.3 aliases are valid: no byte above 127, none reserved, unique in the folder (%r)" % [sfn(e) for e in mine])
    fsck(card1, "the card the device wrote")

    print("[utf8card] --- run 2: the saved card in a new emulator", flush=True)
    r = rc.Run(card1)
    ls = lines(r.sh("ls /sd ; ls '/sd/%s' ; cat '/sd/%s' '/sd/%s/%s' '/sd/%s/%s'" % (DEVDIR, DEV1, DEVDIR, DEV2, DIR, EMOJI)))
    check(all(n in ls for n in (CAFE, DIR, "ÉTÉ.TXT", DEV1, DEVDIR, DEV2, DEVCP, DEVLONG)) and ls[-3:] == ["dev one", "dev two", "emoji"],
          "the same names and content after a restart (%r)" % ls[-3:])
    r.end()
    print("[utf8card] %d failed" % fails)
    return 1 if fails else 0


sys.exit(main())
