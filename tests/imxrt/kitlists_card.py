#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""kitlists_card.py OUT GEN

The large folders of tests/imxrt/kitlists.sh's card, made on the PC (as many
files made in the guest, one at a time, would take minutes): OUT/fx for the
Files app, OUT/lib for Audiobooks (bound over /sd/books by the session).
GEN is tests/imxrt/mp3_gen.py's output (a chapter of its books is tagged
here with 100 chapter marks).  The card has 2 MB: tests/imxrt/kitlists.sh
takes /sd/books and /sd/mp3 off it first (the session uses neither).

  fx/   f000.txt .. f499.txt (empty), the folders d1, d2 and zdir, and a file
        whose name has 78 bytes ("zz a file name ...", last in the order)
  lib/  300 books: "A book whose name is rather longer than forty bytes, as
        names are.wav", "Long chapters" (three files with names of 67
        bytes), "Many" (500 files of 0.05 s, 001.wav .. 500.wav), "Marks.mp3"
        ("Short Stories/1 Opening.mp3", 40 s, with 100 chapter marks 0.4 s
        apart, the tag listing them out of order; marks 50 and 51 have no
        title) and
        Volume 001.wav .. Volume 296.wav (empty: a book that does not play);
        and "Not a book", a folder without a sound file (not listed)
"""
import os
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mp3_gen as G  # noqa: E402


def wav8(path, secs, hz=0, rate=8000):
    """An 8-bit mono WAV (silence, or a square wave of hz)."""
    n = int(rate * secs)
    if hz:
        data = bytes(160 if (i * hz * 2 // rate) % 2 else 96 for i in range(n))
    else:
        data = bytes([128]) * n
    with open(path, 'wb') as f:
        f.write(b'RIFF' + struct.pack('<I', 36 + n) + b'WAVE' + b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, rate, rate, 1, 8)
                + b'data' + struct.pack('<I', n) + data)


def main(out, gen):
    fx = os.path.join(out, 'fx')
    lib = os.path.join(out, 'lib')
    for d in ('d1', 'd2', 'zdir'):
        os.makedirs(os.path.join(fx, d), exist_ok=True)
    for i in range(500):
        open(os.path.join(fx, 'f%03d.txt' % i), 'wb').close()
    with open(os.path.join(fx, 'zz a file name of more than sixty-three bytes, read whole when tapped.txt'), 'w') as f:
        f.write('long-name-file\n')
    os.makedirs(os.path.join(lib, 'Long chapters'), exist_ok=True)
    os.makedirs(os.path.join(lib, 'Many'), exist_ok=True)
    os.makedirs(os.path.join(lib, 'Not a book'), exist_ok=True)
    open(os.path.join(lib, 'Not a book', 'notes.txt'), 'w').write('no sound here\n')
    wav8(os.path.join(lib, 'A book whose name is rather longer than forty bytes, as names are.wav'), 0.25, 500)
    for i in range(3):
        wav8(os.path.join(lib, 'Long chapters', '%d A chapter file whose name has more than forty-eight bytes in it.wav' % (i + 1)), 0.5, 400 + 100 * i)
    for i in range(500):
        wav8(os.path.join(lib, 'Many', '%03d.wav' % (i + 1)), 0.05)
    for i in range(296):
        open(os.path.join(lib, 'Volume %03d.wav' % (i + 1)), 'wb').close()
    # Marks.mp3: a 40 s chapter of Short Stories with 100 marks
    src = open(os.path.join(gen, 'books', 'Short Stories', '1 Opening.mp3'), 'rb').read()
    tag = 0
    if src[:3] == b'ID3':
        tag = 10 + ((src[6] & 127) << 21 | (src[7] & 127) << 14 | (src[8] & 127) << 7 | (src[9] & 127))
    marks = []
    for i in range(100):
        start = i * 400
        if i + 1 in (50, 51):
            marks.append(G.frame('CHAP', ('m%d' % i).encode() + b'\0' + struct.pack('>IIII', start, start + 400, 0xffffffff, 0xffffffff)))
        else:
            marks.append(G.chap('m%d' % i, start, start + 400, 'Mark %03d' % (i + 1)))
    random.Random(17).shuffle(marks)
    with open(os.path.join(lib, 'Marks.mp3'), 'wb') as f:
        f.write(G.id3([G.text('TIT2', 'Marks')] + marks) + src[tag:])


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
