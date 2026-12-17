/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Copyright (C) 2026 David Hamner */
/* Hamnix Micro -- the icons of /dev/draw's `icon` op (drivers/display/
 * draw.ad): Lucide icons (third_party/lucide, ISC licence), turned into
 * 4-bit alpha masks at build time by scripts/lucide2mask.py (the list of
 * icons and sizes is ICONS in the Makefile).  The table is constant: it stays
 * in flash.  Two pixels a byte, the left one in the high nibble; 15 is fully
 * covered.
 *
 * Also the Hamnix logo (docs/img/logo.svg, David Hamner's drawing), turned
 * into C tables at build time by scripts/logo2c.py: the icons `hamnix`
 * and `hamnix16` (flick's System app) and the panel's boot splash (drivers/display/
 * ccon.ad), a 1-bit picture as runs.                                       */
struct hmicro_icon {
    const char *name;
    unsigned short w, h;
    unsigned int off;
};
#include "icons.h"
#include "logo.h"

/* The icon called s[0..n), or -1. */
int hmicro_icon_find(const unsigned char *s, unsigned int n)
{
    for (int i = 0; i < HMICRO_ICONS; i++) {
        const char *p = hmicro_icons[i].name;
        unsigned int k = 0;
        while (k < n && p[k] && (unsigned char)p[k] == s[k])
            k++;
        if (k == n && p[k] == 0)
            return i;
    }
    for (int i = 0; i < HMICRO_LOGOS; i++) {      /* then the logo's: HMICRO_ICONS + i */
        const char *p = hmicro_logos[i].name;
        unsigned int k = 0;
        while (k < n && p[k] && (unsigned char)p[k] == s[k])
            k++;
        if (k == n && p[k] == 0)
            return HMICRO_ICONS + i;
    }
    return -1;
}

static const struct hmicro_icon *icon(unsigned int i)
{
    if (i < HMICRO_ICONS)
        return &hmicro_icons[i];
    if (i < HMICRO_ICONS + HMICRO_LOGOS)
        return &hmicro_logos[i - HMICRO_ICONS];
    return 0;
}

unsigned int hmicro_icon_w(unsigned int i) { return icon(i) ? icon(i)->w : 0; }
unsigned int hmicro_icon_h(unsigned int i) { return icon(i) ? icon(i)->h : 0; }

const unsigned char *hmicro_icon_bits_of(unsigned int i)
{
    if (i >= HMICRO_ICONS && i < HMICRO_ICONS + HMICRO_LOGOS)
        return hmicro_logo_bits + hmicro_logos[i - HMICRO_ICONS].off;
    return hmicro_icon_bits + (i < HMICRO_ICONS ? hmicro_icons[i].off : 0);
}

/* The boot splash: its size, and its runs (scripts/logo2c.py). */
unsigned int hmicro_splash_w(void) { return HMICRO_SPLASH_W; }
unsigned int hmicro_splash_h(void) { return HMICRO_SPLASH_H; }
unsigned int hmicro_splash_n(void) { return HMICRO_SPLASH_N; }
const unsigned char *hmicro_splash_rle(void) { return hmicro_splash_rle_; }
