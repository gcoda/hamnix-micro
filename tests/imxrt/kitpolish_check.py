#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""kitpolish_check.py FRAMES_DIR FONT_H SHELL_TXT

The checks of tests/imxrt/kitpolish.sh (its session: kitpolish_session.sh):
flick's lists under the finger, what is pressed, long texts, the
calculator's display, the Clock's zone, the seconds' time, a terminal of
many colours.  Positions are the apps' layouts (user/progs/flick.ad,
lib/flick/*.ad; docs/flick-micro.md, section 6f)."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitsys_check as K  # noqa: E402

TXT, DIM, PRI, ACC, SURF, BG, BAR = K.TXT, K.DIM, K.PRI, K.ACC, K.SURF, K.BG, K.BAR
fails = 0
checks = 0


def check(cond, msg):
    global fails, checks
    checks += 1
    print(('ok: ' if cond else 'FAIL: ') + msg)
    if not cond:
        fails += 1


def lit(rgb):
    """A button's colour while it is pressed (lib/flick/sb.ad sb_lit): a fifth of the way to white."""
    r, g, b = (rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255
    return K.c565(((r + (255 - r) // 5) << 16) | ((g + (255 - g) // 5) << 8) | (b + (255 - b) // 5))


def all_bg(f, x0, x1, y0, y1, bg=None):
    bg = BG if bg is None else bg
    return all(f.at(x, y) == bg for x in range(x0, x1) for y in range(y0, y1))


def main(fdir, font, shell):
    K.FONT = K.load_font(font)
    txt = open(shell, errors='replace').read()

    def need(name):
        p = os.path.join(fdir, name + '.rgb565')
        if not os.path.exists(p):
            check(False, f'frame {name} is missing')
            return None
        return K.Frame(p)

    def ctl(name):
        """/dev/draw/ctl's gen and pixels at `measure NAME`."""
        m = re.search(r'^measure ' + re.escape(name) + r'\n(?:.*\n)*?.*? gen (\d+) .*? pixels (\d+)', txt, re.M)
        return (int(m.group(1)), int(m.group(2))) if m else None

    def cen(f, x, w, y, s, fg):
        return K.text_at(f, K.textc_x(x, w, s), y, s, fg)

    # ---- home: four rows of tiles and the hint, apart
    f = need('po-home')
    if f:
        check(cen(f, 1, 106, 410, 'Messages', TXT) and cen(f, 0, 320, 436, 'swipe from an edge: notifications, open apps', DIM)
              and all_bg(f, 0, 320, 424, 436),
              'home: the fourth row\'s name ends at y 423, the hint is at 436, 12 clear rows between them (1 until 2026-12-15)')
        check(K.read_cells(f, 6, 4, 7, BAR) == '14:30', 'home: the bar\'s clock is the zone\'s, 14:30')

    # ---- fast edge swipes, first seen 30-40 px in (the finger landed before the first read)
    f = need('po-edge-fast-left')
    if f:
        check(K.title(f, 'Notifications'), 'a fast swipe from the left edge (1.5 px/ms), first seen at x 34: the notifications (it did nothing)')
    f = need('po-edge-fast-bottom')
    if f:
        check(K.title(f, 'Home'), 'a fast swipe up from the bottom edge (2 px/ms), first seen at y 448: home')
    f = need('po-edge-fast-right')
    if f:
        check(K.title(f, 'Open apps'), 'a fast swipe from the right edge (2 px/ms), first seen at x 280: the open apps')
    f = need('po-edge-fast-mid')
    if f:
        check(K.title(f, 'Home'), 'a swipe as fast from x 60 (past 48 px from the edge): no edge swipe, home stays')

    # ---- the Clock
    f = need('po-clock')
    if f:
        check(K.title(f, 'Clock') and cen(f, 0, 320, 270, 'CST', DIM), 'Clock: under the zone\'s time of day the zone\'s name, "CST" (it said "UTC")')

    # ---- the seconds
    for k in (1, 2, 3):
        a, b, c = ctl(f'tick{k}-a'), ctl(f'tick{k}-b'), ctl(f'tick{k}-c')
        check(a is not None and b is not None and c is not None and b[0] == a[0] and c[0] == b[0] + 1,
              f'Clock, second {k}: no commit from 0.25 s to 0.85 s into a second, one from 0.85 s to 1.15 s: the second is drawn when it begins '
              f'({None if not (a and b and c) else (b[0] - a[0], c[0] - b[0])}; until 2026-12-15 up to 0.25 s late, by where flick\'s wakes fell)')

    # ---- the Calculator
    f = need('po-calc-press')
    g = need('po-calc-7')
    if f and g:
        check(f.at(16, 210) == lit(0x1a1a24) and g.at(16, 210) == SURF, 'Calculator: the key under the finger is lit, and as before when it is lifted')
        check(K.text_at(g, 278, 64, '7', TXT, 3), 'Calculator: lifted: 7 in the display')
    f = need('po-calc-long')
    if f:
        check(K.text_at(f, 92, 70, '12345678901234567', TXT, 2) and all(f.at(x, y) != TXT for x in range(0, 90) for y in range(40, 120)),
              'Calculator: 17 digits fit the display at twice the font (at three times they ran out of it to the left)')
    f = need('po-calc-over')
    if f:
        check(K.text_at(f, 206, 64, 'error', TXT, 3), 'Calculator: 12345678901234567 x 999999999 does not fit 64 bits: "error" (it wrapped round)')

    # ---- Music's list
    names = ['A long tone', 'Ab tone', 'adpcm', 'bad-24bit', 'high-96k', 'low-8bit', 'sine-marker', 'Tone mp3']

    def rows(f, first, n, y0=334):
        return all(K.text_at(f, 44, y0 + 40 * i, names[first + i], TXT) for i in range(n))

    f = need('po-music')
    if f:
        check(rows(f, 0, 4) and f.at(315, 330) != BG and f.at(315, 470) == BG,
              'Music: four rows of 40 pixels, and the mark at the right edge: the box is the first half of the list')
        check(f.at(20, 420) == BG, 'Music: the third row, not pressed')
    f = need('po-music-rowpress')
    if f:
        check(f.at(20, 420) == SURF, 'Music: a finger on the third row: it is lit')
    f = need('po-music-drag')
    g = need('po-music-rest')
    if f and g:
        check(rows(f, 3, 3, 354) and all_bg(f, 12, 308, 313, 320) and f.at(20, 380) == BG,
              'Music: dragged 100 pixels up: the list followed by the pixel ("bad-24bit" at y 354), cut at its box\'s top, no row lit any more')
        check(rows(g, 3, 3, 354) and K.text_at(g, 100, 82, 'Stopped', DIM), 'Music: let go at rest: the list stays where it is, nothing plays (a drag is no tap)')
    f = need('po-music-flung')
    if f:
        check(rows(f, 4, 4) and f.at(315, 470) != BG and f.at(315, 330) == BG, 'Music: flung (80 pixels in 80 ms): it ran on to the list\'s end, the last four files in the box')
    f = need('po-music-last')
    if f:
        check(K.text_at(f, 100, 50, 'Tone mp3', TXT, 2), 'Music: the last file tapped where it is now: "Tone mp3" plays')
    f = need('po-music-btnpress')
    g = need('po-music-paused')
    if f and g:
        check(f.at(136, 228) == lit(0x4a9eff) and g.at(136, 228) == PRI, 'Music: the play button under the finger is lit, and as before when it is lifted')
        check(K.text_at(f, 100, 50, 'A long tone', TXT, 2) and K.text_at(g, 100, 82, 'Paused', DIM), 'Music: dragged back, "A long tone" tapped and paused')

    # ---- the bar's icons
    f = need('po-music-btnpress')
    if f:
        m, mx = K.bar_mem(f)
        check(m is not None and all(f.at(x, y) == BAR for x in range(mx - 5, mx) for y in range(2, 18)) and sum(f.at(x, y) == ACC for x in range(mx - 24, mx - 5) for y in range(2, 18)) > 8,
              f'the bar: the bell ends 6 pixels left of the free-memory number (2 until 2026-12-15; the number, "{m}", starts at {mx})')

    # ---- the notifications
    f = need('po-notes')
    if f:
        l1 = K.read_cells(f, 62, 106, 40, SURF)
        l2 = K.read_cells(f, 62, 124, 28, SURF)
        age = K.read_cells(f, 236, 124, 11, SURF).strip()
        check(l1 == 'This is a rather long notification text' and l2 == 'that should go on' and re.fullmatch(r'\d+ s ago', age) is not None,
              f'notifications: a text longer than its line goes on on the second, broken at a word, its age at the right ("{l1}" / "{l2}" / "{age}"); it ran off the screen')
        got = [K.read_cells(f, 62, 94 + 62 * i + 12, 20, SURF) for i in range(1, 5)]
        check(got == ['Note number 4', 'Note number 3', 'Note number 2', 'Note number 1'], f'notifications: under the now-playing card five of the six notes ({got})')
        check(all_bg(f, 0, 320, 404, 412) and cen(f, 100, 120, 421, 'Clear all', ACC) and f.at(315, 100) != BG,
              'notifications: the sixth is not drawn under "Clear all" (it was): the notes end at y 404, and the mark at the right edge says there is more')
    sent = re.findall(r'^note-sent (\d) (\d+)\s*$', txt, re.M)
    refused = re.findall(r'^.*plumb: .*$', txt, re.M)
    check(sent == [(str(i), '0') for i in range(6)] and not refused,
          f'notifications: six sent one after the other with Music paused, no time between them: each taken, status 0, none refused (sent {sent}, refusals {refused}); until 2026-12-16 the port held one message, the chime waited 0.5 s for the output, and a note sent meanwhile was lost')
    f = need('po-notes-scrolled')
    if f:
        got = K.read_cells(f, 62, 356, 20, SURF)
        check(got == 'Note number 0' and K.text_at(f, 62, 62, 'Paused', DIM) and all_bg(f, 0, 320, 86, 88) and all_bg(f, 0, 320, 404, 412),
              f'notifications: dragged up: the oldest note is in the box ("{got}"), the now-playing card and "Clear all" stay where they are')
    f = need('po-notes-press')
    g = need('po-notes-dismissed')
    if f and g:
        check(f.at(14, 185) == lit(0x1a1a24), 'notifications: the note under the finger is lit')
        got = [K.read_cells(g, 62, 94 + 62 * i + 12, 20, SURF) for i in range(1, 5)]
        check(got == ['Note number 4', 'Note number 2', 'Note number 1', 'Note number 0'], f'notifications: lifted: that note ("Note number 3") is dismissed, five fit the box ({got})')
    f = need('po-notes-cleared')
    if f:
        check(all_bg(f, 0, 320, 90, 450) and K.text_at(f, 62, 62, 'Paused', DIM), 'notifications: "Clear all": none left, no button, the now-playing card stays')

    f = need('po-notes-utf8')
    if f:
        l1 = K.read_cells(f, 62, 106, 40, SURF)
        l2 = K.read_cells(f, 62, 124, 28, SURF)
        check(l1 == 'Gr\u00fc\u00dfe aus M\u00fcnchen, und noch viel mehr' and l2 == 'Text dahinter am Ende',
              f'notifications: a long text with characters of two bytes is broken at a word by its characters, not its bytes ("{l1}" / "{l2}")')

    # ---- a second of the notifications' ages: eight damage rectangles
    a, b = ctl('po-notes-sec'), ctl('po-notes-sec-2')
    if a and b:
        px = b[1] - a[1]
        print(f'    one second of five notes\' ages: {px // 2} pixels a commit')
        check(b[0] - a[0] == 2 and px <= 2 * 4500, f'notifications: two seconds of five ages: {px} pixels in {b[0] - a[0]} commits (the ages alone: /dev/draw keeps eight damage rectangles; with four the rows between them were sent too)')
    else:
        check(False, 'notifications: the counters of po-notes-sec are missing')

    # ---- a sound file with a name of 75 bytes
    check(re.search(r'^longname-cp 0\s*$', txt, re.M) is not None and re.search(r'^longname-plumb 0\s*$', txt, re.M) is not None,
          'a sound file with a name of 75 bytes: cp to the card and plumb, status 0 each')
    f = need('po-longname-play')
    if f:
        check(K.text_at(f, 100, 50, 'Zz a song who...', TXT, 2), 'Music: the plumbed file with the long name plays, its name cut with "..." on the card (Music kept paths of 63 bytes: "cannot play that file")')
    f = need('po-longname-list')
    if f:
        got = [K.read_cells(f, 44, 334 + 40 * i, 44, BG).rstrip() for i in range(3)] + [K.read_cells(f, 44, 334 + 40 * 3, 44, SURF).rstrip()]   # (the last row is the chosen one: lit)
        check('Zz a song whose name goes on and on to ...' in got, f'Music: opened again, the file with the long name is in its list ({got}); it was left out, and nothing said so')

    # ---- Audiobooks
    f = need('po-books')
    if f:
        got = [K.read_cells(f, 24, 128 + 58 * i, 20, SURF) for i in range(6)]
        check(got == [f'Book number {i}' for i in range(1, 7)] and f.at(315, 130) != BG, f'Audiobooks: nine books, six in the box, the mark at the right edge ({got})')
    f = need('po-books-scrolled')
    if f:
        check(K.read_cells(f, 24, 430, 20, SURF) == 'Twelve' and K.read_cells(f, 24, 140, 20, SURF) == 'Book number 4' and all_bg(f, 0, 320, 105, 120)
              and K.text_at(f, 96, 46, 'Audiobooks', TXT, 2),
              'Audiobooks: the library dragged to its end: "Twelve" is the last row, the rows cut at the box\'s top, the head as it was')
    f = need('po-books-twelve')
    if f:
        check(K.text_at(f, 58, 32, 'Twelve', TXT) and K.text_at(f, 58, 50, 'Chapter 1 of 12', DIM), 'Audiobooks: "Twelve" tapped where it is now: the book opens, 12 chapters')
    f = need('po-chapters')
    if f:
        got = [K.read_cells(f, 24, 92 + 40 * i, 12, BG if i else SURF) for i in range(10)]
        check(got == [f'{i}  {i} Part' for i in range(1, 11)] and f.at(315, 90) != BG, f'Audiobooks: the chapter list: ten of twelve rows ({got})')
    f = need('po-chapters-flung')
    if f:
        got = [K.read_cells(f, 24, 92 + 40 * i, 12, BG) for i in range(8, 10)]
        check(got == ['11  11 Part', '12  12 Part'], f'Audiobooks: the chapter list flung: it ran to its end ({got})')
    f = need('po-chapter-12')
    if f:
        check(K.text_at(f, 58, 50, 'Chapter 12 of 12', DIM), 'Audiobooks: the last chapter tapped where it is now: chapter 12 of 12')
    f = need('po-books-btnpress')
    if f:
        check(f.at(130, 288) == lit(0x4a9eff), 'Audiobooks: the play button under the finger is lit')
    f = need('po-edge-tap-back')
    if f:
        check(K.text_at(f, 96, 46, 'Audiobooks', TXT, 2) and K.read_cells(f, 24, 430, 20, SURF) == 'Twelve',
              'a tap on the back key at x 26 whose finger rolled 8 px inwards in 20 ms: a tap (the library), not an edge swipe')
    f = need('po-edge-tap-row')
    if f:
        check(K.text_at(f, 58, 32, 'Twelve', TXT) and K.text_at(f, 58, 50, 'Chapter ', DIM),
              'a tap on a list row at x 26 that rolled the same: a tap ("Twelve": back to the book, its player)')

    # ---- Files and the editor
    f = need('po-files-long')
    if f:
        nm = K.read_cells(f, 48, 70, 46, BG)
        meta = K.read_cells(f, 48, 86, 40, BG)
        check(nm == 'a-very-long-file-name-that-does-not-fit-o...' and all_bg(f, 312, 320, 64, 100), f'Files: a name longer than the row ends in "..." ("{nm}")')
        check(meta == '6 B  2026-12-12 14:30', f'Files: the date is the zone\'s time, as the bar\'s clock ("{meta}"; it was UTC, 20:30)')
    f = need('po-editor-title')
    if f:
        t = K.read_cells(f, 6, 27, 19, BAR)
        t2 = K.read_cells(f, 6, 41, 19, BAR)
        check(t == 'a-very-long-file...' and t2 == '6 B' and K.text_at(f, 6, 41, '6 B', DIM),
              f'the editor: a long name in the toolbar ends in "..." at 19 characters, 4 pixels short of the first button, and under it is the size ("{t}", "{t2}")')
        check(all(f.at(x, y) == BAR for x in range(120, 124) for y in range(20, 60)) and f.at(124, 40) == SURF and f.at(317, 40) == SURF
              and f.at(143, 24) == SURF and f.at(143, 55) == SURF and f.at(143, 23) == BAR and f.at(143, 56) == BAR and f.at(160, 60) == BG,
              'the editor: the toolbar is 40 pixels, its buttons 38 x 32 from x 124 to 317 (they were 32 x 22: small for a finger)')
    f = need('po-editor-sel')
    if f:
        t = K.read_cells(f, 6, 41, 19, BAR)
        check(t == 'tap, arrows: select' and K.read_cells(f, 6, 27, 19, BAR) == '*a-very-long-fil...',
              f'the editor: Sel\'s message is whole, under the name ("{t}"; it was "selecting: tap or use th")')
    f = need('po-editor-strip')
    if f:
        t = K.read_cells(f, 10, 263, 50, K.c565(0x3a1a24))
        check(t == 'unsaved changes: save or close first' and K.kb_shown(f), f'the editor: a message longer than the toolbar\'s place is shown whole in a strip above the keyboard ("{t}")')
    f = need('po-editor-saveas')
    if f:
        check(f.at(40, 165) == PRI and f.at(160, 177) == K.c565(0x24243a) and cen(f, 208, 80, 171, 'Cancel', TXT),
              'the editor: "Save as" has Save and Cancel, nothing between them (an empty button was there)')

    # ---- the terminal full of colours
    def scene(tag):
        m = re.search(r'^' + tag + r'\n\s*(\d+)\s+\d+\s+(\d+)', txt, re.M)
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

    f = need('po-term-colours')
    g = need('po-term-colours-osk')
    if f and g:
        L = K.term_lines(f, 35)
        check(not K.kb_shown(f) and all(l == 'ab' * 26 for l in L[:34]) and L[34].startswith('hamsh$'),
              'a terminal full of colours (26 runs a row, 35 rows): every row is drawn (the list was cut at 256 ops: ten rows were)')
        L = K.term_lines(g, 20)
        check(K.kb_shown(g) and all(l == 'ab' * 26 for l in L[:19]) and L[19].startswith('hamsh$'),
              '... with the keyboard up: all 20 rows and the keyboard are drawn (half the rows and no keyboard were)')
        s1, s2 = scene('po-scene-1'), scene('po-scene-2')
        print(f'    the scene: {s1[0]} ops, {s1[1]} bytes; with the keyboard {s2[0]} ops, {s2[1]} bytes')
        check(0 < s1[0] < 256 and 0 < s2[0] < 256 and s1[1] < 8000 and s2[1] < 8000, f'... both lists are within /dev/draw\'s 256 ops and 8 KB ({s1}, {s2})')

    # ---- the bar's battery (drivers/battery.ad, /dev/battery; the model's gauge)
    def part(tag, n):
        ls = [l.rstrip() for l in txt.replace('\r', '').split('\n')]
        for i, l in enumerate(ls):
            if l == tag:
                return ls[i + 1:i + 1 + n]
        return []

    # flick --help (2026-12-16)
    hp = part('po-help', 6)
    check(re.search(r'^fh-0$', txt, re.M) is not None and hp[:1] == ['usage: flick [-d DIM_SECONDS] [-o OFF_SECONDS] [-m MINUTE_MS] [-r N]'] and len(hp) == 6 and all(len(l) <= 53 for l in hp[1:]),
          f'flick --help: the usage and its options on standard output, status 0, the lines after the first fit the terminal ({hp[:2]})')
    check(re.search(r'^fz-2$', txt, re.M) is not None and part('po-help-z', 1) == ['usage: flick [-d DIM_SECONDS] [-o OFF_SECONDS] [-m MINUTE_MS] [-r N]'],
          f'flick -z: the usage on standard error, status 2 ({part("po-help-z", 1)})')
    OK, YEL = K.c565(0x4ade80), K.c565(0xfacc15)
    f = need('po-batt-none')
    if f:
        m, mx = K.bar_mem(f)
        check(K.bar_batt(f) is None and m is not None and mx + 6 * len(m) == 314 and 'battery' not in ' '.join(part('po-nobatt', 1)),
              f'the bar without a gauge: no /dev/battery, no battery drawn, the number ends at x 314 ("{m}")')
    for name, want, what in (('po-batt-87', (OK, 11), '87 %: green, 11 of 12 pixels'), ('po-batt-15', (YEL, 2), '15 %: yellow, 2 pixels'),
                             ('po-batt-5', (ACC, 1), '5 %: red, 1 pixel'), ('po-batt-chg', (PRI, 8), '60 % and charging: blue, 8 pixels')):
        f = need(name)
        if f:
            m, mx = K.bar_mem(f)
            check(K.bar_batt(f) == want and m is not None and mx + 6 * len(m) == 294, f'the bar\'s battery, a gauge at {what}; the number ends at x 294 ("{m}", {K.bar_batt(f)})')
    check(part('po-batt', 1) == ['87 3950 discharging'], f'/dev/battery reads "87 3950 discharging" ({part("po-batt", 1)})')
    a, b = ctl('po-batt-a'), ctl('po-batt-b')
    if a and b:
        print(f'    the battery from 87 % to 80 %: {b[1] - a[1]} pixels in {b[0] - a[0]} commits (7 s; the charge\'s bar is 11 x 6)')
    check(a is not None and b is not None and b[0] > a[0] and b[1] - a[1] <= 66 + 2 * 420 + 1300,
          'a new level is drawn as the charge\'s bar only (66 pixels; beside it in the 7 s at most the number twice and the touch of the session)')
    f = need('po-batt-unk')
    if f:
        check(K.bar_batt(f) is None and part('po-batt-unk', 1) == ['- 3900 -'], f'a gauge that knows no percent ("- 3900 -"): no battery drawn ({part("po-batt-unk", 1)})')
    f = need('po-batt-gone')
    if f:
        m, mx = K.bar_mem(f)
        g = ' '.join(part('po-batt-gone', 2))
        check(K.bar_batt(f) is None and mx + 6 * len(m or '') == 314 and 'no reading' in g, f'the gauge has no reading: the read fails ("{g}"), the battery is gone from the bar')

    print(f'[kitpolish_check] {checks} checks, {fails} failed')
    return fails


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:4]))
