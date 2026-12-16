/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Copyright (C) 2026 David Hamner */
/* Hamnix Micro -- the glyphs of the colour panel's text console
 * (drivers/display/ccon.ad): the printable ASCII of the public-domain
 * misc-fixed 6x13 font (third_party/misc-fixed-6x13/6x13.bdf), turned into
 * a table at build time by scripts/bdf2c.py.  One function gives Adder code
 * a glyph's 13 rows; bit 7 of each byte is the left-most pixel.  The table is
 * constant: it stays in flash (1,235 bytes).
 *
 * hmicro_font6x13u() is for text that is Unicode (/dev/draw's `glyphs`,
 * drivers/display/draw.ad): ASCII, Latin-1 (U+00A0..U+00FF) and a few signs
 * of text messages (dashes, curly quotes, the bullet, the ellipsis, the
 * euro and trade mark signs) from the same font, and a hollow box for
 * every other character: 107 glyphs more, 1.6 KB.                          */
#include "font6x13.h"

const unsigned char *hmicro_font6x13(unsigned int c)
{
    if (c < 0x20 || c > 0x7E)
        c = '?';
    return font6x13[c - 0x20];
}

const unsigned char *hmicro_font6x13u(unsigned int c)
{
    unsigned int lo = 0, hi = FONT6X13_NX;

    if (c >= 0x20 && c <= 0x7E)
        return font6x13[c - 0x20];
    while (lo < hi) {                   /* font6x13_xcp is in ascending order */
        unsigned int m = (lo + hi) / 2;
        if (font6x13_xcp[m] == c)
            return font6x13_x[m];
        if (font6x13_xcp[m] < c)
            lo = m + 1;
        else
            hi = m;
    }
    return font6x13_x[FONT6X13_NX];     /* the box */
}
