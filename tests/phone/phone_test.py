#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""phone_test.py BUILD_DIR MACHINE

phoned in the system (docs/phone.md): the emulated modem (tests/phone/
modem.py) on the board's fourth UART (/dev/eia2), phoned started at the
shell, its files and the tools `phone` and `sms` used as a user uses them.

  1  the build's card: the files of /phone; the status; messages coming in
     (plain, accents, UCS2, several parts) and going out (sms, a write to
     /phone/sms/send, a long one, one the network refuses); calls made,
     taken, missed, declined; /phone/event; marking and deleting; phoned
     killed and started again (its numbering goes on, a message that
     waited is sent); the modem restarting under it; what it costs
  2  a new emulator with that card: the messages and the call log are there

Exit status 0 if every check passed."""
import json
import os
import re
import shutil
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(HERE, "..", "sd"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)
import runlevel_card as rc  # noqa: E402  (its Run: an emulator with a card and a shell)
from modem import Link  # noqa: E402

B = sys.argv[1]
W = os.path.join(B, "phone")
rc.W = W
BASE, SIZE = 0x20200000, 2 << 20
DEBUG = bool(os.environ.get("PHONE_TEST_DEBUG"))
fails = 0


def check(cond, msg):
    global fails
    print(("[phone] ok: " if cond else "[phone] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1
    return cond


def out(o):
    return [l for l in o.split("\n") if l and "hamsh$ " not in l and l != "0 0 0"]


def stop(r, save=None):
    """The emulator stopped where it stands; the card's sectors saved."""
    q = socket.socket(socket.AF_UNIX)
    q.connect(r.sock)
    f = q.makefile("rw")
    f.readline()

    def cmd(c, **a):
        f.write(json.dumps({"execute": c, "arguments": a}) + "\n")
        f.flush()
        while True:
            x = json.loads(f.readline())
            if "return" in x or "error" in x:
                return x
    cmd("qmp_capabilities")
    cmd("stop")
    x = {"return": 0}
    if save:
        x = cmd("pmemsave", val=BASE, size=SIZE, filename=os.path.abspath(save))
    try:
        cmd("quit")
    except Exception:
        pass
    q.close()
    r.tr.proc.wait(timeout=20)
    return "return" in x


