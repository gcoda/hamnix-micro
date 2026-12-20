/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Copyright (C) 2026 David Hamner */
/* Hamnix Micro -- plcrt: the PLC scan cycle (plcrt.h says what is assumed
 * of RuSTy's code).  The cycle is fixed: each one is due cycle_ms after the
 * one before; one whose work ends after the next is due counts as an
 * overrun, and the next starts at once, due cycle_ms from then (no burst of
 * cycles to catch up).  The sleep is clock_nanosleep to an absolute time:
 * the runner's poll_oneoff, which sleeps in the kernel to the millisecond. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "plcrt.h"

struct plcrt_stats plcrt_stats;

uint64_t plcrt_now_us(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000u + (uint64_t)t.tv_nsec / 1000u;
}

static void sleep_until_us(uint64_t us)
{
    struct timespec t = { (time_t)(us / 1000000u), (long)(us % 1000000u) * 1000 };
    while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL) == EINTR)
        ;
}

/* Said once, then the file is left out. */
static void give_up(struct plc_io *p, const char *what)
{
    fprintf(stderr, "plcrt: %s: %s: %s (left out)\n", p->path, what, strerror(errno));
    if (p->fd >= 0) close(p->fd);
    p->fd = -1;
}

static void io_open(struct plc_io *io, unsigned n)
{
    for (unsigned i = 0; i < n; i++) {
        io[i].written = 0;
        io[i].fd = open(io[i].path, io[i].dir == PLC_IN ? O_RDONLY : O_WRONLY);
        if (io[i].fd < 0) give_up(&io[i], "open");
    }
}

static void io_read(struct plc_io *io, unsigned n)
{
    char b[24];
    for (unsigned i = 0; i < n; i++) {
        struct plc_io *p = &io[i];
        if (p->dir != PLC_IN || p->fd < 0) continue;
        ssize_t r = lseek(p->fd, 0, SEEK_SET) < 0 ? -1 : read(p->fd, b, sizeof b - 1);
        if (r < 0) { give_up(p, "read"); continue; }
        b[r] = 0;
        switch (p->type) {
        case PLC_BOOL: *(uint8_t *)p->var = strtol(b, NULL, 10) != 0; break;
        case PLC_INT:  *(int16_t *)p->var = (int16_t)strtol(b, NULL, 10); break;
        case PLC_DINT: *(int32_t *)p->var = (int32_t)strtol(b, NULL, 10); break;
        case PLC_REAL: *(float *)p->var = strtof(b, NULL); break;
        }
    }
}

static void io_write(struct plc_io *io, unsigned n)
{
    char b[24];
    for (unsigned i = 0; i < n; i++) {
        struct plc_io *p = &io[i];
        if (p->dir != PLC_OUT || p->fd < 0) continue;
        int32_t v = 0;
        int len = 0;
        switch (p->type) {
        case PLC_BOOL: v = *(uint8_t *)p->var != 0; len = snprintf(b, sizeof b, "%d", (int)v); break;
        case PLC_INT:  v = *(int16_t *)p->var; len = snprintf(b, sizeof b, "%d", (int)v); break;
        case PLC_DINT: v = *(int32_t *)p->var; len = snprintf(b, sizeof b, "%d", (int)v); break;
        case PLC_REAL: memcpy(&v, p->var, 4); len = snprintf(b, sizeof b, "%g", (double)*(float *)p->var); break;
        }
        if (p->written && v == p->last) continue;
        if (lseek(p->fd, 0, SEEK_SET) < 0 || write(p->fd, b, (size_t)len) != len) {
            give_up(p, "write");
            continue;
        }
        p->last = v;
        p->written = 1;
    }
}

int plcrt_run(const struct plcrt_config *c)
{
    uint64_t period = (uint64_t)(c->cycle_ms ? c->cycle_ms : 1) * 1000u;
    unsigned div = c->frame_div ? c->frame_div : 1;
    io_open(c->io, c->nio);
    if (c->init) c->init();
    uint64_t due = plcrt_now_us();
    for (;;) {
        uint64_t t0 = plcrt_now_us();
        io_read(c->io, c->nio);
        c->scan();
        io_write(c->io, c->nio);
        uint64_t t1 = plcrt_now_us();
        struct plcrt_stats *s = &plcrt_stats;
        s->cycles++;
        s->scan_us = (uint32_t)(t1 - t0);
        if (s->scan_us > s->scan_max_us) s->scan_max_us = s->scan_us;
        int stop = 0;
        if (c->frame && s->cycles % div == 0) stop = c->frame(c->arg);
        if (stop || (c->max_cycles && s->cycles >= c->max_cycles)) break;
        uint64_t t2 = plcrt_now_us();
        s->cycle_us = (uint32_t)(t2 - t0);
        if (s->cycle_us > s->cycle_max_us) s->cycle_max_us = s->cycle_us;
        due += period;
        if (t2 >= due) {
            s->overruns++;
            due = t2;               /* start again from now */
        } else {
            sleep_until_us(due);
        }
    }
    for (unsigned i = 0; i < c->nio; i++)
        if (c->io[i].fd >= 0) { close(c->io[i].fd); c->io[i].fd = -1; }
    return 0;
}
