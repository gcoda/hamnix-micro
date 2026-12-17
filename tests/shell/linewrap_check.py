#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""linewrap_check.py BUILD_DIR MACHINE

The shell's line editor and a line longer than the terminal is wide
(user/hamnix/hamsh.ad, _ed_redraw_rows; David, 2026-12-11: in flick's
terminal, 53 columns, a long line was painted again on a new row for every
key typed after it had wrapped).

The shell is told the width ($COLUMNS, as flick's terminal does) and long
lines are typed at it, key by key.  What it prints is given to a small
terminal here (CR, LF, ESC [ n A/B/C, ESC [ K, ESC [ J, and characters
that wrap at the right edge at once, as flick's terminal and the panel's
console do), of exactly that width, and the terminal's screen is looked at:

  1  a line of 150 characters typed in a terminal 40 wide: the screen holds
     the prompt and the line once, in rows of 39; the output follows on the
     next row
  2  the same checked after EVERY key: never more rows than the text needs
  3  keys in a long line: Home, text put in at the start, End, backspaces
     across a row's start, Ctrl-U; the line that runs is the edited one
  4  a text that fills its last row exactly: no empty row before the output
  5  history: Up brings a three-row line back, Down a short one: the long
     one's rows are cleared
  6  Ctrl-C in the middle of a three-row line: the next prompt is below it
  7  Ctrl-R (the reverse history search) finding a three-row line: the
     search line painted in rows as well, never more rows than it needs
     (2026-12-12: it was one row, painted again a row lower for every key)
  8  `echo Note:` runs at once: a line that ends with ':' opens a block only
     when it starts with a compound statement's keyword or ns, enter, spawn
     (2026-12-12: it waited behind a "> " prompt for a blank line); `if 1:`
     still opens one
  0  (first) without $COLUMNS the one-row editor: a key typed at the end is
     echoed as itself, nothing else; no cursor-up or line feed
  9  what a key costs (2026-12-16: every key painted the whole line again,
     a line of 1000 characters typed cost half a megabyte): 1000 characters
     typed are 1000 bytes; a character put in at the start of a long line,
     a backspace in its middle, Delete, Left, Home, End and Ctrl-K each
     send what they change and no more; the screen is the line after each
     (one row and COLUMNS=40)
  10 what history recall costs (2026-12-17: Up and Down painted the whole
     line again): from an empty line Up paints from a CR with the prompt
     (the first key's rule); Up from a line of 1000 characters to one that
     differs from it only in its last 30 sends that tail, Down back the
     same, Down to a short line moves back and clears the rest, Down to the
     empty line clears; the screen is the recalled line after each (one
     row and COLUMNS=40)

  11 East Asian wide characters (CJK, kana, Hangul, fullwidth forms: two
     columns, as a PC terminal draws them; 2026-12-17, they were counted
     one and the cursor stood a column left for each before it): with
     COLUMNS=40 a line of 30 CJK characters typed key by key, each painted
     where a terminal puts it, the one that does not fit in a row's last
     column beginning the next row; Left across them and a row's start,
     Home, a letter put in at the start (the rows' breaks move), Backspace,
     End, Enter: the screen and the cursor right after each, the line run as
     typed; one row (no COLUMNS): Left and a letter put in among wide
     characters, the cursor where the terminal shows it

The terminal here decodes UTF-8 and gives a character two cells where
Python's unicodedata says East Asian Wide or Fullwidth; one that does not
fit in the last cell goes to the next row, as xterm does.

Exit status 0 if every check passed."""
import os
import re
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sd"))
import runlevel_card as rc  # noqa: E402  (its Run: an emulator and a shell on its console)

B = sys.argv[1]
rc.W = os.path.join(B, "linewrap")
fails = 0


def check(cond, msg):
    global fails
    print(("[wrap] ok: " if cond else "[wrap] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


class Term:
    """A terminal COLS wide and endless downwards; a character written in the
    last column moves the cursor to the next row at once."""
    def __init__(self, cols):
        self.cols, self.rows, self.x, self.y, self.maxy = cols, [[]], 0, 0, 0
        self.pending = b""

    def row(self, y):
        while len(self.rows) <= y:
            self.rows.append([])
        return self.rows[y]

    def put(self, ch):
        w = cw(ch)
        if self.x + w > self.cols:
            self.x, self.y = 0, self.y + 1
        r = self.row(self.y)
        while len(r) < self.x + w:
            r.append(" ")
        r[self.x] = ch
        if w == 2:
            r[self.x + 1] = ""          # the right half of a wide character
        self.x += w
        if self.x >= self.cols:
            self.x, self.y = 0, self.y + 1
            self.row(self.y)

    def feed(self, data):
        data = self.pending + data
        self.pending = b""
        i = 0
        while i < len(data):
            c = data[i]
            if c == 0x1b:
                m = re.match(rb"\x1b\[([0-9;?]*)([A-Za-z])", data[i:])
                if not m:
                    if len(data) - i < 12:
                        self.pending = data[i:]
                        return
                    i += 1
                    continue
                n = int(m.group(1)) if m.group(1).isdigit() else 1
                f = m.group(2)
                if f == b"A":
                    self.y = max(0, self.y - n)
                elif f == b"B":
                    self.y += n
                elif f == b"C":
                    self.x = min(self.cols - 1, self.x + n)
                elif f == b"D":
                    self.x = max(0, self.x - n)
                elif f == b"K":
                    del self.row(self.y)[self.x:]
                elif f == b"J":
                    del self.row(self.y)[self.x:]
                    del self.rows[self.y + 1:]
                i += len(m.group(0))
                continue
            if c == 13:
                self.x = 0
            elif c == 8:
                self.x = max(0, self.x - 1)
            elif c == 10:
                self.y += 1
                self.row(self.y)
            elif c >= 0xC0:
                n = 2 if c < 0xE0 else 3 if c < 0xF0 else 4
                if len(data) - i < n:
                    self.pending = data[i:]
                    return
                self.put(data[i:i + n].decode("utf-8", "replace"))
                i += n
                continue
            elif c >= 32:
                self.put(chr(c))
            i += 1

    def text(self):
        return ["".join(r).rstrip() for r in self.rows]


def cw(ch):
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1


def lay(text, cur, cols):
    """The rows a terminal cols wide shows for text (the prompt and the line)
    painted in rows of cols - 1 columns, a wide character that does not fit
    beginning the next row; and the cursor (x, y) on character cur."""
    w = cols - 1 if cols else 1 << 30
    rows, x, pos = [[]], 0, None
    for i, ch in enumerate(text):
        if x + cw(ch) > w:
            rows.append([])
            x = 0
        if i == cur:
            pos = (x, len(rows) - 1)
        rows[-1].append(ch)
        x += cw(ch)
    if pos is None:
        pos = (x, len(rows) - 1) if x < w else (0, len(rows))
    return ["".join(r).rstrip() for r in rows], pos


def main():
    os.makedirs(rc.W, exist_ok=True)
    r = rc.Run(os.path.join(B, "sd.img"))

    def sync():
        """Up to a fresh prompt."""
        r.tr.write(b"echo sync-mark\r")
        r.tr.read_until(b"sync-mark\r\n", 20)
        r.tr.read_until(b"hamsh$ ", 20)

    def run(keys, cols):
        """Type keys (bytes) and Enter; the screen of a terminal cols wide from the prompt on."""
        sync()
        term = Term(cols)
        term.feed(b"hamsh$ ")
        for k in keys:
            r.tr.write(bytes([k]) if isinstance(k, int) else k)
        r.tr.write(b"\recho end-mark\r")
        raw = r.tr.read_until(b"end-mark\r\n", 60)
        raw = raw[:raw.rfind(b"hamsh$ ")] + b"hamsh$ "       # up to the prompt after the line's output
        term.feed(raw)
        return term.text(), raw

    # without COLUMNS: as it always was
    sync()
    line = "echo " + "".join("%02d-abcdefg" % i for i in range(14)) + " END"
    r.tr.write(line.encode())
    got = r.tr.read_until(line[-3:].encode(), 30)
    r.tr.write(b"\x15")
    got2 = r.tr.read_until(b"\x1b[K", 20)
    check(got == b"\rhamsh$ \x1b[K" + line.encode() and got2 == b"\x1b[%dD\x1b[K" % len(line),
          "without $COLUMNS (the console): the one-row editor: the first key paints the line from a CR (the console knows a PC's echo by it), each key after it echoed as itself, no line feed, no cursor-up; Ctrl-U: back to the prompt, clear (%r, %r)" % (got[:20], got2))

    # what a key costs (9): a line of 1000 characters, then keys that edit it
    def screen_of(line, cur, cols):
        full = "hamsh$ " + line
        if cols is None:
            return [full.rstrip()], (7 + cur, 0)
        w = cols - 1
        rows = [full[i:i + w].rstrip() for i in range(0, len(full), w)]
        t = 7 + cur
        return rows, (t % w, t // w)

    def keycost(cols):
        sync()
        term = Term(cols if cols else 4000)
        term.feed(b"hamsh$ ")

        def settle(name, want, pos):
            """Feed the terminal until it shows want with the cursor at pos: the bytes that took."""
            n = 0
            end = time.monotonic() + 60
            while True:
                have = term.text()
                while have and have[-1] == "":
                    have.pop()
                if have == want and (term.x, term.y) == pos:
                    return n, ""
                if time.monotonic() > end:
                    return n, "%s: %r at %r, not %r at %r" % (name, have[-1:], (term.x, term.y), want[-1:], pos)
                r.tr._fill(0.2)
                d, r.tr.pending = r.tr.pending, b""
                n += len(d)
                term.feed(d)

        line = "echo " + "".join("%04d-" % i for i in range(199))
        cur = len(line)
        r.tr.write(line.encode())
        n, why = settle("typing", *screen_of(line, cur, cols))
        sent = [("type 1000", n)]
        # (key, what it does to (line, cur))
        steps = [("Home", b"\x01", lambda l, c: (l, 0)),
                 ("5 x Right", b"\x1b[C" * 5, lambda l, c: (l, c + 5)),
                 ("X at 5", b"X", lambda l, c: (l[:c] + "X" + l[c:], c + 1)),
                 ("End", b"\x05", lambda l, c: (l, len(l))),
                 ("500 x Left", b"\x1b[D" * 500, lambda l, c: (l, c - 500)),
                 ("Backspace mid", b"\x7f", lambda l, c: (l[:c - 1] + l[c:], c - 1)),
                 ("Delete mid", b"\x1b[3~", lambda l, c: (l[:c] + l[c + 1:], c)),
                 ("Ctrl-K", b"\x0b", lambda l, c: (l[:c], c)),
                 ("y at end", b"y", lambda l, c: (l + "y", c + 1)),
                 ("Backspace end", b"\x7f", lambda l, c: (l[:-1], c - 1))]
        for name, k, f in steps + [("Ctrl-U", b"\x15", lambda l, c: (l[c:], 0))]:
            if why:
                break
            line, cur = f(line, cur)
            r.tr.write(k)
            n, why = settle(name, *screen_of(line, cur, cols))
            # at most: the text from the change to the end, a cursor move
            # (in rows: up, across, and a row's ESC[K CR LF each), the clear
            rows = (len(line) + 7) // 39 + 1 if cols else 0
            sent.append((name, n, len(line) - cur + rows * 6 + 16 if name in ("X at 5", "Backspace mid", "Delete mid") else 12 * max(1, k.count(b"\x1b") + k.count(b"\x7f"))))
        return not why, sent, why

    # what history recall costs (10)
    def histcost(cols):
        a = "echo " + "".join("%04d-" % i for i in range(199))
        b = a[:-30] + "".join("%02d-" % i for i in range(10))
        run([a.encode(), b"\r", b.encode()], cols if cols else 4000)
        # the history now ends: echo sync-mark, a, b, echo end-mark
        sync()
        term = Term(cols if cols else 4000)
        term.feed(b"hamsh$ ")
        rows = (len(a) + 7) // 39 + 1 if cols else 0
        sent = []
        why = ""
        shown = ""
        for name, k, line in [("Up to sync-mark", b"\x1b[A", "echo sync-mark"),
                              ("Up to end-mark", b"\x1b[A", "echo end-mark"),
                              ("Up to b", b"\x1b[A", b),
                              ("Up to a", b"\x1b[A", a),
                              ("Down to b", b"\x1b[B", b),
                              ("Down to end-mark", b"\x1b[B", "echo end-mark"),
                              ("Down to sync-mark", b"\x1b[B", "echo sync-mark"),
                              ("Down to empty", b"\x1b[B", "")]:
            same = 0
            while same < min(len(line), len(shown)) and line[same] == shown[same]:
                same += 1
            r.tr.write(k)
            want, pos = screen_of(line, len(line), cols)
            n = 0
            first = b""
            end = time.monotonic() + 60
            while True:
                have = term.text()
                while have and have[-1] == "":
                    have.pop()
                if have == [w for w in want if w] and (term.x, term.y) == pos and n > 0:
                    break
                if time.monotonic() > end:
                    why = "%s: %r at %r, not %r at %r" % (name, have[-1:], (term.x, term.y), want[-1:], pos)
                    break
                r.tr._fill(0.2)
                d, r.tr.pending = r.tr.pending, b""
                if n == 0:
                    first = d[:1]
                n += len(d)
                term.feed(d)
            if why:
                break
            # at most: the text from the first difference on, a cursor move
            # (in rows: up, across, and a row's ESC[K CR LF each), the clear
            most = len(line) - same + rows * 6 + 24
            if shown == "":
                most = 7 + len(line) + 12      # the first key of a line: from CR, the prompt and all
                if first != b"\r":
                    why = "%s: from an empty line, not from a CR (%r)" % (name, first)
            sent.append((name, n, most))
            shown = line
        r.tr.write(b"\x15")
        return not why, sent, why

    ok, sent, why = histcost(None)
    print("[wrap] bytes sent by history, one row: %s" % sent, flush=True)
    check(ok and all(n <= most for _, n, most in sent), "history, one row: Up from an empty line paints from a CR with the prompt; Up and Down between lines of 1000 characters that differ in their last 30 send that tail, to a short line a move back and a clear, to the empty line a clear: the screen right after each %s" % why)

    ok, sent, why = keycost(None)
    print("[wrap] bytes sent, one row: %s" % sent, flush=True)
    check(ok and sent[0][1] <= 1000 + 12 and all(n <= most for _, n, most in sent[1:]), "one row: 1000 characters typed are 1000 bytes (and the first key's CR and prompt); Home, Right, a character put in, End, Left, Backspace, Delete, Ctrl-K in the line: the screen right after each, no key paints the whole line again %s" % why)

    # East Asian wide characters (11)
    def wide(cols):
        sync()
        term = Term(cols if cols else 4000)
        term.feed(b"hamsh$ ")

        def settle(name, line, cur):
            want, pos = lay("hamsh$ " + line, 7 + cur, cols)
            while want and want[-1] == "":
                want.pop()
            end = time.monotonic() + 30
            while True:
                have = term.text()
                while have and have[-1] == "":
                    have.pop()
                if have == want and (term.x, term.y) == pos:
                    return ""
                if time.monotonic() > end:
                    return "%s: %r at %r, not %r at %r" % (name, have[-2:], (term.x, term.y), want[-2:], pos)
                r.tr._fill(0.2)
                d, r.tr.pending = r.tr.pending, b""
                term.feed(d)

        cjk = "日本語のテキスト漢字かなカナ한국어문장全角ＡＢＣ中文字符"[:30 if cols else 6]
        line, cur, why = "echo ", 5, ""
        r.tr.write(line.encode())
        why = settle("echo", line, cur)
        for ch in cjk:
            if why:
                break
            line, cur = line + ch, cur + 1
            r.tr.write(ch.encode())
            why = settle("typing %s" % ch, line, cur)
        steps = [("Left x %d" % (12 if cols else 2), b"\x1b[D" * (12 if cols else 2), lambda l, c: (l, c - (12 if cols else 2))),
                 ("x put in", b"x", lambda l, c: (l[:c] + "x" + l[c:], c + 1)),
                 ("Home", b"\x01", lambda l, c: (l, 0)),
                 ("Right x 6", b"\x1b[C" * 6, lambda l, c: (l, c + 6)),
                 ("a put in", b"a", lambda l, c: (l[:c] + "a" + l[c:], c + 1)),
                 ("Backspace", b"\x7f", lambda l, c: (l[:c - 1] + l[c:], c - 1)),
                 ("End", b"\x05", lambda l, c: (l, len(l))),
                 ("Backspace end", b"\x7f", lambda l, c: (l[:-1], c - 1))]
        for name, k, f in steps:
            if why:
                break
            line, cur = f(line, cur)
            r.tr.write(k)
            why = settle(name, line, cur)
        r.tr.write(b"\recho end-mark\r")
        raw = r.tr.read_until(b"end-mark\r\n", 30)
        term.feed(raw)
        return why, line, "".join(term.text())

    why, line, scr = wide(None)
    check(not why and scr.count(line[5:]) >= 2, "one row (no $COLUMNS): wide characters typed, Left 2, a letter put in among them, Home, Right, a letter, Backspace, End: the cursor where the terminal shows it after each %s" % why)

    W = 40
    r.sh("export COLUMNS=%d" % W)
    ok, sent, why = keycost(W)
    print("[wrap] bytes sent, COLUMNS=40: %s" % sent, flush=True)
    check(ok and sent[0][1] <= 1000 + 26 * 6 + 12 and all(n <= most for _, n, most in sent[1:]), "COLUMNS=40: the same in rows of 39 (%d bytes for 1000 characters) %s" % (sent[0][1], why))
    ok, sent, why = histcost(W)
    print("[wrap] bytes sent by history, COLUMNS=40: %s" % sent, flush=True)
    check(ok and all(n <= most for _, n, most in sent), "history, COLUMNS=40: the same in rows of 39 %s" % why)
    line = "echo " + "".join("%02d-abcdefg" % i for i in range(14)) + " END"
    full = "hamsh$ " + line
    want = [full[i:i + W - 1] for i in range(0, len(full), W - 1)]
    scr, raw = run(line.encode(), W)
    out = line[5:]
    check(scr[:len(want)] == want and scr[len(want)] == out[:W],
          "COLUMNS=40, %d characters typed: the screen holds the prompt and the line once, in %d rows of 39, the output on the next row (%r ...)"
          % (len(line), len(want), scr[:2]))

    # after every key
    sync()
    term = Term(W)
    term.feed(b"hamsh$ ")
    worst = 0
    okall = True
    first_bad = ""
    for i, ch in enumerate(line.encode()):
        r.tr.write(bytes([ch]))
        sofar = "hamsh$ " + line[:i + 1]
        # (2026-12-16) the key is echoed as itself; the one that fills a row
        # is followed by CR LF ESC [ K: the cursor on a fresh row
        col = len(sofar) % (W - 1)
        got = r.tr.read_until(bytes([ch]), 20) if col else r.tr.read_until(b"\r\n\x1b[K", 20)
        term.feed(got)
        exp = [sofar[j:j + W - 1].rstrip() for j in range(0, len(sofar), W - 1)]
        while exp and exp[-1] == "":
            exp.pop()
        have = [l for l in term.text()]
        while have and have[-1] == "":
            have.pop()
        worst = max(worst, len(have) - len(exp))
        if have != exp:
            if okall:
                first_bad = "after key %d: %r, not %r" % (i + 1, have[-2:], exp[-2:])
            okall = False
    r.tr.write(b"\x15")
    check(okall and worst == 0, "... and after every one of the %d keys the screen is the prompt and the text so far, never a row more (it was a new row for every key after the first %d) %s" % (len(line), W - 7, first_bad))

    # editing keys in a long line
    a = "echo " + "x" * 60 + "-tail"
    keys = [a.encode(), b"\x1b[H", b"\x1b[C" * 5, b"HEAD-", b"\x1b[F", b"\x7f" * 5, b"+end"]
    scr, raw = run(keys, W)
    res = "HEAD-" + "x" * 60 + "+end"
    fe = "hamsh$ echo " + res
    rows = [fe[i:i + W - 1] for i in range(0, len(fe), W - 1)]
    check(scr[:len(rows)] == rows and "".join(scr[len(rows):len(rows) + 2]) == res,
          "Home, five to the right, text put in, End, five backspaces, more text, in a line of three rows: the line that ran is the edited one, painted from its first row (%r)" % scr[:5])
    scr, raw = run([a.encode(), b"\x15", b"echo short"], W)
    check(scr[0] == "hamsh$ echo short" and scr[1] == "short" and scr[2].startswith("hamsh$"), "Ctrl-U in a two-row line: both rows cleared, the short line in their place (%r)" % scr[:3])

    # a text that fills its last row exactly
    n = 2 * (W - 1) - 7 - 5
    b = "echo " + "y" * n
    scr, raw = run(b.encode(), W)
    check(len(scr[0]) == W - 1 and len(scr[1]) == W - 1 and scr[2] == "y" * W and scr[3] == "y" * (n - W) and scr[4].startswith("hamsh$"),
          "a line that fills its second row to the last character: the output starts on the next row, no empty row between (%r)" % scr[2:5])

    # history
    long3 = "echo " + "h" * 90
    run(long3.encode(), W)
    run(b"echo two", W)
    # (the history now ends: long3, end-mark, sync-mark, echo two, end-mark, sync-mark)
    scr, raw = run([b"\x1b[A" * 6, b"\x1b[B" * 3], W)
    check(scr[0] == "hamsh$ echo two" and scr[1] == "two" and scr[2].startswith("hamsh$"),
          "Up six times (to the three-row line), Down three times (to a short one): the long line's rows are gone, the short one runs (%r)" % scr[:3])
    run(long3.encode(), W)
    scr, raw = run([b"\x1b[A" * 3], W)
    full3 = "hamsh$ " + long3
    check(scr[:3] == [full3[i:i + W - 1] for i in range(0, len(full3), W - 1)] and scr[3] == ("h" * 90)[:W],
          "Up to the three-row line and Enter: painted in three rows, run")

    # Ctrl-C from the middle
    sync()
    term = Term(W)
    term.feed(b"hamsh$ ")
    r.tr.write(long3.encode() + b"\x1b[H\x03")
    got = r.tr.read_until(b"^C\r", 20)
    r.tr.write(b"echo end-mark\r")
    got += r.tr.read_until(b"end-mark\r\n", 20)
    term.feed(got)
    scr = term.text()
    check(scr[:2] == [full3[:W - 1], full3[W - 1:2 * (W - 1)]] and scr[2].startswith(full3[2 * (W - 1):]) and scr[2].endswith("^C") and scr[3].startswith("hamsh$ echo end-mark"),
          "Ctrl-C with the cursor at the start of a three-row line: ^C after the line's end, the next prompt below it (%r)" % scr[2:4])

    # Ctrl-R: the search line in rows (long3 is the newest line with "hhhh")
    scr, raw = run([b"\x12", b"h", b"h", b"h", b"h"], W)
    srch = "(reverse-i-search)`hhhh': " + long3
    rows = [srch[i:i + W - 1] for i in range(0, len(srch), W - 1)]
    check(scr[:len(rows)] == rows and scr[len(rows)] == ("h" * 90)[:W] and scr[len(rows) + 3].startswith("hamsh$"),
          "Ctrl-R and four keys of a query: the search line and its three-row match painted in %d rows of 39 from the line's first row, "
          "no row painted twice; Enter runs the match below it (%r)" % (len(rows), scr[len(rows) - 1:len(rows) + 1]))

    # a trailing colon after a command's argument is not a block
    scr, raw = run(b"echo Note:", W)
    scr2, raw2 = run([b"if 1:\r", b"    echo blk-ok\r"], W)
    check(scr[:2] == ["hamsh$ echo Note:", "Note:"] and scr[2].startswith("hamsh$") and "blk-ok" in scr2 and any(l.startswith("> ") for l in scr2),
          "`echo Note:` runs at once (no block, no \"> \" prompt) (%r); `if 1:` still opens a block, ended by a blank line (%r)" % (scr[:4], [l for l in scr2 if l][:4]))

    W2 = 40
    why, line, scr = wide(W2)
    check(not why and scr.count(line[5:]) >= 2,
          "COLUMNS=40: 30 wide characters typed key by key, each where a terminal puts it (two columns; the one that does not fit in a row's last column on the next row); Left 12 across a row's start, x put in, Home, Right 6, a put in at the start (the rows' breaks move), Backspace, End, Backspace: the screen and the cursor right after each; Enter runs the line as typed %s" % why)
    r.end()
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:           # a run that did not answer
        print("[wrap] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in rc.runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
