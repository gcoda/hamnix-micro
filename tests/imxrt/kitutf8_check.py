#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""kitutf8_check.py FRAMES_DIR FONT_H SHELL_TXT

The checks of tests/imxrt/kitutf8.sh (its session: kitutf8_session.sh):
names outside ASCII in flick, 2026-12-17.  The panel's font (misc-fixed
6x13) has ASCII, Latin-1 and a few signs; a character it has not is a
hollow box, one cell (U+FFFD here); in the terminal an East Asian wide one
is two cells, the box and a blank.  The en dash is drawn as the hyphen
(read back as '-')."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitsys_check as K  # noqa: E402
import kitsys_files_check as KF  # noqa: E402

TXT, DIM, PRI = K.TXT, K.DIM, K.PRI
BOX = '�'
fails = 0


def check(cond, msg):
    global fails
    print(('ok: ' if cond else 'FAIL: ') + msg)
    if not cond:
        fails += 1


def find(f, x, s, fg, y0, y1, sc=1):
    return any(K.text_at(f, x, y, s, fg, sc) for y in range(y0, y1))


def main(fdir, font, shell):
    K.FONT = K.load_font(font)
    txt = open(shell, encoding='utf-8', errors='replace').read()

    def need(name):
        p = os.path.join(fdir, name + '.rgb565')
        if not os.path.exists(p):
            check(False, f'frame {name} is missing')
            return None
        return K.Frame(p)

    m = re.search(r'^u-ls\n((?:.*\n)*?)u-ls-end$', txt, re.M)
    got = m.group(1).split('\n')[:-1] if m else []
    want = ['Café – Ünïcödé 日本.txt', 'naïve.txt', '日本語' * 8 + '.txt', '\U0001F600 emoji.txt']
    check(got == want, f'the card from the PC and a name made on the device, in UTF-8 and byte order: ls ({got})')

    m = re.search(r'^u-tags\n((?:.*\n)*?)u-tags-end$', txt, re.M)
    t = m.group(1) if m else ''
    want = ['  title Café – 日本 \U0001F600', '  artist Mötley Crüe', '  album ' + '日本語' * 5]
    got = [l for l in t.split('\n') if l.startswith(('  title', '  artist', '  album'))]
    ch = re.findall(r'^  chapter \d+:\d\d\.\d (.*)$', t, re.M)
    check(got == want and ch == ['Ελληνικά', 'Chapître – 始まり\ufffdx'],
          f'play -i: ID3 text in UTF-8 from every encoding: UTF-16 with a surrogate pair, ISO-8859-1, UTF-8 cut at a character to the 47 bytes kept, UTF-16BE, half a pair as U+FFFD (they were "?") ({got} {ch})')

    f = need('u-play')
    if f:
        check(re.search(r'^u-plumb 0\s*$', txt, re.M) is not None and K.text_at(f, 100, 50, 'Café - Ünïcödé', TXT, 2),
              'Music: "Café – Ünïcödé.wav" plumbed: it plays, its name at twice the font with its accents')
    f = need('u-music-end')
    if f:
        rows = [any(find(f, 44, n, c, 326 + 40 * i, 342 + 40 * i) for c in (TXT, PRI)) for i, n in enumerate(
            ['sine-marker', 'Tone mp3', 'Ünïcödé ' + BOX * 10 + '...', BOX * 4])]
        check(all(rows), f'Music: the list\'s end: a name longer than the 64 bytes an entry keeps, cut at a whole character with "..." (it ended in half a character, a box, with nothing to say it was cut); 日本の歌 as four boxes, last in byte order ({rows})')

    f = need('u-books')
    if f:
        check(find(f, 24, 'Révérence - Été', TXT, 180, 194), 'Audiobooks: the book "Révérence – Été" in the library, with its accents')
    f = need('u-book')
    if f:
        check(find(f, 58, 'Révérence - Été', TXT, 26, 40) and find(f, 58, 'Chapter 1 of 2', DIM, 44, 58), 'Audiobooks: it opens: its name, 2 chapters')
    f = need('u-chapters')
    if f:
        got = [find(f, 24, s, c, 84 + 40 * i, 100 + 40 * i) for i, (s, c) in enumerate((('1  1 Début', PRI), ('2  2 ' + BOX * 2, TXT)))]
        check(all(got), f'Audiobooks: its chapters: "1 Début", "2 日本" with boxes ({got})')

    f = need('u-files')
    if f:
        rows = [K.text_at(f, 48, 70 + 40 * k, s, TXT) for k, s in enumerate(
            ['Café - Ünïcödé ' + BOX * 2 + '.txt', 'naïve.txt', BOX * 20 + '...', BOX + ' emoji.txt'])]
        check(K.text_at(f, 46, 28, '/sd/Ünï', TXT) and K.text_at(f, 46, 45, '4 items', DIM) and all(rows),
              f'Files: /sd/Ünï: the names with accents, CJK as boxes, the emoji one box; the name of 76 bytes cut at a whole character with "..." (it showed 21 boxes, the entry\'s 63 bytes, nothing said) ({rows})')
    f = need('u-editor')
    if f:
        got = KF.erows(f, 3)
        check(KF.etitle(f, 'Café - Ünïcödé ' + BOX + '...') and got == ['café au lait', BOX * 52, BOX * 8],
              f'the editor: the file opened by its name; the name in the title, cut to its room at a character with "..."; the text with its accent; a line of 60 CJK characters in rows of 52 characters and 8 (it counted bytes: 60 of them a row, 20 characters and a half) ({got})')
    f = need('u-term')
    if f:
        L = K.term_lines(f, 35)
        i = next((k for k, l in enumerate(L) if l.startswith('Café')), -1)
        got = L[i:i + 4] if i >= 0 else L[:6]
        W2 = BOX + ' '
        check(got == ['Café - Ünïcödé ' + W2 * 2 + '.txt', 'naïve.txt', W2 * 24 + '.txt', W2 + ' emoji.txt'],
              f'the terminal: ls in UTF-8: Latin-1 letters drawn, the rest a box a character (they were "?"), an East Asian wide one (CJK, the emoji) '
              f'two cells, the box and a blank, as a PC\'s terminal gives it two columns (2026-12-17; one cell) ({got})')
    return fails


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3]))
