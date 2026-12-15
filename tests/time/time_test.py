#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""time_test.py BUILD_DIR MACHINE

The clock, the time zone, dates on files and SNTP (docs/handbook.md, "Time";
drivers/rtc/cmos.ad, drivers/timefiles.ad, lib/tz.ad, user/hamnix/date.ad,
user/progs/sntp.ad, fs/fat.ad).  Until 2026-12-12 every file the device
made was dated 1980-00-00 and `date` could only show UTC.

Two emulator runs (the QEMU board has no clock chip: the clock is not set
at boot; the Teensy's chip is tests/imxrt/rtc_test.py's):

  1  the build's card, QEMU's user-mode network with four SNTP servers of
     the test's own on 127.0.0.1 (an honest one, one that refuses, one
     whose clock is not synchronised, one that answers another request):
     - not set: date says so, /dev/time reads 0, files get no date (the
       card: FAT's first day)
     - date -s; /dev/time, /proc/realtime; the zone through /dev/timezone
       (kept in /etc/timezone), one that is no zone refused, $TZ for one
       command; every format letter against the C library's strftime for
       the same second and zone; summer time; date -s with a time alone,
       with @SECONDS
     - a file on the card and in memory: ls -l shows when it was written,
       in the zone; a file from before the clock was set shows none; an
       appended file's time moves, its creation time stays; a file older
       than half a year shows its year; ls -l of a directory
     - sntp: the clock set from the server, to the fraction; -q asks only;
       the three servers that must not be believed are not, and say why
     - the card on the PC: the directory entries' dates and times are the
       zone's wall clock; fsck.fat without a word
  2  a card with etc/timezone on it (written on the PC): the zone at boot
     is that one; a file the PC put on the card shows, in ls -l, the wall
     clock the PC's tools show for it

Exit status 0 if every check passed."""
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sd"))
import runlevel_card as rc  # noqa: E402

B = sys.argv[1]
W = os.path.join(B, "time-test")
rc.W = W
fails = 0
CST = "CST6CDT,M3.2.0,M11.1.0"
CET = "CET-1CEST,M3.5.0,M10.5.0/3"
NTP_UNIX = 2208988800


def check(cond, msg):
    global fails
    print(("[time] ok: " if cond else "[time] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def out(o):
    return [l for l in o.split("\n") if l and not l.startswith("hamsh$ ") and l != "0 0 0"]


def mt(*a):
    m = subprocess.run(list(a), capture_output=True, text=True)
    return m.returncode, m.stdout + m.stderr


def at(zone, t, fmt):
    """The C library's strftime for second t in a POSIX TZ zone."""
    os.environ["TZ"] = zone
    time.tzset()
    return time.strftime(fmt, time.localtime(t))


def epoch(zone, y, mo, d, h, mi, s):
    os.environ["TZ"] = zone
    time.tzset()
    return int(time.mktime((y, mo, d, h, mi, s, 0, 0, -1)))


def root_entries(img):
    """The 8.3 entries of the card's top directory: name -> (creation date, time, write date, time), as FAT's words decoded."""
    d = open(img, "rb").read()
    spc, rsvd, nfats = d[13], struct.unpack_from("<H", d, 14)[0], d[16]
    spf, rootc = struct.unpack_from("<I", d, 36)[0], struct.unpack_from("<I", d, 44)[0]
    data = (rsvd + nfats * spf) * 512
    fat = d[rsvd * 512:(rsvd + spf) * 512]
    out_ = {}
    c = rootc
    while 2 <= c < 0x0FFFFFF8:
        base = data + (c - 2) * spc * 512
        for o in range(0, spc * 512, 32):
            e = d[base + o:base + o + 32]
            if e[0] == 0:
                return out_
            if e[0] == 0xE5 or e[11] == 0x0F or e[11] & 8:
                continue
            name = e[0:8].decode("latin-1").rstrip() + ("." + e[8:11].decode("latin-1").rstrip() if e[8:11].strip() else "")

            def dt(date, tm):
                return "%04d-%02d-%02d %02d:%02d:%02d" % (1980 + (date >> 9), (date >> 5) & 15, date & 31, tm >> 11, (tm >> 5) & 63, (tm & 31) * 2)
            ct, cd, wt, wd = struct.unpack_from("<H", e, 14)[0], struct.unpack_from("<H", e, 16)[0], struct.unpack_from("<H", e, 22)[0], struct.unpack_from("<H", e, 24)[0]
            out_[name] = (dt(cd, ct), dt(wd, wt))
        c = struct.unpack_from("<I", fat, c * 4)[0] & 0x0FFFFFFF
    return out_


class Sntp(threading.Thread):
    """An SNTP server on 127.0.0.1 with a clock of its own (`base` at the moment it started) and a manner:
    good; kod (stratum 0); unsync (leap indicator 3); other (the answer to another request)."""

    def __init__(self, manner, base):
        threading.Thread.__init__(self, daemon=True)
        self.manner, self.base, self.t0 = manner, base, time.monotonic()
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", 0))
        self.port = self.s.getsockname()[1]
        self.asked = 0
        self.last = 0.0
        self.start()

    def now(self):
        return self.base + (time.monotonic() - self.t0)

    def run(self):
        while True:
            try:
                q, who = self.s.recvfrom(256)
            except OSError:
                return
            if len(q) < 48 or (q[0] & 7) != 3:
                continue
            self.asked += 1
            t = self.now()
            self.last = t
            sec, frac = int(t) + NTP_UNIX, int((t % 1) * (1 << 32))
            li, stratum, orig = 0, 2, q[40:48]
            if self.manner == "kod":
                stratum = 0
            elif self.manner == "unsync":
                li = 3
            elif self.manner == "other":
                orig = bytes(8)
            a = bytes([(li << 6) | (4 << 3) | 4, stratum, 6, 0xEC]) + bytes(8) + (b"RATE" if stratum == 0 else b"TEST")
            a += struct.pack(">II", sec - 10, 0) + orig + struct.pack(">II", sec, frac) + struct.pack(">II", sec, frac)
            self.s.sendto(a, who)


def dev_time(r):
    """/dev/time's four numbers."""
    o = out(r.sh("cat /dev/time"))
    return [int(x) for x in o[-1].split()]


def main():
    os.makedirs(W, exist_ok=True)
    card0, card1 = os.path.join(B, "sd.img"), os.path.join(W, "card-after-run1.img")
    servers = {m: Sntp(m, 1830000000.25) for m in ("good", "kod", "unsync", "other")}

    print("[time] --- run 1: the build's card and a network", flush=True)
    r = rc.Run(card0, ["-nic", "user,net=192.168.7.0/24,host=192.168.7.1"])
    o = out(r.sh("date ; echo d-$status ; cat /dev/time /dev/timezone ; date -u ; date +%s"))
    check(o[0] == "date: the clock is not set (date -s sets it)" and o[1] == "d-1" and re.match(r"^0 0 \d+ 1000$", o[2]) and o[3] == "UTC0"
          and o.count("date: the clock is not set (date -s sets it)") == 3,
          "the clock is not set at boot: date says so (status 1), /dev/time reads \"0 0 TICKS 1000\", the zone is UTC0 (%r)" % o[:4])
    o = out(r.sh("echo before > /sd/UNSET.TXT ; echo before > /tmp/unset ; ls -l /sd/UNSET.TXT /tmp/unset ; date -s 12:00 ; echo t-$status ; date -s soon ; echo g-$status"))
    check(len(o) == 6 and re.match(r"^-\S+ \S+ 7\t/sd/UNSET.TXT$", o[0]) and re.match(r"^-\S+ \S+ 7\t/tmp/unset$", o[1]) and "t-1" in o and "g-2" in o,
          "a file made now has no date in ls -l (the card, memory); date -s with a time alone and with nonsense is refused (%r)" % o)
    o = out(r.sh("date -s '2026-12-12 14:30:00' ; echo s-$status ; cat /proc/realtime"))
    t = dev_time(r)
    want = epoch("UTC0", 2026, 12, 12, 14, 30, 0)
    check(o[0] == "2026-12-12 14:30:00 UTC" and o[1] == "s-0" and o[2].startswith("2026-12-12T14:30:0") and 0 <= t[0] - want <= 5 and t[1] // 10**9 == t[0] and t[3] == 1000,
          "date -s 'YYYY-MM-DD HH:MM:SS' sets the clock and prints it; /dev/time has the seconds since 1970, the nanoseconds, the ticks and their rate; /proc/realtime too (%r %r)" % (o, t))
    o = out(r.sh("echo '%s' > /dev/timezone ; echo z-$status ; cat /dev/timezone /etc/timezone ; date ; date -u" % CST))
    check(o[:3] == ["z-0", CST, CST] and re.match(r"^2026-12-12 08:30:\d\d CST$", o[3]) and re.match(r"^2026-12-12 14:30:\d\d UTC$", o[4]),
          "a POSIX TZ string written to /dev/timezone is the zone (and is kept in /etc/timezone): date shows 08:30 CST, date -u 14:30 UTC (%r)" % o)
    o = out(r.sh("uptime"))
    check(len(o) == 1 and re.match(r"^08:30:\d\d CST up ", o[0]), "uptime shows the time of day in the zone, with the zone's name (%r)" % o)
    o = out(r.sh("echo 'Mars/Phobos' > /dev/timezone ; echo z-$status ; cat /dev/timezone ; TZ=%s date ; date" % CET))
    check(len(o) >= 4 and "z-0" not in o and CST in o and re.match(r"^2026-12-12 15:30:\d\d CET$", o[-2]) and o[-1].endswith(" CST"),
          "a string that is no zone is refused and the zone stays; TZ=... before a command is that command's zone (%r)" % o)
    fmt = "%s|%Y|%m|%d|%H|%M|%S|%Z|%z|%a|%b|%e|%j|%u|%w|%F|%T|%R|%D|%%"
    o = out(r.sh("date '+%s' ; date -u '+%s'" % (fmt, fmt)))
    ok = len(o) == 2
    for line, zone in zip(o, (CST, "UTC0")):
        t0 = int(line.split("|")[0])
        ok = ok and line == at(zone, t0, fmt) and abs(t0 - want) < 60
    check(ok, "date +FORMAT: every letter as the C library's strftime prints that second in that zone (%r)" % o)
    # summer time, and the other ways to set
    o = out(r.sh("date -s '2027-07-04 09:15:30' ; date -u ; date -s 21:05 ; date -s @1800000000 ; date -u"))
    check(len(o) == 5 and o[0] == "2027-07-04 09:15:30 CDT" and re.match(r"^2027-07-04 14:15:3\d UTC$", o[1]) and o[2] == "2027-07-04 21:05:00 CDT"
          and o[3] == at(CST, 1800000000, "%Y-%m-%d %H:%M:%S %Z") and o[4] == at("UTC0", 1800000000, "%Y-%m-%d %H:%M:%S UTC"),
          "date -s takes the zone's time (a July date is CDT, five hours behind UTC), a time alone for today, @SECONDS (%r)" % o)
    # files
    r.sh("date -s '2027-07-04 21:05:00'")
    o = out(r.sh("echo a > /sd/T1.TXT ; mkdir /sd/tdir ; echo bb > '/sd/tdir/A long name.txt' ; echo c > /tmp/t1 ; mkdir /tmp/td ; ls -l /sd/T1.TXT /tmp/t1 /sd/UNSET.TXT"))
    check(len(o) == 3 and re.match(r"^-\S+ \S+ 2 Jul  4 21:05\t/sd/T1.TXT$", o[0]) and re.match(r"^-\S+ \S+ 2 Jul  4 21:05\t/tmp/t1$", o[1])
          and re.match(r"^-\S+ \S+ 7\t/sd/UNSET.TXT$", o[2]),
          "ls -l FILE: a file written now shows \"Jul  4 21:05\" on the card and in memory; the one from before the clock was set still shows no date (%r)" % o)
    o = out(r.sh("ls -l /sd/tdir ; ls -l /tmp | grep -e t1 -e td ; ls -l /sd | grep -e T1 -e tdir -e UNSET"))
    check(len(o) == 6 and re.match(r"^-\S+ \S+ 3 Jul  4 21:05\tA long name.txt$", o[0]) and re.match(r"^-\S+ \S+ 2 Jul  4 21:05\tt1$", o[1])
          and re.match(r"^d\S+ \S+ 0 Jul  4 21:05\ttd$", o[2]) and re.match(r"^-\S+ \S+ 7\tUNSET.TXT$", o[3])
          and re.match(r"^-\S+ \S+ 2 Jul  4 21:05\tT1.TXT$", o[4]) and re.match(r"^d\S+ \S+ 0 Jul  4 21:05\ttdir$", o[5]),
          "ls -l DIRECTORY: a long line for each name, files and directories, with their dates (it printed the names alone) (%r)" % o)
    o = out(r.sh("date -s '2027-07-04 23:30:00' ; echo more >> /sd/T1.TXT ; echo more >> /sd/UNSET.TXT ; ls -l /sd/T1.TXT /sd/UNSET.TXT ; TZ=UTC0 ls -l /sd/T1.TXT"))
    check(len(o) == 4 and re.match(r"^-\S+ \S+ 7 Jul  4 23:30\t/sd/T1.TXT$", o[1]) and re.match(r"^-\S+ \S+ 12 Jul  4 23:30\t/sd/UNSET.TXT$", o[2])
          and re.match(r"^-\S+ \S+ 7 Jul  5 04:30\t/sd/T1.TXT$", o[3]),
          "a file appended to later shows the later time, also the one that had none; TZ=UTC0 ls -l shows the same instant in UTC (%r)" % o[1:])
    o = out(r.sh("date -s '2028-03-01 10:00:00' ; ls -l /sd/T1.TXT ; echo new > /sd/T2.TXT ; ls -l /sd/T2.TXT"))
    check(len(o) == 3 and re.match(r"^-\S+ \S+ 7 Jul  4  2027\t/sd/T1.TXT$", o[1]) and re.match(r"^-\S+ \S+ 4 Mar  1 10:00\t/sd/T2.TXT$", o[2]),
          "eight months on, the file shows its year instead of the time of day (\"Jul  4  2027\"); a new one the time (%r)" % o[1:])

    # SNTP
    r.sh("netd &")
    time.sleep(1)
    o = out(r.sh("mount -a /srv/net /net ; sntp -q 192.168.7.1:%d" % servers["good"].port, 90))
    t = dev_time(r)
    check(len(o) == 1 and re.match(r"^sntp: 192\.168\.7\.1:\d+: 2027-12-28 \d\d:\d\d:\d\d UTC; the clock was \d+\.\d\d\d s (ahead|behind); not set \(-q\)$", o[0])
          and abs(t[0] - epoch(CST, 2028, 3, 1, 10, 0, 0)) < 120,
          "sntp -q SERVER:PORT asks a server (the test's, on 127.0.0.1) and says how far the clock is off, without setting it (%r)" % o)
    o = out(r.sh("sntp 192.168.7.1:%d ; echo n-$status ; cat /dev/time ; date" % servers["good"].port, 90))
    srv = servers["good"]
    got = [int(x) for x in o[2].split()] if len(o) == 4 else [0, 0, 0, 0]
    diff = got[1] / 1e9 - srv.now()
    check(len(o) == 4 and o[0].endswith("; set") and o[1] == "n-0" and abs(diff) < 1.0 and o[3].startswith("2027-12-2") and o[3].endswith(" CST"),
          "sntp SERVER sets the clock: /dev/time is the server's time (%.3f s from it when the test looked), date shows it in the zone (%r)" % (diff, o))
    o = out(r.sh("sntp -q 192.168.7.1:%d" % srv.port, 90))
    m = re.search(r"the clock was (\d+)\.(\d\d\d) s", o[0]) if o else None
    check(m is not None and int(m.group(1)) == 0 and int(m.group(2)) < 500,
          "asked again, the clock is within half a second of the server (the fraction and half the trip were taken) (%r)" % o)
    before = dev_time(r)[0]
    o = out(r.sh("sntp 192.168.7.1:%d ; echo k-$status ; sntp 192.168.7.1:%d ; echo u-$status" % (servers["kod"].port, servers["unsync"].port), 90))
    check(len(o) == 4 and "refuses (stratum 0" in o[0] and o[1] == "k-1" and "not synchronised" in o[2] and o[3] == "u-1" and abs(dev_time(r)[0] - before) < 60,
          "a server that refuses (stratum 0) and one whose own clock is not synchronised are not believed: said, status 1, the clock as it was (%r)" % o)
    o = out(r.sh("sntp 192.168.7.1:%d ; echo o-$status" % servers["other"].port, 120))
    check(o == ["sntp: 192.168.7.1:%d: no answer" % servers["other"].port, "o-1"] and servers["other"].asked == 3 and abs(dev_time(r)[0] - before) < 60,
          "an answer that is not to this request is not taken: three requests, then \"no answer\" (%r, asked %d times)" % (o, servers["other"].asked))
    check(r.end(card1), "halt; the card's sectors saved from the emulator")

    e = root_entries(card1)
    check(e.get("UNSET.TXT", ("", ""))[0] == "1980-01-01 00:00:00" and e.get("UNSET.TXT", ("", ""))[1].startswith("2027-07-04 23:30:"),
          "the card on the PC: the file made before the clock was set was created on FAT's first day, 1980-01-01 00:00:00, and written 2027-07-04 23:30 (%r)" % (e.get("UNSET.TXT"),))
    check(e.get("T1.TXT", ("", ""))[0].startswith("2027-07-04 21:05:") and e.get("T1.TXT", ("", ""))[1].startswith("2027-07-04 23:30:")
          and e.get("TDIR", ("", ""))[0].startswith("2027-07-04 21:05:") and e.get("T2.TXT", ("", ""))[1].startswith("2028-03-01 10:00:"),
          "... T1.TXT created 21:05 and written 23:30 (the zone's wall clock, which is what FAT keeps), the directory and T2.TXT at theirs (%r)" % ([e.get(k) for k in ("T1.TXT", "TDIR", "T2.TXT")],))
    fsck = shutil.which("fsck.fat") or "/usr/sbin/fsck.fat"
    if os.path.exists(fsck):
        c, o = mt(fsck, "-n", card1)
        bad = [l for l in o.split("\n") if l.strip() and not l.startswith("fsck.fat") and not (l.startswith(card1) and "clusters" in l)
               and "Filesystem is FAT32 according to" not in l and "less than the required minimum" not in l and "This may lead to problems" not in l]
        check(c == 0 and not bad, "fsck.fat -n on the saved card: status 0 and not a word (%r)" % bad)
    else:
        print("[time] info: no fsck.fat on this PC", flush=True)

    print("[time] --- run 2: a card with etc/timezone, written on the PC", flush=True)
    card2 = os.path.join(W, "card-zone.img")
    shutil.copyfile(card0, card2)
    zf, pf = os.path.join(W, "timezone"), os.path.join(W, "pcfile.txt")
    with open(zf, "w") as f:
        f.write(CET + "\n")
    with open(pf, "w") as f:
        f.write("from the PC\n")
    stamp = epoch(CET, 2026, 8, 15, 17, 42, 0)
    os.utime(pf, (stamp, stamp))
    os.environ["TZ"] = CET          # (mtools writes the file's time as this zone's wall clock: 17:42)
    time.tzset()
    c1 = subprocess.run(["mmd", "-i", card2, "::etc"]).returncode
    c2 = subprocess.run(["mcopy", "-i", card2, zf, "::etc/timezone"]).returncode
    c3 = subprocess.run(["mcopy", "-m", "-i", card2, pf, "::PCFILE.TXT"]).returncode
    e = root_entries(card2)
    check(c1 == 0 and c2 == 0 and c3 == 0 and e.get("PCFILE.TXT", ("", ""))[1] == "2026-08-15 17:42:00", "a card made on the PC: etc/timezone, and a file written 2026-08-15 17:42 (%r)" % (e.get("PCFILE.TXT"),))
    r = rc.Run(card2)
    o = out(r.sh("cat /dev/timezone ; echo 1800000000 > /dev/time ; date ; ls -l /sd/PCFILE.TXT ; TZ=UTC0 ls -l /sd/PCFILE.TXT"))
    check(len(o) == 4 and o[0] == CET and o[1] == at(CET, 1800000000, "%Y-%m-%d %H:%M:%S %Z") and re.match(r"^-\S+ \S+ 12 Aug 15 17:42\t/sd/PCFILE.TXT$", o[2])
          and re.match(r"^-\S+ \S+ 12 Aug 15 15:42\t/sd/PCFILE.TXT$", o[3]),
          "booted with that card: the zone is the card's etc/timezone; a number written to /dev/time sets the clock; the PC's file shows 17:42, the PC's wall clock (15:42 in UTC: August is summer time) (%r)" % o)
    r.end()
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print("[time] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in rc.runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
