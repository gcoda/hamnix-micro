#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""kitlists_check.py FRAMES_DIR FONT_H SHELL_TXT

The checks of tests/imxrt/kitlists.sh (its session: kitlists_session.sh):
flick's Music, Audiobooks and Files with more files, and longer names, than
their tables held until 2026-12-16 and 2026-12-17 (lib/flick/music.ad,
lib/flick/books.ad, lib/flick/files.ad)."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitsys_check as K  # noqa: E402
import kitsys_files_check as KF  # noqa: E402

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


def ink(f, x, y, n, inks=(TXT, PRI)):
    """n cells from (x, y), read from the pixels of the given inks only."""
    inv = {v: k for k, v in K.FONT.items()}
    s = ''
    for i in range(n):
        bits = tuple(sum(0x80 >> b for b in range(6) if f.at(x + i * 6 + b, y + r) in inks) for r in range(13))
        s += ' ' if not any(bits) else inv.get(bits, '?')
    return s.rstrip()


def run(f, x, n, y0, y1, step, pat):
    """The rows of a list scrolled anywhere: the first row in y0..y0+step
    that reads as pat (a regex with one number), then the rows below it,
    step apart, while they are above y1: the numbers read, in order."""
    for y in range(y0, y0 + step):
        m = re.fullmatch(pat, ink(f, x, y, n))
        if m:
            got = []
            while y + 13 <= y1:
                m = re.fullmatch(pat, ink(f, x, y, n))
                got.append(int(m.group(1)) if m else None)
                y += step
            return got
    return []


