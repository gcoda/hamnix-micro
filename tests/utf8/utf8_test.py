#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""utf8_test.py UTF8HOST

lib/utf8.ad (the conversions at the system's edges: mtpd's MTP strings, the
card's long names, ID3 tags) compiled for the PC (tests/utf8/host.sh),
against Python's codecs:

  -  known names (accents, CJK, an emoji beyond U+FFFF, the dash and quotes
     of names PCs make): UTF-16 units, the count MTP sends, both ways
  -  2000 random texts of every kind of character: UTF-8 to UTF-16 is
     Python's utf-16-le, and back; u16_fit never cuts a surrogate pair and
     takes as many characters as fit in 254 units
  -  bytes that are not UTF-8 (stray continuation bytes, overlong forms,
     surrogates, cut sequences, beyond U+10FFFF): utf8_ok says no exactly
     when Python's strict decoder does, each such byte counts as one U+FFFD
  -  lone and swapped surrogates from a PC: U+FFFD, the rest kept; more than
     255 bytes of UTF-8: refused ("full"), never cut
  -  utf8_cut never ends inside a character
  -  utf8_width (the line editor's columns) against unicodedata's East Asian
     Width: two columns for every assigned W or F character from U+2E80 on
     in the BMP, in Hangul's Jamo and in planes 2 and 3 (Ambiguous ones
     are narrow, as terminals take them), none for a narrow one there; and
     over all assigned characters, Tangut and the like left out on purpose,
     at most 1 % taken otherwise than Python does

Prints "[utf8] ok:" or "[utf8] FAIL:" per check; exit status 1 on a failure."""
import random
import subprocess
import sys
import unicodedata

fails = 0


def check(cond, msg):
    global fails
    print(("[utf8] ok: " if cond else "[utf8] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


class Host:
    def __init__(self, path):
        self.p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def ask(self, line):
        self.p.stdin.write(line.encode() + b"\n")
        self.p.stdin.flush()
        return self.p.stdout.readline().decode().rstrip("\n")

    def enc(self, b):
        """(u16_len, u16_fit 254, utf8_ok, [units])"""
        a = self.ask("e " + b.hex()).split(" ")
        u = a[3] if len(a) > 3 else ""
        return int(a[0]), int(a[1]), int(a[2]), [int(u[i:i + 4], 16) for i in range(0, len(u) - len(u) % 4, 4)] + (["!"] if u.endswith("!") else [])

    def dec(self, units):
        r = self.ask("d " + "".join("%04x" % u for u in units))
        return None if r == "full" else bytes.fromhex(r)

    def width_runs(self):
        r = self.ask("w")
        return [tuple(int(x, 16) for x in run.split("-")) for run in r.split(",")] if r else []

    def cut(self, b):
        return [int(x) for x in self.ask("c " + b.hex()).split(",")]


def units(s):
    b = s.encode("utf-16-le", "surrogatepass")
    return [b[i] | (b[i + 1] << 8) for i in range(0, len(b), 2)]


def ref_chars(b):
    """The characters lib/utf8.ad reads in b: each byte that begins none is U+FFFD."""
    out, i = [], 0
    while i < len(b):
        for k in (1, 2, 3, 4):
            try:
                c = b[i:i + k].decode("utf-8")
            except UnicodeDecodeError:
                continue
            if len(c) == 1:
                out.append(c)
                i += k
                break
        else:
            out.append("�")
            i += 1
    return "".join(out)


def fit(s, most=254):
    u, n = 0, 0
    for c in s:
        w = 2 if ord(c) >= 0x10000 else 1
        if u + w > most:
            break
        u += w
    return u


def rand_text(rng, n):
    pools = [(0x20, 0x7E), (0xA0, 0x24F), (0x370, 0x3FF), (0x400, 0x4FF), (0x2010, 0x2027), (0x3040, 0x30FF),
             (0x4E00, 0x9FFF), (0xAC00, 0xD7A3), (0xE000, 0xF8FF), (0xFF00, 0xFFFD), (0x1F300, 0x1F64F), (0x20000, 0x2A6DF), (0x10000, 0x10FFFF)]
    out = []
    for _ in range(n):
        a, b = rng.choice(pools)
        out.append(chr(rng.randint(a, b)))
    return "".join(out)


def main():
    h = Host(sys.argv[1])
    rng = random.Random(1217)
    names = ["Café – Ünïcödé 日本.mp3", "naïve résumé.txt", "Ελληνικά", "Русский текст", "日本語のファイル名.txt",
             "한국어", "emoji \U0001F600 \U0001F3B5.mp3", "“quoted” ‘name’ …", "\U00020000\U0010FFFD", "ascii only.txt"]
    bad = []
    for s in names:
        b = s.encode()
        ln, ft, ok, u = h.enc(b)
        if (ln, ft, ok, u) != (len(units(s)), fit(s), 1, units(s)) or h.dec(units(s)) != b:
            bad.append(s)
    check(not bad, "known names (accents, CJK, Hangul, an emoji beyond U+FFFF, curly quotes, dash, ellipsis): UTF-16 as Python's, the count MTP sends, and back to the same bytes (%d names)%s" % (len(names), "" if not bad else ": %r" % bad))
    bad = []
    for t in range(2000):
        s = rand_text(rng, rng.randint(0, 300))
        b = s.encode()
        ln, ft, ok, u = h.enc(b)
        want_dec = b if len(b) <= 255 else None
        if ln != len(units(s)) or ft != fit(s) or ok != 1 or u != units(s) or h.dec(units(s)) != want_dec:
            bad.append((t, s[:20], ln, ft, ok, len(units(s)), fit(s)))
    check(not bad, "2000 random texts of 0..300 characters of every kind: UTF-16 is Python's utf-16-le; u16_fit takes the characters that fit in 254 units (never half a pair); back to UTF-8 the same bytes, or refused when more than 255 bytes (%d wrong)%s" % (len(bad), "" if not bad else ": %r" % bad[:3]))
    samples = [b"\x80", b"abc\xbf", b"\xc0\xaf", b"\xe0\x80\xaf", b"\xed\xa0\x80", b"\xed\xbf\xbf", b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80",
               b"\xff", b"\xfe", b"caf\xc3", b"\xe6\x97", b"\xf0\x9f\x98", b"Caf\xe9.txt", b"\xc3\xa9\xa9", b"\xc2"]
    for _ in range(1000):
        b = bytearray(rand_text(rng, rng.randint(1, 20)).encode())
        for _ in range(rng.randint(1, 3)):
            b[rng.randrange(len(b))] = rng.randrange(256)
        samples.append(bytes(b))
    bad = []
    for b in samples:
        try:
            b.decode("utf-8")
            pyok = 1
        except UnicodeDecodeError:
            pyok = 0
        ln, ft, ok, u = h.enc(b)
        r = ref_chars(b)
        if ok != pyok or ln != len(units(r)) or u != units(r) or ft != fit(r):
            bad.append((b, ok, pyok, u, units(r)))
    check(not bad, "%d byte strings that are mostly not UTF-8 (stray, overlong, surrogate, cut, beyond U+10FFFF, Latin-1): utf8_ok as Python's strict decoder; each byte that begins no character is one U+FFFD (%d wrong)%s"
          % (len(samples), len(bad), "" if not bad else ": %r" % bad[:3]))
    cases = [([0xD83D], "�"), ([0xDE00], "�"), ([0x41, 0xD83D, 0x42], "A�B"), ([0xDE00, 0xD83D], "��"),
             ([0xD83D, 0xD83D, 0xDE00], "�\U0001F600"), ([0xD83D, 0xDE00, 0xDE00], "\U0001F600�"), ([0xFEFF, 0x41], "﻿A")]
    bad = [(u, h.dec(u)) for u, want in cases if h.dec(u) != want.encode()]
    for _ in range(500):
        u = [rng.choice([rng.randint(0xD800, 0xDFFF), rng.randint(1, 0xFFFF), 0xD83D, 0xDE00]) for _ in range(rng.randint(1, 40))]
        want = bytes(units_to(u))
        got = h.dec(u)
        if got != (want if len(want) <= 255 else None):
            bad.append((u, got, want))
    check(not bad, "UTF-16 from a PC with lone, swapped and doubled surrogates (7 cases, 500 random): U+FFFD for each half alone, everything else kept, as Python's utf-16 'replace' (%d wrong)%s" % (len(bad), "" if not bad else ": %r" % bad[:3]))
    big = "日" * 85
    check(h.dec(units(big)) == big.encode() and h.dec(units(big + "x")) is None and h.dec(units("a" * 255)) == b"a" * 255 and h.dec(units("a" * 256)) is None
          and h.dec(units("\U0001F600" * 63 + "abc")) == ("\U0001F600" * 63 + "abc").encode() and h.dec(units("\U0001F600" * 64)) is None,
          "255 bytes of UTF-8 at the most: 85 CJK characters (255 bytes) taken, 86 refused; 255 ASCII taken, 256 refused; 63 emoji and 3 more taken, 64 emoji (256) refused")
    bad = []
    for t in range(300):
        s = rand_text(rng, rng.randint(0, 30))
        b = s.encode()
        starts = set()
        o = 0
        for c in s:
            starts.add(o)
            o += len(c.encode())
        starts.add(len(b))
        want = [max(q for q in starts if q <= p) for p in range(len(b) + 1)]
        got = h.cut(b)
        if got != want:
            bad.append((s, got, want))
    check(not bad, "utf8_cut at every place of 300 random texts: the character's start at or before it, never inside one (%d wrong)" % len(bad))
    # the widths
    runs = h.width_runs()

    def wide(c):
        return any(a <= c <= b for a, b in runs)

    core = [c for r in ((0x1100, 0x115F), (0x2E80, 0xFFFF), (0x20000, 0x3FFFD)) for c in range(r[0], r[1] + 1)]
    wrong = [c for c in core if not 0xD800 <= c < 0xE000 and unicodedata.category(chr(c)) != "Cn"
             and unicodedata.east_asian_width(chr(c)) != "A" and wide(c) != (unicodedata.east_asian_width(chr(c)) in "WF")]
    check(len(runs) > 10 and not wrong, "utf8_width: CJK, kana, Hangul, fullwidth forms two columns, every assigned narrow character there one (Unicode %s; %d runs; wrong: %s)"
          % (unicodedata.unidata_version, len(runs), " ".join("%X" % c for c in wrong[:12])))
    n = off = 0
    for c in range(0x110000):
        if 0xD800 <= c < 0xE000 or 0x17000 <= c <= 0x18D08 or unicodedata.category(chr(c)) == "Cn":
            continue
        w = unicodedata.east_asian_width(chr(c)) in "WF"
        if w or wide(c):
            n += 1
            off += w != wide(c)
    check(off * 100 <= n, "utf8_width over all assigned characters (Tangut left out): %d of %d wide ones taken otherwise than Python does (the scattered pictographs)" % (off, n))
    h.p.stdin.close()
    h.p.wait()
    print("[utf8] %d failed" % fails)
    return 1 if fails else 0


def units_to(u):
    """UTF-8 of UTF-16 units, each half of a pair alone U+FFFD (Python's 'replace')."""
    b = b"".join(x.to_bytes(2, "little") for x in u)
    return b.decode("utf-16-le", "replace").encode()


sys.exit(main())
