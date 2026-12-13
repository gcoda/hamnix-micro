/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Copyright (C) 2026 David Hamner */
/* tests/crypto/host_sys.c -- the system calls lib/tls and lib/crypto/rand.ad
 * name, for their known-answer tests on the PC (tests/crypto/host.sh): files
 * through the C library; the network's calls (lib/net/dial.ad, linked but
 * never called by the tests) fail. */
#include <fcntl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
long sys_open(const char *p) { return open(p, O_RDONLY); }
long sys_open_mode(const char *p, int m) { return open(p, m); }
long sys_open_write(const char *p) { return open(p, O_WRONLY | O_CREAT | O_TRUNC, 0600); }
long sys_read(int fd, void *b, unsigned long n) { return read(fd, b, n); }
long sys_read_nb(int fd, void *b, unsigned long n) { return read(fd, b, n); }
long sys_close(int fd) { return close(fd); }
long sys_chmod(const char *p, unsigned m) { return chmod(p, m); }
unsigned long sys_get_jiffies(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 100 + t.tv_nsec / 10000000; }
long sys_getpid(void) { return getpid(); }
long sys_remove(const char *p) { (void)p; return -1; }
long sys_socketpair(int a, int b, int c, int *sv) { (void)a; (void)b; (void)c; (void)sv; return -1; }
long sys_srv_post(const char *a, int b) { (void)a; (void)b; return -1; }
long sys_srv_open(const char *a) { (void)a; return -1; }
long sys_mount(int a, int b, const char *c, int d, const char *e) { (void)a; (void)b; (void)c; (void)d; (void)e; return -1; }
long sys_stat_p9(const char *a, void *b, unsigned long c) { (void)a; (void)b; (void)c; return -1; }
long sys_errstr(void *a, unsigned long b) { (void)a; (void)b; return -1; }