def main():
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(W, exist_ok=True)
    sock = os.path.join(W, "modem.sock")
    card1 = os.path.join(W, "card-after-run1.img")
    more = ["-serial", "null", "-serial", "null", "-serial", "unix:" + sock]

    print("[phone] --- run 1", flush=True)
    link = Link(sock, listen=True, ring_every=2.0, log=open(os.path.join(W, "modem.log"), "w"))
    m = link.modem
    r = rc.Run(os.path.join(B, "sd.img"), more)

    def sh(cmd, timeout=90):
        o = out(r.sh(cmd, timeout))
        if DEBUG:
            print("    $ %s\n    %r" % (cmd, o), flush=True)
        return o

    def until(cmd, pred, timeout=30.0):
        """cmd at the shell again and again until pred(its lines); the lines."""
        end = time.time() + timeout
        while True:
            o = sh(cmd)
            if pred(o) or time.time() > end:
                return o
            time.sleep(0.3)

    o = sh("phone ; echo st-$status ; ls /dev | grep -c eia2")
    check("phone: phoned is not running (no /srv/phone)" in o and "st-1" in o and "1" in o, "before phoned runs: `phone` says that phoned is not running, status 1; /dev/eia2 is there (%r)" % o)
    o = sh("phoned -d /dev/nothing ; echo st-$status")
    check("phoned: no /dev/nothing (the modem's serial line)" in o and "st-1" in o, "phoned -d with a line that is not there: said, status 1")
    o = sh("phoned -w 6000 &")
    pid = re.search(r"\] (\d+)", "\n".join(o))
    o = until("mkdir /phone ; mount /srv/phone /phone ; cat /phone/status", lambda o: "modem ready" in o and "reg home" in o)
    want = ["modem ready", "model Emulated Modem, HM-AT1", "sim ready", "reg home", "operator T-Mobile", "signal 4 -73 dBm", "volte unknown", "battery 87 3950 mV", "unread 0"]
    check(o[-9:] == want, "phoned started, /srv/phone mounted at /phone: /phone/status is %r" % o[-9:])
    o = sh("ls -l /phone /phone/sms")
    want = ["/phone:", "-rw-rw-rw- phone 0\tctl", "-r--r--r-- phone 0\tstatus", "-r--r--r-- phone 0\tcall", "-r--r--r-- phone 0\tevent", "-r--r--r-- phone 0\tlog",
            "dr-xr-xr-x phone 0\tsms", "/phone/sms:", "--w--w--w- phone 0\tctl", "-r--r--r-- phone 0\tlog", "--w--w--w- phone 0\tsend"]
    check(o == want, "ls -l /phone /phone/sms: ctl, status, call, event, log, sms/ctl, sms/log, sms/send (%r)" % o)
    o = sh("phone ; cat /phone/call ; cat /phone/ctl")
    check(o[:9] == ["modem ready", "model Emulated Modem, HM-AT1", "sim ready", "reg home", "operator T-Mobile", "signal 4 -73 dBm", "volte unknown", "battery 87 3950 mV", "unread 0"]
          and o[9] == "state idle" and o[10] == "state idle" and o[11].startswith("dial N | answer | hangup"), "`phone` alone prints the status and the call; /phone/ctl read lists its commands")
    sh("cat /phone/event > /tmp/events &")

    # messages coming in
    link.command("sms +15551112222 Hello from the network")
    o = until("cat /phone/sms/log", lambda o: len(o) >= 1)
    check(o == ["000001 u 1797265800 +15551112222 Hello from the network"] or (len(o) == 1 and re.match(r"^000001 u 17972658\d\d \+15551112222 Hello from the network$", o[0])),
          "a message arrives: /phone/sms/log has its line, ID 1, unread, the service centre's time, the sender (%r)" % o)
    link.command("sms +15551112222 caf\\u00e9 \\u20ac5 [ok]\\nsecond line \\\\ end")
    link.command("sms +15553334444 \\u4f60\\u597d \\U0001F600")
    long_in = " ".join("part %d of a long message that needs more than one SMS." % i for i in range(9))
    link.command("smsparts 3,1,4,2 +15553334444 " + long_in)
    o = until("cat /phone/sms/log", lambda o: len(o) >= 4)
    t = [l.split(" ", 4) for l in o]
    check(len(o) == 4 and t[1][4] == "café €5 [ok]\\nsecond line \\\\ end".encode("utf-8").decode("latin-1") and t[1][3] == "+15551112222",
          "accents, the euro sign and brackets arrive as UTF-8; a newline is \\n in the line and a backslash \\\\ (%r)" % (t[1][4] if len(t) > 1 else o))
    check(len(o) == 4 and t[2][4] == "你好 \U0001F600".encode("utf-8").decode("latin-1"), "a UCS2 message with a character outside the BMP arrives as UTF-8")
    check(len(o) == 4 and t[3][4] == long_in and [x[0] for x in t] == ["000001", "000002", "000003", "000004"], "four parts that arrive as 3, 1, 4, 2 are one message, one line (%d characters)" % (len(t[3][4]) if len(t) > 3 else 0))
    o = sh("grep unread /phone/status ; sms")
    check(o[0] == "unread 4" and o[1] == "1 *< +15551112222 Hello from the network" and o[3].startswith("3 *< +15553334444 ") and len(o) == 5, "/phone/status: unread 4; `sms` lists them, new ones marked * (%r)" % o[:2])
    check(until("grep -c . /phone/sms/log", lambda o: not m.store, 10) is not None and not m.store, "the modem's store is empty again: every message was removed once it was kept")
    o = sh("cat /home/phone/sms.log | wc -l ; ls /home/phone")
    check(o[0].strip() == "4" and "sms.log" in o, "the messages are the file /home/phone/sms.log (on the card: /sd/home)")

    # messages going out
    o = sh("sms +15553334444 hi there, this is a test ; echo st-$status")
    check(o == ["sent", "st-0"] and m.sent == [("+15553334444", "hi there, this is a test")], "sms NUMBER TEXT: sent, status 0; the modem got it in PDU mode (%r, %r)" % (o, m.sent))
    o = sh("printf 'to 5550100\\nfirst line\\nsecond' > /phone/sms/send ; echo st-$status")
    check(o == ["st-0"] and link.wait_event(lambda e: e == "sent 5550100 first line\\nsecond", 20) is not None, "a write of \"to NUMBER\\nTEXT\" to /phone/sms/send sends it too, with its newline")
    piece = "A sentence of a message that is long. "
    long_out = piece * 9
    sh("rm -f /tmp/m ; " + " ; ".join(["printf '%s' >> /tmp/m" % (piece * 3)] * 3))
    o = sh("sms +15553334444 < /tmp/m ; echo st-$status", 120)
    check(o == ["sent", "st-0"] and m.sent[-1] == ("+15553334444", long_out) and len([e for e in link.events() if e.startswith("sentpart +15553334444 ") and "/3/" in e]) == 3,
          "sms NUMBER < FILE: a message of %d characters (more than a command line may carry) goes out as 3 parts; the other side puts it together (%r)" % (len(long_out), o))
    link.command("smsfail 1")
    o = sh("sms +15553334444 this one fails ; echo st-$status")
    check(o == ["sms: not sent: the network refused it: +CMS ERROR 500", "st-1"], "a message the network refuses: sms says why, status 1 (%r)" % o)
    o = sh("echo hello > /phone/sms/send ; echo st-$status ; sms abc hello ; echo st-$status ; sms ; cat /phone/sms/log | tail -4")
    check("st-1" in o[:3] and any("to NUMBER, a newline, the text" in l for l in o) and any("not a number to send to" in l for l in o), "a write without \"to NUMBER\" and a number with letters are refused with the reason")
    lg = [l for l in o if re.match(r"^\d{6} ", l)]
    check([l[7] for l in lg] == ["s", "s", "s", "f"] and "5  > +15553334444 hi there, this is a test" in o and "8  ! +15553334444 this one fails" in o and "6  > 5550100 first line\\nsecond" in o,
          "the log has them: flag s sent, f failed; `sms` shows > and ! (%r)" % [l[:9] for l in lg])

    # calls
    o = sh("phone dial +15551234567 ; echo st-$status")
    check(o == ["st-0"] and link.wait_event(lambda e: e == "dial +15551234567", 10) is not None, "phone dial NUMBER -> ATD+15551234567;")
    o = sh("cat /phone/call")
    check(o[:3] == ["state dialing", "number +15551234567", "dir out"], "/phone/call: dialing, the number, out (%r)" % o[:3])
    link.command("remote alerting")
    o = until("cat /phone/call", lambda o: "state alerting" in o)
    link.command("remote answer")
    o2 = until("cat /phone/call", lambda o: "state active" in o)
    check("state alerting" in o and "state active" in o2, "the other side rings, then answers: alerting, active")
    o = sh("phone mute on ; phone speaker on ; phone dtmf '12#' ; sleep 2 ; cat /phone/call")
    check("mute on" in o and "speaker on" in o and "mute 1" in link.events() and [e for e in link.events() if e.startswith("dtmf")] == ["dtmf 1", "dtmf 2", "dtmf #"],
          "mute, speaker, dtmf 12#: AT+CMUT=1, AT+VTS three times; /phone/call says mute on, speaker on (%r)" % [e for e in link.events() if e.startswith("dtmf") or e.startswith("mute")])
    o = sh("phone dial 5550000 ; echo st-$status ; phone bogus ; echo st-$status")
    check(o == ["phone: a call is up", "st-1", "phone: phone: unknown command", "st-1"], "a second dial and an unknown command are refused with phoned's words, status 1 (%r)" % o)
    o = sh("sleep 3 ; phone hangup ; sleep 1 ; cat /phone/call ; phone log")
    check(o[0] == "state idle" and o[1] == "last hung up" and re.match(r"^0000000000 out \+15551234567 ([4-9]|1\d)$", o[2] or ""), "phone hangup: idle, last hung up; phone log: out, the number, the seconds it was up (%r)" % o)
    link.command("ring +15557654321")
    o = until("cat /phone/call", lambda o: "number +15557654321" in o)
    check(o[:3] == ["state ringing", "number +15557654321", "dir in"], "a call comes in: ringing, the caller's number, in")
    o = sh("phone answer ; sleep 3 ; cat /phone/call")
    check("state active" in o and "answer" in link.events(), "phone answer -> ATA -> active")
    link.command("remote hangup")
    o = until("cat /phone/call", lambda o: "state idle" in o)
    check(o == ["state idle", "last ended"], "the caller hangs up: idle, last ended")
    link.command("ring +15550002222")
    until("cat /phone/call", lambda o: "state ringing" in o)
    link.command("remote hangup")
    until("cat /phone/call", lambda o: "state idle" in o)
    link.command("ring +15550003333")
    until("cat /phone/call", lambda o: "number +15550003333" in o)
    o = sh("phone hangup ; sleep 1 ; phone hangup ; echo st-$status ; phone log")
    check(o[0] == "phone: no call" and o[1] == "st-1", "hangup with no call: \"phone: no call\", status 1")
    lg = [l.split(" ") for l in o[2:]]
    check([l[1:3] for l in lg] == [["out", "+15551234567"], ["in", "+15557654321"], ["missed", "+15550002222"], ["declined", "+15550003333"]] and int(lg[1][3]) >= 2,
          "the call log: out, in (with its seconds), missed, declined (%r)" % [" ".join(l[1:]) for l in lg])
    o = sh("phone ussd '*100#' ; sleep 2 ; cat /tmp/events")
    ev = "\n".join(o)
    check("call dialing +15551234567" in o and "call active +15551234567" in o and "call idle +15551234567" in o and "call ringing +15557654321" in o and "ussd Balance: 12.34 (*100#)" in o
          and "sms in 1 +15551112222" in o and "sms sent 5" in o and "sms queued 5 +15553334444" in o and any(l.startswith("sms failed 8 ") for l in o),
          "/phone/event, read by a cat since the start, has it all in lines: calls, messages in and out, the answer to a USSD code (%d lines)" % len(o))

    # marking and deleting
    o = sh("sms -r 1 ; echo 'seen +15553334444' > /phone/sms/ctl ; grep unread /phone/status ; sms -d 2 ; echo 'forget 5550100' > /phone/sms/ctl ; sms -d 99 ; echo st-$status ; sms")
    check(o[0] == "unread 1" and o[1] == "sms: no message has that number" and o[2] == "st-1" and o[3] == "1  < +15551112222 Hello from the network"
          and not any(l.startswith("2 ") or " 5550100 " in l for l in o[3:]) and len(o[3:]) == 6, "sms -r ID, seen NUMBER, sms -d ID, forget NUMBER: the flags change in place; deleted ones are not listed (%r)" % o[:3])

    # what it costs
    o = sh("cat /proc/blocks ; ps")
    blk = [l for l in o if l.endswith(" phoned") and "ram" in l]
    check(len(blk) == 1 and int(blk[0].split()[2]) <= 96 * 1024, "phoned's memory here (a board that copies programs to RAM: code, data, stack): %s bytes" % (blk[0].split()[2] if blk else "?"))
    o = sh("sleep 7 ; idlestat")
    wk = re.search(r"wake-ups from sleep:\s+([\d.]+) per second", "\n".join(o))
    check(wk is not None and float(wk.group(1)) < 400, "an idle system with phoned waiting on the modem's line: %s processor wake-ups a second (the QEMU boards' UART is polled: 5 ms a look at a silent line, 1 ms before)"
          % (wk.group(1) if wk else "?"))

    # phoned ends and starts again
    link.command("off")
    o = sh("sms -q +15559998888 waits for the modem ; echo st-$status ; sleep 1 ; sms | tail -1")
    check(o == ["st-0", "9  . +15559998888 waits for the modem"], "sms -q with the modem gone: queued (.), the shell does not wait")
    o = sh("kill %s ; sleep 1 ; cat /phone/status ; echo st-$status" % (pid.group(1) if pid else "0"))
    check("cat: cannot open /phone/status: 9P: the server has gone" in o and "st-1" in o, "phoned killed: /phone/status cannot be read: \"9P: the server has gone\"")
    link.command("on")
    sh("unmount /phone ; phoned &")
    o = until("mount /srv/phone /phone ; cat /phone/status ; sms | tail -1", lambda o: "9  > +15559998888 waits for the modem" in o, 60)
    check("modem ready" in o and o[-1] == "9  > +15559998888 waits for the modem" and m.sent[-1] == ("+15559998888", "waits for the modem"),
          "phoned started again: the message that waited in the log is sent (>)")
    link.command("sms +15551112222 after the restart")
    o = until("cat /phone/sms/log | tail -1", lambda o: "after the restart" in "".join(o))
    check(o and o[-1].startswith("000010 u "), "... and the numbering goes on: the next message is 10 (%r)" % (o[-1][:9] if o else o))
    link.command("reset")
    time.sleep(1.0)
    link.command("sms +15551112222 after the modem restarted")
    o = until("cat /phone/sms/log | tail -1", lambda o: "after the modem restarted" in "".join(o), 60)
    check(o and "after the modem restarted" in o[-1] and m.echo is False and m.cnmi[1] == 1, "the modem restarts (RDY): phoned sets it up again and the next message arrives")
    o = sh("cat /phone/sms/log ; phone log")
    keep = [l for l in o]
    check(stop(r, card1), "the emulator stopped; the card's sectors saved")
    link.stop()

    print("[phone] --- run 2: a new emulator with that card", flush=True)
    link = Link(sock, listen=True, ring_every=2.0)
    r = rc.Run(card1, more)
    sh("phoned &")
    o = until("mkdir /phone ; mount /srv/phone /phone ; cat /phone/sms/log ; phone log", lambda o: len(o) >= len(keep), 60)
    check(o[-len(keep):] == keep and len(keep) >= 15, "after a restart of the whole system: the %d lines of the messages and the call log are as they were" % len(keep))
    link.command("sms +15551112222 run two")
    o = until("cat /phone/sms/log | tail -1", lambda o: "run two" in "".join(o))
    check(o and o[-1].startswith("000012 u "), "... and the next message is 12")
    r.tr.write(b"halt\r")
    r.tr.read_until(b"[hmicro] exit status 0", 30)
    r.tr.proc.kill()
    link.stop()
    print("[phone] %d failed" % fails, flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
