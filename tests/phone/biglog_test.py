#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""biglog_test.py BUILD_DIR MACHINE

phoned with a message log of a thousand messages, and with the power cut
while messages arrive (docs/phone.md 5a).

  1  a card whose /home/phone/sms.log has 1000 messages of 40 numbers:
     phoned starts; /phone/sms/threads is the 24 newest conversations with
     their counts of unread messages; a number written to /phone/sms/thread
     gives the places of its last 128 messages, each the place of a line of
     that number; how long the whole log, the conversations and one
     conversation take to read (the board's clock, /dev/time)
  2  thirty messages arrive while the emulator is stopped dead, three
     times; each time a new emulator with the card as it was: the log reads
     line by line as lines, and when the modem's store is empty every
     message is in the log (the same one twice is allowed, none missing)

Exit status 0 if every check passed."""
import os
import random
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import phone_test as T  # noqa: E402  (its emulator, card and modem)

B = sys.argv[1]
W = os.path.join(B, "phone-biglog")
T.W = W
T.rc.W = W
fails = 0
LINE = re.compile(r"^\d{6} [urqsfd] \d{10} \S+ .*$")


def check(cond, msg):
    global fails
    print(("[biglog] ok: " if cond else "[biglog] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1
    return cond


def make_log(path):
    """1000 messages of 40 numbers, the last 60 of them of 30 numbers in turn; 37 unread."""
    r = random.Random(7)
    nums = ["+1555%07d" % (1000 + i * 37) for i in range(40)]
    words = "the of and to in is you that it he was for on are as with his they at be this have from or one had by".split()
    lines = []
    for i in range(1, 1001):
        n = nums[r.randrange(40)] if i <= 940 else nums[(i - 941) % 30]
        text = " ".join(r.choice(words) for _ in range(r.randrange(3, 40)))
        flag = "u" if i % 27 == 0 else r.choice("rrrss")
        lines.append("%06d %s %010d %s %s" % (i, flag, 1797000000 + i * 600, n, text))
    data = ("\n".join(lines) + "\n").encode()
    open(path, "wb").write(data)
    return lines, data


def ticks(o):
    """The board's clock (ms) from a line of /dev/time in o."""
    for l in o:
        m = re.match(r"^\d+ \d+ (\d+) (\d+)$", l)
        if m:
            return int(m.group(1)) * 1000 // int(m.group(2))
    return None


def main():
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(W, exist_ok=True)
    sock = os.path.join(W, "modem.sock")
    more = ["-serial", "null", "-serial", "null", "-serial", "unix:" + sock]
    card = os.path.join(W, "card.img")
    shutil.copy(os.path.join(B, "sd.img"), card)
    lines, data = make_log(os.path.join(W, "sms.log"))
    for a in (["mmd", "-i", card, "::home"], ["mmd", "-i", card, "::home/phone"], ["mcopy", "-i", card, os.path.join(W, "sms.log"), "::home/phone/sms.log"]):
        subprocess.run(a, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print("[biglog] --- run 1: a log of 1000 messages (%d bytes)" % len(data), flush=True)
    link = T.Link(sock, listen=True, profile=T.PROFILE, ring_every=2.0)
    r = T.rc.Run(card, more)

    def sh(cmd, timeout=120):
        return T.out(r.sh(cmd, timeout))

    def until(cmd, pred, timeout=60.0):
        end = time.time() + timeout
        while True:
            o = sh(cmd)
            if pred(o) or time.time() > end:
                return o
            time.sleep(0.3)

    o = sh("cat /dev/time ; phoned & ")
    t0 = ticks(o)
    o = until("mkdir /phone ; mount /srv/phone /phone ; grep unread /phone/status ; cat /dev/time", lambda o: any(l.startswith("unread ") for l in o))
    t1 = ticks(o)
    unread = sum(1 for l in lines if l[7] == "u")
    check(("unread %d" % unread) in o, "phoned started on the log of 1000 messages: unread %d (%r)" % (unread, [l for l in o if l.startswith("unread")]))
    print("[biglog] info: from `phoned &` to /phone/status answering: %s ms of the board's clock (it reads the log through once)" % (t1 - t0 if t0 is not None and t1 is not None else "?"), flush=True)
    # the conversations
    # (blanks as _ on the way: the shell's end mark is "0 0 0", and a line here may hold that)
    o = [l.replace("_", " ") for l in sh("cat /phone/sms/threads | tr ' ' '_'")]
    th = [l for l in o if re.match(r"^\+\d+ \d+ \d{6} [urqsf] \d{10} ", l)]
    last = {}
    cnt = {}
    for l in lines:
        w = l.split(" ", 4)
        last[w[3]] = l
        if w[1] == "u":
            cnt[w[3]] = cnt.get(w[3], 0) + 1
    want = sorted(last.values(), key=lambda l: -int(l[:6]))[:24]
    ok = len(th) == 24
    for a, b in zip(th, want):
        w = b.split(" ", 4)
        aw = a.split(" ", 5)
        if aw[0] != w[3] or aw[2] != w[0] or aw[1] != str(cnt.get(w[3], 0)) or not w[4].startswith(aw[5][:20]):
            ok = False
            print("[biglog]   threads: %r, wanted the last of %s: %r" % (a[:60], w[3], b[:60]), flush=True)
            break
    check(ok, "/phone/sms/threads: the 24 newest of the 40 conversations, the newest first, each with its count of unread messages and its last message's beginning (%d lines)" % len(th))
    # one conversation: the places of its messages
    num = lines[-1].split(" ")[3]
    o = sh("echo '" + num + "' > /phone/sms/thread ; cat /phone/sms/thread")
    offs = [int(l) for l in o if l.isdigit()]
    mine, off = [], 0
    for l in lines:
        if l.split(" ")[3] == num:
            mine.append(off)
        off += len(l.encode()) + 1
    check(offs == mine[-128:] and len(offs) >= 10, "a number written to /phone/sms/thread: the places of its %d messages in the log, the oldest first (%d of that number in all)" % (len(offs), len(mine)))
    busy = max(set(l.split(" ")[3] for l in lines), key=lambda n: sum(1 for l in lines if l.split(" ")[3] == n))
    o = sh("echo '" + busy + "' > /phone/sms/thread ; cat /phone/sms/thread | wc -l")
    check(o and o[-1].split()[0] == str(min(128, sum(1 for l in lines if l.split(" ")[3] == busy))), "... 128 at most (%r)" % o[-1:])
    # how long each takes
    tm = {}
    for name, cmd in (("log", "cat /phone/sms/log > /dev/null"), ("threads", "cat /phone/sms/threads > /dev/null"),
                      ("thread", "echo '" + num + "' > /phone/sms/thread ; cat /phone/sms/thread > /dev/null ; head -30 /phone/sms/log > /dev/null")):
        best = None
        for _ in range(3):
            o = sh("cat /dev/time ; " + cmd + " ; cat /dev/time")
            tt = [ticks([l]) for l in o if ticks([l]) is not None]
            if len(tt) >= 2 and (best is None or tt[-1] - tt[0] < best):
                best = tt[-1] - tt[0]
        tm[name] = best
    print("[biglog] info: read through 9P by a program, the board's clock: the whole log %s ms; the conversations %s ms; one conversation's places and eight of its messages %s ms"
          % (tm["log"], tm["threads"], tm["thread"]), flush=True)
    check(None not in tm.values() and tm["threads"] * 2 <= tm["log"] and tm["thread"] * 2 <= tm["log"],
          "the conversations, and one conversation's screen, each take less than half of what reading the whole log does (what Messages did before): %r ms" % tm)
    check(T.stop(r, None), "the emulator stopped")

    print("[biglog] --- run 2: the power cut while messages arrive", flush=True)
    card2 = os.path.join(W, "card2.img")
    shutil.copy(os.path.join(B, "sd.img"), card2)
    sent = []
    ok_cuts = 0
    for k, left in enumerate((30, 17, 5)):
        r = T.rc.Run(card2, more)
        sh("phoned &")
        until("mkdir /phone ; mount /srv/phone /phone ; cat /phone/status", lambda o: "modem ready" in o)
        n0 = len(link.modem.store)
        for i in range(40):
            t = "cut %d message %d %s" % (k, i, "x" * (1 + i * 3))
            sent.append(t)
            link.command("sms +1555%07d %s" % (2000 + i % 3, t))
        # stopped when the phone is in the middle of taking them: `left` are still the modem's
        end = time.time() + 90
        seen = n0
        while time.time() < end:
            n = len(link.modem.store)
            seen = max(seen, n)
            if seen >= n0 + 20 and n <= left:
                break
            time.sleep(0.01)
        nxt = os.path.join(W, "cut%d.img" % k)
        if not T.stop(r, nxt):
            break
        card2 = nxt
        try:
            raw = subprocess.run(["mtype", "-i", card2, "::home/phone/sms.log"], capture_output=True).stdout.decode("utf-8", "replace")
        except Exception:
            raw = ""
        body = raw[:raw.rfind("\n") + 1] if "\n" in raw else ""
        bad = [l for l in body.split("\n") if l and not LINE.match(l)]
        tail = raw[len(body):]
        good = not bad
        print("[biglog] info: cut %d: %d whole lines in the log, %d bytes of a line begun, %d messages still in the modem's store" % (
            k, body.count("\n"), len(tail), len(link.modem.store)), flush=True)
        ok_cuts += 1 if good else 0
        if bad:
            print("[biglog]   a line that is none: %r" % bad[0][:80], flush=True)
    check(ok_cuts == 3, "stopped dead three times while 40 messages were being taken from the modem: every whole line of sms.log on the card is a message's line (%d of 3)" % ok_cuts)
    r = T.rc.Run(card2, more)
    sh("phoned &")
    until("mkdir /phone ; mount /srv/phone /phone ; cat /phone/status", lambda o: "modem ready" in o)
    until("grep -c . /phone/sms/log", lambda o: not link.modem.store and not link.modem.q, 120)
    time.sleep(2)
    # The log is read from the card, not at the console.  (phoned used to
    # say "the clock is set from the network's time" there, and once did in
    # the middle of a line of `cat`: make test-m4, 2026-12-15: a line of the
    # log looked cut in two, and was whole.  It says so as an event now.)
    final = os.path.join(W, "final.img")
    stopped = T.stop(r, final)
    raw = subprocess.run(["mtype", "-i", final, "::home/phone/sms.log"], capture_output=True).stdout.decode("utf-8", "replace") if stopped else ""
    o = raw.split("\n")
    got = [l for l in o if LINE.match(l)]
    texts = [l.split(" ", 4)[4] for l in got if l[7] != "d"]
    missing = [t for t in sent if t not in texts]
    twice = len(texts) - len(set(texts))
    junk = [l for l in o if l and not LINE.match(l)]
    if junk or missing:
        print("[biglog]   no lines: %r; missing: %r" % ([j[:60] for j in junk[:3]], [m[:40] for m in missing[:4]]), flush=True)
    check(stopped and not missing and not link.modem.store, "after the last start the modem's store is empty and every one of the %d messages is in the log on the card (%d missing; %d there twice, which a cut between keeping and removing allows)"
          % (len(sent), len(missing), twice))
    check(not junk and raw.endswith("\n") and all(l[7] in "urd" for l in got), "... the log has only whole lines; a line the cut left unfinished was closed and marked deleted (%d such)" % sum(1 for l in got if l[7] == "d"))
    ids = [int(l[:6]) for l in got]
    check(ids == sorted(ids) and len(set(ids)) == len(ids), "... the IDs go up, none twice")
    link.stop()
    print("[biglog] %d failed" % fails, flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