def consecutive(got, least):
    return len(got) >= least and None not in got and all(b == a + 1 for a, b in zip(got, got[1:]))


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

    def state(f, s):
        """The player's line under the book's name."""
        return find(f, 58, s, DIM, 44, 58)

    def title(f, s):
        return find(f, 58, s, TXT, 26, 40)

    m = re.search(r'^li-counts\n(\d+)\n(\d+)\n(\d+)\n(\d+)\n(\d+)$', txt, re.M)
    check(m is not None and m.groups() == ('22', '40', '301', '500', '504'),
          f'the card: 22 files in /sd/music (20 of them sound), 40 in /sd/many; the library 301 (300 books and a folder that is not one), 500 files in one book, 504 entries in /sd/fx ({m.groups() if m else None})')

    # ---- play -i: the 100 marks (the tag has them shuffled), by their start
    r = re.search(r'^li-playi\n((?:.*\n)*?)li-playi-end$', txt, re.M)
    got = re.findall(r'^  chapter (\d+):(\d\d)\.(\d) ?(.*)$', r.group(1) if r else '', re.M)
    want = [(str(i * 400 // 60000), '%02d' % (i * 400 // 1000 % 60), str(i * 4 % 10), '' if i + 1 in (50, 51) else 'Mark %03d' % (i + 1)) for i in range(100)]
    check(got == want, f'play -i: all 100 chapter marks of Marks.mp3, by their start, their titles (it listed 32; {len(got)} lines, first {got[:2]}, last {got[-2:]})')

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

    # ---- Audiobooks: the library of 300
    f = need('li-notes-books')
    if f:
        check(not find(f, 62, 'Audiobooks:', TXT, 30, 260), 'Audiobooks: 300 books, opened: no notification (until 2026-12-17: "288 more books not listed")')
    f = need('li-books')
    if f:
        check(find(f, 96, '300 books', DIM, 70, 90) and find(f, 24, 'A book whose name is rather longer than fo...', TXT, 122, 136)
              and find(f, 24, 'Long chapters', TXT, 180, 194) and find(f, 24, 'Many', TXT, 238, 252) and find(f, 24, 'Marks', TXT, 296, 310)
              and find(f, 24, 'Volume 001', TXT, 354, 368),
              'Audiobooks: the library: 300 books (it listed 12), in natural order; the folder without a sound file is not one')
    f = need('li-longbook')
    if f:
        check(title(f, 'A book whose name is rather longer tha...'), 'Audiobooks: the book with the long name opens')
    f = need('li-longch')
    if f:
        check(title(f, 'Long chapters') and state(f, 'Chapter 1 of 3'), 'Audiobooks: the folder whose three files have names of 67 bytes: 3 chapters')
    f = need('li-longch-list')
    if f:
        got = [find(f, 24, '%d  %d A chapter file whose name has ...' % (i, i), PRI if i == 1 else TXT, 84 + 40 * (i - 1), 100 + 40 * (i - 1)) for i in (1, 2, 3)]
        check(all(got), f'Audiobooks: its chapter list: the three names, cut with "..." ({got})')
    f = need('li-longch-2')
    if f:
        check(state(f, 'Chapter 2 of 3') or state(f, 'Chapter 3 of 3'), 'Audiobooks: the second tapped: chapter 2 of 3 plays (or by now the third: 0.5 s each)')
    # the folder of 500
    f = need('li-many-book')
    if f:
        check(title(f, 'Many') and state(f, 'Chapter 1 of 500'), 'Audiobooks: the folder of 500 files: 500 chapters (it listed 48)')
    f = need('li-many-list')
    if f:
        got = run(f, 24, 9, 84, 480, 40, r'(\d+)  \d{3}')
        check(got[:10] == list(range(1, 11)) and all(find(f, 272, '0:00', DIM, 86 + 40 * (n - 1), 100 + 40 * (n - 1)) for n in range(1, 11)),
              f'Audiobooks: its chapter list: 001 to 010, each 0:00 long ({got[:10]})')
    f = need('li-many-fling')
    if f:
        got = run(f, 24, 9, 80, 480, 40, r'(\d+)  \d{3}')
        check(consecutive(got, 9) and got[0] > 10, f'Audiobooks: the list flung: the rows that show are of the list in order, past the window\'s 16 ({got})')
    f = need('li-many-end')
    if f:
        got = run(f, 24, 9, 80, 480, 40, r'(\d+)  \d{3}')
        check(got[-4:] == [497, 498, 499, 500] and find(f, 24, '500  500', TXT, 446, 460), f'Audiobooks: the down key 499 times: the 500th, the last row ({got})')
    f = need('li-many-500')
    if f:
        check(title(f, 'Many') and state(f, 'Chapter 500 of 500') and not find(f, 58, 'Chapter 500 of 500  Playing', DIM, 44, 58),
              'Audiobooks: Enter on the 500th, 0.05 s long: it plays and the book is finished (it started the book again)')
    f = need('li-many-back')
    if f:
        check(state(f, 'Chapter 301 of 500'), 'Audiobooks: -10 s from the end of the 500th (0.05 s each): back across 199 files, to the 301st')
    f = need('li-many-fwd')
    if f:
        check(state(f, 'Chapter 500 of 500'), 'Audiobooks: +30 s from there: forward to the last file (the book is 25 s)')
    # the file with 100 marks
    f = need('li-marks')
    if f:
        check(title(f, 'Marks') and state(f, 'Chapter 1 of 100'), 'Audiobooks: the file with 100 chapter marks: 100 chapters (32 were kept)')
    f = need('li-marks-list')
    if f:
        got = [ink(f, 24, 92 + 40 * i, 13, (TXT, PRI)) for i in range(4)]
        check(got == ['1  Mark 001', '2  Mark 002', '3  Mark 003', '4  Mark 004'], f'Audiobooks: its chapter list by the marks\' start (the tag has them out of order) ({got})')
    f = need('li-marks-mid')
    if f:
        got = [ink(f, 24, 92 + 40 * i, 14, (TXT, PRI)) for i in range(10)]
        check(got[6:10] == ['50  Chapter 50', '51  Chapter 51', '52  Mark 052', '53  Mark 053'], f'Audiobooks: marks without a title are "Chapter N" ({got})')
    f = need('li-marks-end')
    if f:
        check(find(f, 24, '100  Mark 100', TXT, 446, 460) and find(f, 24, '99  Mark 099', TXT, 406, 420), 'Audiobooks: the down key 99 times: the 100th mark is the last row')
    f = need('li-marks-100')
    if f:
        check(state(f, 'Chapter 100 of 100  Paused') and find(f, K.textc_x(0, 320, 'Mark 100'), 'Mark 100', TXT, 186, 196),
              'Audiobooks: Enter: the 100th mark plays, paused: "Mark 100"')
    f = need('li-marks-back')
    if f:
        c = [n for n in (75, 76) if state(f, 'Chapter %d of 100' % n) and find(f, K.textc_x(0, 320, 'Mark %03d' % n), 'Mark %03d' % n, TXT, 186, 196)]
        check(len(c) == 1, f'Audiobooks: -10 s from 39.6 s and what played before the pause: 29.6 s or a little more, the 75th mark\'s chapter or the 76th (found by reading the marks again) ({c})')
    # the library's end
    f = need('li-books-fling')
    if f:
        got = run(f, 24, 10, 120, 480, 58, r'Volume (\d{3})')
        check(consecutive(got, 5) and got[0] > 1, f'Audiobooks: the library flung: the rows that show are of the list in order, past the window\'s 12 ({got})')
    f = need('li-books-end')
    if f:
        got = run(f, 24, 10, 120, 480, 58, r'Volume (\d{3})')
        check(got[-3:] == [294, 295, 296], f'Audiobooks: the down key 296 times: the library\'s end, Volume 296 last ({got})')
    f = need('li-vol296')
    if f:
        check(title(f, 'Volume 296'), 'Audiobooks: Enter: the 300th book opens')
    f = need('li-notes')
    if f:
        check(not find(f, 62, 'Audiobooks: ', TXT, 30, 260) or not any(find(f, 62, s, TXT, 30, 260) for s in ('Audiobooks: 1', 'Audiobooks: 2', 'Audiobooks: 3')),
              'Audiobooks: nothing said to be left out')
    r = re.search(r'^li-resume\n((?:.*\n)*?)li-resume-end$', txt, re.M)
    body = r.group(1) if r else ''
    files = [p for p in re.split(r'(?m)^(?=seq )', body) if p.startswith('seq ')]
    newer = max(files, key=lambda p: int(p.split()[1])) if files else ''
    want = [r'^b \d+ \d+ 1 \d+ A book whose name is rather longer than forty bytes, as names are\.wav$', r'^b [0-2] \d+ 3 1500 Long chapters$',
            r'^b 499 \d+ 500 25000 Many$', r'^b 7[45] \d+ 100 \d+ Marks\.mp3$', r'^b 0 0 1 0 Volume 296\.wav$']
    got = [len(re.findall(w, newer, re.M)) for w in want]
    check(len(files) == 2 and all(p.count('\nsum ') == 1 for p in files) and got == [1] * 5 and len(re.findall(r'^b ', newer, re.M)) == 5,
          f'Audiobooks: the resume files: both whole (a sum each); the newer has a line for each of the five books opened, and only those ({got})')
    f = need('li-books-again')
    if f:
        got = [ink(f, 24, 148 + 58 * i, 44, (DIM,)) for i in range(4)]
        check(got[0] == 'At 0:00, 0:00 in all' and re.fullmatch(r'Chapter [1-3] of 3 at 0:00, 0:01 in all', got[1]) is not None and got[2] == 'Chapter 500 of 500 at 0:00, 0:25 in all'
              and re.fullmatch(r'Chapter 7[56] of 100 at 0:0\d, 0:(39|40) in all', got[3]) is not None,
              f'Audiobooks: flick started again: the places are read back from the resume file ({got})')

    # ---- Files: 504 entries
    f = need('li-fx')
    if f:
        names = [ink(f, 48, 70 + 40 * k, 10, (TXT,)) for k in range(5)]
        check(K.text_at(f, 46, 8 + 20, '/sd/fx', TXT) and K.text_at(f, 46, 45, '504 items', DIM) and names == ['d1', 'd2', 'zdir', 'f000.txt', 'f001.txt'],
              f'Files: /sd/fx: "504 items" (it listed 64, "and 440 more"), folders first ({names})')
    m = re.search(r'^li-fx-ps\n(?:.*\n)*?\s*\d+\s+\d+\s+\w+\s+\d+\s+proc\s+(\d+)\s.*\sflick$', txt, re.M)
    check(m is not None and int(m.group(1)) <= 96, f'memory: flick\'s block with Files open is within its 96 KB ({m.group(1) if m else None})')
    f = need('li-fx-fling')
    if f:
        got = run(f, 48, 8, 64, 480, 40, r'f(\d{3})\.txt')
        check(consecutive(got, 9) and got[0] > 20, f'Files: flung: the rows that show are of the folder in order, past the window\'s 24 ({got})')
    f = need('li-fx-end')
    if f:
        names = [ink(f, 48, 326 + 40 * k, 27, (TXT,)) for k in range(4)]
        check(names == ['f497.txt', 'f498.txt', 'f499.txt', 'zz a file name of more than'], f'Files: the down key 503 times: the folder\'s end, the long name last ({names})')
    f = need('li-fx-long')
    if f:
        check(KF.etitle(f, 'zz a file name') and KF.erows(f, 1) == ['long-name-file'], 'Files: Enter on it: the file whose name has 78 bytes opens in the editor (its whole name read again from the folder)')
    return fails


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3]))
