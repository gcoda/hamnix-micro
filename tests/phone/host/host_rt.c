// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David Hamner
// The port of tests/phone/host/phonehost.ad to the PC: lines in, lines out.
#include <stdio.h>
#include <string.h>
#include <unistd.h>

long ph_readline(char *buf, unsigned long cap) {
    if (!fgets(buf, (int)cap, stdin)) return -1;
    unsigned long n = strlen(buf);
    while (n && (buf[n - 1] == '\n' || buf[n - 1] == '\r')) buf[--n] = 0;
    return (long)n;
}
void ph_write(const char *buf, unsigned long n) { fwrite(buf, 1, n, stdout); }
void ph_flush(void) { fflush(stdout); }
