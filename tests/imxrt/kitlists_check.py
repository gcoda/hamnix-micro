#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""kitlists_check.py FRAMES_DIR FONT_H SHELL_TXT

The checks of tests/imxrt/kitlists.sh (its session: kitlists_session.sh):
flick's Music and Audiobooks with more files, and longer names, than their
tables held until 2026-12-16 (lib/flick/music.ad, lib/flick/books.ad)."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitsys_check as K  # noqa: E402

TXT, DIM, PRI = K.TXT, K.DIM, K.PRI
fails = 0


def check(cond, msg):
    global fails
    print(('ok: ' if cond else 'FAIL: ') + msg)
    if not cond:
        fails += 1


def find(f, x, s, fg, y0, y1, sc=1):
    """Is the text s drawn at x, somewhere from row y0 to y1?"""
    return any(K.text_at(f, x, y, s, fg, sc) for y in range(y0, y1))


def main(fdir, font, shell):
    K.FONT = K.load_font(font)
    txt = open(shell, errors='replace').read()

    def need(name):
        p = os.path.join(fdir, name + '.rgb565')
        if not os.path.exists(p):
            check(False, f'frame {name} is missing')
            return None
        return K.Frame(p)

    def rows(f, names, fg=TXT):
        """Music's list: which of the four rows shows which name."""
        return [any(find(f, 44, n, c, 326 + 40 * i, 342 + 40 * i) for c in (fg, PRI)) for i, n in enumerate(names)]

    m = re.search(r'^li-counts\n(\d+)\n(\d+)\n(\d+)\n(\d+)$', txt, re.M)
    check(m is not None and m.groups() == ('22', '40', '14', '60'), f'the card and the library: 22 files in /sd/music (20 of them sound), 40 in /sd/many, 14 books, 60 files in one ({m.groups() if m else None})')

    # ---- Music
    f = need('li-music')
    if f:
        check(find(f, 24, '20 files', DIM, 150, 166) and all(rows(f, ['A long tone', 'Ab tone', 'adpcm', 'bad-24bit'])),
              'Music: 20 sound files in its folders: "20 files", the first four rows in order (it listed 16, and nothing said that there were more)')
    f = need('li-music-end')
    if f:
        check(all(rows(f, ['high-96k', 'low-8bit', 'sine-marker', 'Tone mp3'])), 'Music: flung to the list\'s end: the seventeenth to the twentieth file are its last four rows')
    f = need('li-music-last')
    if f:
        check(K.text_at(f, 100, 50, 'Tone mp3', TXT, 2) and find(f, 100, 'Playing', DIM, 76, 90), 'Music: the twentieth tapped: it plays')
    check(re.search(r'^li-plumb 0\s*$', txt, re.M) is not None, 'Music: a file of the folder of 40 plumbed: status 0')
    f = need('li-many')
    if f:
        check(K.text_at(f, 100, 50, 'Track 017', TXT, 2) and find(f, 24, '40 files', DIM, 150, 166) and all(rows(f, ['Track 016', 'Track 017', 'Track 018', 'Track 019'])),
              'Music: it plays, the list is that folder\'s: "40 files", the rows around it')
    f, g = need('li-many-later'), need('li-many-ended')
    if f and g:
        now = [n for n in range(40) if K.text_at(f, 100, 50, 'Track %03d' % n, TXT, 2)]
        check(len(now) == 1 and now[0] >= 20 and find(f, 44, 'Track %03d' % now[0], PRI, 326, 480),
              f'Music: 5 s later the files after it have played one after the other, and the one that plays is marked in the list (track {now}; the list holds eight entries at a time)')
        check(find(g, 100, 'Stopped', DIM, 76, 90) and find(g, 24, '40 files', DIM, 150, 166), 'Music: after the fortieth it stops')
    m = re.search(r'^li-ps\n(?:.*\n)*?\s*\d+\s+\d+\s+\w+\s+\d+\s+proc\s+(\d+)\s.*\sflick$', txt, re.M)
    check(m is not None and m.group(1) == '80', f'memory: flick\'s block is 80 KB, as before ({m.group(1) if m else None})')

    # ---- Audiobooks
    f = need('li-notes-books')
    if f:
        check(find(f, 62, 'Audiobooks: 2 more books not listed', TXT, 30, 120), 'Audiobooks: 14 books: a notification says that 2 are not listed (a thirteenth was left out without a word)')
    f = need('li-books')
    if f:
        check(find(f, 96, '12 books', DIM, 70, 90) and find(f, 24, 'A book whose name is rather longer than fo...', TXT, 122, 136)
              and find(f, 24, 'Long chapters', TXT, 180, 194) and find(f, 24, 'Sixty', TXT, 238, 252),
              'Audiobooks: the library: 12 books, the first the one whose name has 66 bytes (a name of 40 bytes or more was left out without a word)')
    f = need('li-longbook')
    if f:
        check(find(f, 58, 'A book whose name is rather longer tha...', TXT, 26, 40), 'Audiobooks: that book opens')
    f = need('li-longch')
    if f:
        check(find(f, 58, 'Long chapters', TXT, 26, 40) and find(f, 58, 'Chapter 1 of 3', DIM, 44, 58), 'Audiobooks: the folder whose three files have names of 67 bytes: 3 chapters (a file name of 48 bytes or more was left out)')
    f = need('li-longch-list')
    if f:
        got = [find(f, 24, '%d  %d A chapter file whose name has ...' % (i, i), PRI if i == 1 else TXT, 84 + 40 * (i - 1), 100 + 40 * (i - 1)) for i in (1, 2, 3)]
        check(all(got), f'Audiobooks: its chapter list: the three names, cut with "..." ({got})')
    f = need('li-sixty')
    if f:
        check(find(f, 58, 'Sixty', TXT, 26, 40) and find(f, 58, 'Chapter 1 of 48', DIM, 44, 58), 'Audiobooks: the folder of 60 files: 48 chapters')
    f = need('li-notes')
    if f:
        check(find(f, 62, 'Audiobooks: 12 more files not listed', TXT, 30, 260), 'Audiobooks: ... and a notification says that 12 files are not listed')
    r = re.search(r'^li-resume\n((?:.*\n)*?)li-resume-end$', txt, re.M)
    body = r.group(1) if r else ''
    check(len(re.findall(r'^b \d+ \d+ 1 \d+ A book whose name is rather longer than forty bytes, as names are\.wav$', body, re.M)) >= 1
          and len(re.findall(r'^b \d+ \d+ 3 [1-9]\d* Long chapters$', body, re.M)) >= 1 and len(re.findall(r'^b \d+ \d+ 48 [1-9]\d* Sixty$', body, re.M)) >= 1
          and body.count('\nsum ') == 2 and len(re.findall(r'^b ', body, re.M)) == 24,
          'Audiobooks: the resume files: both whole (12 books and a sum each), the long name in full, the folders with 3 and 48 chapters and their lengths')
    f = need('li-books-again')
    if f:
        check(find(f, 24, 'A book whose name is rather longer than fo...', TXT, 122, 136) and find(f, 24, 'Chapter 1 of 48 at 0:00, 0:28 in all', DIM, 256, 272)
              and any(find(f, 24, 'Chapter %d of 3 at 0:00, 0:01 in all' % c, DIM, 198, 214) for c in (1, 2, 3)),
              'Audiobooks: flick started again: the places are read back from the resume file, the long-named books\' too')
    return fails


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3]))
