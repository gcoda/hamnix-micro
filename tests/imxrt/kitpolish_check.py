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

    # ---- the Clock
    f = need('po-clock')
    if f:
        check(K.title(f, 'Clock') and cen(f, 0, 320, 270, 'CST', DIM), 'Clock: under the zone\'s time of day the zone\'s name, "CST" (it said "UTC")')

    # ---- Files and the editor
    f = need('po-files-long')
    if f:
        nm = K.read_cells(f, 48, 70, 46, BG)
        meta = K.read_cells(f, 48, 86, 40, BG)
        check(nm == 'a-very-long-file-name-that-does-not-fit-o...' and all_bg(f, 312, 320, 64, 100), f'Files: a name longer than the row ends in "..." ("{nm}")')
        check(meta == '6 B  2026-12-12 14:30', f'Files: the date is the zone\'s time, as the bar\'s clock ("{meta}"; it was UTC, 20:30)')
    f = need('po-editor-title')
    if f:
        t = K.read_cells(f, 6, 28, 24, BAR)
        check(t == 'a-very-long-file-nam...', f'the editor: a long name in the toolbar ends in "..." a character short of the first button ("{t}")')
    f = need('po-editor-sel')
    if f:
        t = K.read_cells(f, 6, 28, 24, BAR)
        check(t == 'tap or arrows select', f'the editor: Sel\'s message is whole ("{t}"; it was "selecting: tap or use th")')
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

    print(f'[kitpolish_check] {checks} checks, {fails} failed')
    return fails


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:4]))
