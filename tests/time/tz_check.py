#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""tz_check.py OUTPUT-OF-tz_host

Every line lib/tz.ad printed on the PC (tests/time/tz_host.ad) against the
C library's answer for the same POSIX TZ string (Python's time.localtime
after time.tzset(), which is glibc's parser and calendar: not this tree's
code).  Lines:

  z ZONE T OFFSET DST NAME Y M D h m s WEEKDAY YEARDAY BACK
      at UTC second T the zone's offset, summer time, name and date; BACK is
      the UTC second the library gives for that wall clock, which must show
      the same wall clock (in the hour a clock shows twice it may be either)
  bad I RC OFF DST      a string that is no TZ string: refused, zone UTC
  norule 1              summer time without a rule = the United States' rule
  civil ..., back ...   the calendar before 1970, in 2100, on a leap day

Exit status 0 if every line is right; the count of lines is printed."""
import calendar
import os
import sys
import time

ZONES = ["UTC0", "CST6CDT,M3.2.0,M11.1.0", "CET-1CEST,M3.5.0,M10.5.0/3", "AEST-10AEDT,M10.1.0,M4.1.0/3", "<+0530>-5:30",
         "NZST-12NZDT,M9.5.0,M4.1.0/3", "<-03>3", "GMT0BST,M3.5.0/1,M10.5.0", "XXX3YYY,J60/0,J300/1:30", "AAA-2BBB,59,299",
         "NST3:30NDT,M3.2.0,M11.1.0", "PST8PDT7,M3.2.0/2:00:00,M11.1.0/2:00:00"]
NBAD = 13
fails = 0
counts = {}
cur = None


def bad(msg):
    global fails
    fails += 1
    if fails <= 20:
        print("[tz] FAIL: " + msg)


def zone(i):
    global cur
    if cur != i:
        os.environ["TZ"] = ZONES[i]
        time.tzset()
        cur = i


def fields(t):
    lt = time.localtime(t)
    return [lt.tm_gmtoff, 1 if lt.tm_isdst > 0 else 0, lt.tm_zone, lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_hour, lt.tm_min, lt.tm_sec,
            (lt.tm_wday + 1) % 7, lt.tm_yday - 1]


seen_bad = set()
tail = set()
for line in open(sys.argv[1]):
    w = line.split()
    if not w:
        continue
    if w[0] == "z":
        zi, t = int(w[1]), int(w[2])
        zone(zi)
        want = fields(t)
        got = [int(w[3]), int(w[4]), w[5]] + [int(x) for x in w[6:14]]
        counts[zi] = counts.get(zi, 0) + 1
        if got != want:
            bad("%s at %d: the library says %r, the C library %r" % (ZONES[zi], t, got, want))
        back = int(w[14])
        if fields(back)[3:9] != want[3:9]:
            bad("%s: the wall clock of %d taken back to UTC gives %d, which shows another wall clock" % (ZONES[zi], t, back))
    elif w[0] == "bad":
        seen_bad.add(int(w[1]))
        if w[2:] != ["-1", "0", "0"]:
            bad("a string that is no TZ string (#%s) was not refused with the zone left UTC: %r" % (w[1], w[2:]))
    elif w[0] == "noparse":
        bad("a zone of the list was refused: " + " ".join(w[1:]))
    elif w[0] == "norule":
        tail.add("norule")
        if w[1] != "1":
            bad("summer time without a rule is not the United States' rule")
    elif w[0] == "civil":
        tail.add("civil" + w[1])
        t = int(w[1])
        g = time.gmtime(t)
        want = [g.tm_year, g.tm_mon, g.tm_mday, g.tm_hour, g.tm_min, g.tm_sec, (g.tm_wday + 1) % 7, g.tm_yday - 1]
        if [int(x) for x in w[2:10]] != want:
            bad("the calendar at %d: %r, the C library %r" % (t, w[2:10], want))
    elif w[0] == "back":
        tail.add("back")
        want = [calendar.timegm((1969, 12, 31, 23, 59, 59)), calendar.timegm((2100, 1, 1, 0, 0, 0)), calendar.timegm((2028, 2, 29, 12, 0, 0))]
        if [int(x) for x in w[1:4]] != want:
            bad("dates to seconds: %r, the C library %r" % (w[1:4], want))
    else:
        bad("a line that is none of the test's: " + line.strip())
for i in range(len(ZONES)):
    if counts.get(i, 0) < 9000:
        bad("zone %s: %d lines, at least 9000 expected" % (ZONES[i], counts.get(i, 0)))
if seen_bad != set(range(NBAD)):
    bad("the strings that are no TZ strings: %d of %d answered" % (len(seen_bad), NBAD))
if tail != {"norule", "civil-1", "civil4102444800", "back"}:
    bad("the last lines are missing: %r" % sorted(tail))
n = sum(counts.values())
if fails:
    print("[tz] %d of %d lines wrong" % (fails, n))
    sys.exit(1)
print("[tz] ok: %d times in %d zones as the C library has them (offset, summer time, name, date, and back); %d strings refused; the calendar before 1970 and in 2100" % (n, len(ZONES), NBAD))
