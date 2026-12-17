#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""kitutf8_card.py OUT GEN

The names outside ASCII of tests/imxrt/kitutf8.sh's card, made on the PC
(mtools copies them in, in a UTF-8 locale: tests/imxrt/kitutf8_fill.sh):

  music/  "Café – Ünïcödé.wav", "日本の歌.wav" (no glyphs in the panel's
          font: boxes) and "Ünïcödé 日本語の長い名前のファイルですとても長いです.wav"
          (more than the 64 bytes Music keeps of a name)
  books/Révérence – Été/  "1 Début.wav", "2 日本.wav"
  Ünï/    "Café – Ünïcödé 日本.txt" ("café au lait", then 60 CJK characters:
          a row of the editor's 52 and 8), "naïve.txt", and a
          name of 24 CJK characters (76 bytes: more than the 63 Files keeps)
  tags.mp3  GEN's "Tone mp3.mp3" (tests/imxrt/mp3_gen.py) with an ID3v2.3
          tag in every encoding: TIT2 UTF-16 with its byte-order mark and an
          emoji (a surrogate pair), TPE1 ISO-8859-1, TALB UTF-8 of 63 bytes
          (more than the 47 lib/mp3 keeps), chapter marks titled in UTF-16BE
          and in UTF-16 big-endian by its mark with half a surrogate pair
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mp3_gen as G  # noqa: E402

MUSIC = ["Café – Ünïcödé.wav", "日本の歌.wav", "Ünïcödé 日本語の長い名前のファイルですとても長いです.wav"]
BOOK = "Révérence – Été"
CHAPTERS = ["1 Début.wav", "2 日本.wav"]
FOLDER = "Ünï"
FILES = {"Café – Ünïcödé 日本.txt": "café au lait\n" + "日" * 60 + "\n", "naïve.txt": "naive\n", "日本語" * 8 + ".txt": "long\n"}


def wav8(path, secs, hz=0, rate=8000):
    n = int(rate * secs)
    data = bytes(160 if hz and (i * hz * 2 // rate) % 2 else 96 if hz else 128 for i in range(n))
    with open(path, 'wb') as f:
        f.write(b'RIFF' + struct.pack('<I', 36 + n) + b'WAVE' + b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, rate, rate, 1, 8)
                + b'data' + struct.pack('<I', n) + data)


def tags(src, dst):
    d = open(src, 'rb').read()
    if d[:3] == b'ID3':
        d = d[10 + ((d[6] & 127) << 21 | (d[7] & 127) << 14 | (d[8] & 127) << 7 | (d[9] & 127)):]
    t1 = G.frame('TIT2', b'\1\xff\xfe' + 'Café – 日本 \U0001F600'.encode('utf-16-le') + b'\0\0')
    t2 = G.frame('TPE1', b'\0' + 'Mötley Crüe'.encode('latin-1') + b'\0')
    t3 = G.frame('TALB', b'\3' + ('日本語' * 7).encode() + b'\0')
    c1 = G.frame('CHAP', b'c1\0' + struct.pack('>IIII', 0, 1000, 0xffffffff, 0xffffffff) + G.frame('TIT2', b'\2' + 'Ελληνικά'.encode('utf-16-be') + b'\0\0'))
    c2 = G.frame('CHAP', b'c2\0' + struct.pack('>IIII', 1000, 2000, 0xffffffff, 0xffffffff)
                 + G.frame('TIT2', b'\1\xfe\xff' + 'Chapître – 始まり'.encode('utf-16-be') + b'\xd8\x00' + 'x'.encode('utf-16-be') + b'\0\0'))
    open(dst, 'wb').write(G.id3([t1, t2, t3, c1, c2]) + d)


def main(out, gen):
    for d in ("music", os.path.join("books", BOOK), FOLDER):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    for i, n in enumerate(MUSIC):
        wav8(os.path.join(out, "music", n), 0.3, 300 + 100 * i)
    for i, n in enumerate(CHAPTERS):
        wav8(os.path.join(out, "books", BOOK, n), 0.5, 400 + 100 * i)
    for n, t in FILES.items():
        open(os.path.join(out, FOLDER, n), "w").write(t)
    tags(os.path.join(gen, "music", "Tone mp3.mp3"), os.path.join(out, "tags.mp3"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
