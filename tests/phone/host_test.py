#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""host_test.py PHONEHOST [--fuzz N]

phoned's AT state machine and SMS codec (lib/phone/at.ad, lib/phone/pdu.ad),
compiled for the PC (tests/phone/host.sh), against the emulated modem
(tests/phone/modem.py) in a time of the test's own: seconds of the modem's
and the engine's clocks cost microseconds here, so the scenarios (calls,
messages, a modem that restarts, is slow, loses commands, has no SIM, no
service) and a few hundred fuzzed runs take seconds.

  1  the codec: known PDUs, and the device's encoder and decoder against
     the PC's (tests/phone/smspdu.py) on texts of every kind
  2  scenarios
  3  fuzz: random noise and unsolicited lines between the lines of every
     answer, the output a byte at a time, calls, messages both ways, lost
     commands and restarts at random moments; afterwards every message
     that came is there once, every message sent was sent once or said to
     have failed, no call is left, and the status is the modem's

Exit status 0 if every check passed."""
import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smspdu  # noqa: E402
from modem import Modem  # noqa: E402

fails = 0
nok = 0
QUIET = False


def check(cond, msg):
    global fails, nok
    if cond:
        nok += 1
        if not QUIET:
            print("[phone-host] ok: " + msg, flush=True)
    else:
        fails += 1
        print("[phone-host] FAIL: " + msg, flush=True)
    return cond


class Eng:
    def __init__(self, path):
        self.p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def cmd(self, line):
        self.p.stdin.write(line.encode() + b"\n")
        self.p.stdin.flush()
        out = []
        while True:
            ln = self.p.stdout.readline()
            if not ln:
                raise RuntimeError("the engine ended (%r)" % line)
            ln = ln.decode("utf-8", "replace").rstrip("\n")
            if ln == ".":
                return out
            out.append(ln)

    def close(self):
        self.p.stdin.close()
        self.p.wait(5)


class Sim:
    """The engine and a modem, wired together, in a time of their own."""
    def __init__(self, path, profile="generic", powered=True, pre=None):
        self.eng = Eng(path)
        self.rx = bytearray()
        self.modem = Modem(self.rx.extend, profile, ring_every=3.0)
        self.modem.powered = powered
        if pre:
            pre(self.modem)
        self.t = 0.0
        self.ev = []            # the engine's events, as its lines
        self.msgs = []          # incoming messages put together: (number, text, incomplete)
        self.cur = None
        self.sent = 0
        self.sendfail = []
        self.wait = 0

    def out(self, lines):
        for ln in lines:
            if ln.startswith("tx "):
                self.modem.feed(bytes.fromhex(ln[3:]))
            elif ln.startswith("ev "):
                self.ev.append(ln[3:])
                w = ln.split(" ")
                if w[1] == "part":
                    text = bytes.fromhex(w[5] if len(w) > 5 else "").decode("utf-8")
                    if w[2] == "1" or self.cur is None:
                        self.cur = [w[3], text]
                    else:
                        self.cur[1] += text
                elif w[1] == "end":
                    if self.cur is not None:
                        self.msgs.append((self.cur[0], self.cur[1], w[2] == "1"))
                    self.cur = None
                elif w[1] == "sent":
                    self.sent += 1
                elif w[1] == "sendfail":
                    self.sendfail.append(ln[12:])
            elif ln.startswith("wait "):
                self.wait = int(ln[5:])

    def req(self, line):
        """A request to the engine: 'ok' or 'err ...'."""
        o = self.eng.cmd(line)
        self.out(o[1:])
        return o[0]

    def step(self):
        self.modem.advance(self.t)
        self.out(self.eng.cmd("t %d" % int(self.t * 1000)))
        while self.rx:
            d = bytes(self.rx[:1000])
            del self.rx[:1000]
            self.out(self.eng.cmd("rx " + d.hex()))
        dt = self.wait / 1000.0
        due = self.modem.next_due()
        if due is not None:
            dt = min(dt, due - self.t)
        self.t += min(max(dt, 0.002), 0.25)

    def run(self, seconds=None, until=None, limit=120.0):
        end = self.t + (seconds if seconds is not None else limit)
        while self.t < end:
            self.step()
            if until is not None and until():
                return True
        return until is None

    def status(self):
        return dict(ln.split(" ", 1) for ln in self.eng.cmd("status") if " " in ln)

    def call(self):
        return dict(ln.split(" ", 1) for ln in self.eng.cmd("call") if " " in ln)

    def counters(self):
        w = self.eng.cmd("counters")[0].split()
        return dict(zip(w[0::2], [int(x) for x in w[1::2]]))

    def cmds(self):
        return [e[4:] for e in self.modem.events if e.startswith("cmd ")]

    def has(self, e):
        return e in self.ev

    def ready(self):
        return self.run(until=lambda: self.status().get("modem") == "ready" and self.status().get("reg") in ("home", "none", "searching", "denied", "roaming")
                        and not any(c for c in [self.wait == 0]), limit=60)

    def settle(self, limit=60.0):
        """Until the engine has nothing in flight and the modem nothing due but rings."""
        return self.run(until=lambda: self.wait >= 200, limit=limit)

    def close(self):
        self.eng.close()


def hexs(text):
    return text.encode("utf-8").hex()


# ---------------------------------------------------------------- 1. the codec
def codec(path):
    e = Eng(path)
    for kind, hx, want in smspdu.VECTORS:
        if kind == "deliver":
            w = e.cmd("dec " + hx)[0].split(" ")
            check(w[1] == "0" and w[2] == want["sender"] and bytes.fromhex(w[7]).decode() == want["text"],
                  "codec: the known SMS-DELIVER decodes to %r from %s (%s)" % (want["text"], want["sender"], " ".join(w[:7])))
        else:
            w = e.cmd("enc %s %s 1 1 0" % (want["dest"], hexs(want["text"])))[0].split(" ")
            ref = bytes.fromhex(hx)
            mine = bytes.fromhex(w[2]) if len(w) > 2 else b""
            if mine != ref and ref[1] & 0x18 == 0x10:
                # the known PDU carries a validity period (bit 4 of its first octet, one octet more); ours never does
                d = smspdu.decode_submit(mine) if mine else {}
                check(d.get("dest") == want["dest"] and d.get("text") == want["text"] and mine[5:13] == ref[5:13] and mine[-9:] == ref[-9:],
                      "codec: SUBMIT of %r to %s: the known PDU has a validity period, ours none; the address and the packed text are the same octets" % (want["text"], want["dest"]))
            else:
                check(mine == ref and int(w[1]) == len(ref) - 1, "codec: SUBMIT of %r to %s is the known PDU, +CMGS length %s" % (want["text"], want["dest"], w[1]))
    rnd = random.Random(7)
    gsm_chars = [c for c in smspdu.GSM if c != "\x1b"] + list(smspdu.GSM_EXT.values())
    texts = ["", "a", "x" * 160, "x" * 161, "y" * 153 + "{" + "z" * 152, "[" * 80, "[" * 81, "{}" * 77, "éè€[]~|^\\ Δ @£$",
             "你好", "x" * 70 + "你", "x" * 69 + "你", "\U0001F600" * 35, "\U0001F600" * 36, "a\U0001F600" * 40, "line one\nline two\r\n", "x" * 66 + "\U0001F600" + "y" * 80 + "你"]
    for _ in range(150):
        n = rnd.randrange(1, 420)
        texts.append("".join(rnd.choice(gsm_chars) for _ in range(n)))
    for _ in range(150):
        n = rnd.randrange(1, 200)
        texts.append("".join(rnd.choice(gsm_chars + ["你", "\U0001F600", "Ж", "￮"]) for _ in range(n)))
    bad_enc = bad_dec = bad_plan = 0
    nparts = 0
    for k, text in enumerate(texts):
        ref = k & 255
        want = smspdu.encode_submit("+15550100", text, ref=ref)
        p = e.cmd("plan " + hexs(text))[0].split(" ")
        if int(p[1]) != len(want) or (p[2] == "1") != (smspdu.gsm_septets(text) is None):
            bad_plan += 1
            print("[phone-host]   plan %r: %s, the PC's %d parts" % (text[:30], p, len(want)))
            continue
        for i, wp in enumerate(want):
            nparts += 1
            w = e.cmd("enc +15550100 %s %d %d %d" % (hexs(text), i + 1, len(want), ref))[0].split(" ")
            if len(w) < 3 or bytes.fromhex(w[2]) != wp or int(w[1]) != len(wp) - 1:
                bad_enc += 1
                print("[phone-host]   enc %r part %d: %s, the PC's %s" % (text[:30], i + 1, w, wp.hex().upper()))
        got = ""
        for i, dp in enumerate(smspdu.encode_deliver("+15550199" if k % 3 else "5550199", text, ref=ref, ref16=bool(k % 2))):
            w = e.cmd("dec " + dp.hex().upper())[0].split(" ")
            d = smspdu.decode_deliver(dp)
            if w[1] != "0" or w[2] != d["sender"] or int(w[3]) != d["time"] or (d["concat"] and (int(w[4]), int(w[5]), int(w[6])) != d["concat"]):
                bad_dec += 1
                print("[phone-host]   dec %r part %d: %s" % (text[:30], i + 1, w[:7]))
            got += bytes.fromhex(w[7] if len(w) > 7 else "").decode("utf-8", "replace")
        # a pair of surrogates cut by a part's end cannot be put together part by part: the PC's encoder never cuts one
        if got != text:
            bad_dec += 1
            print("[phone-host]   dec %r: the text came back as %r" % (text[:30], got[:30]))
    check(bad_plan == 0, "codec: %d texts (the alphabet's every character, escapes, UCS2, emoji, at the 160/153 and 70/67 limits): the number of parts and the alphabet chosen are the PC's" % len(texts))
    check(bad_enc == 0, "codec: ... their %d SMS-SUBMIT parts are byte for byte the PC's" % nparts)
    check(bad_dec == 0, "codec: ... as SMS-DELIVER (8- and 16-bit references, national and international senders) they decode to the text, sender, time and part numbers")
    w = e.cmd("dec " + smspdu.encode_deliver("T-Mobile", "hi")[0].hex())[0].split(" ")
    check(w[2] == "T-Mobile", "codec: a sender that is a name (%s)" % w[2])
    w = e.cmd("dec " + smspdu.encode_deliver("+1555", "t", tz_quarters=-28)[0].hex())[0].split(" ")
    check(w[3] == "1797265800", "codec: the time stamp 2026-12-14 09:30:00 at UTC-7 is 1797265800 (%s)" % w[3])
    w = e.cmd("dec 0006")[0].split(" ")
    w2 = e.cmd("dec zz")[0].split(" ")
    w3 = e.cmd("dec " + smspdu.encode_deliver("+1555", "x" * 100)[0].hex()[:60])[0].split(" ")
    check(w[1] == "-1" and w2[1] == "-1" and w3[1] in ("0", "-1"), "codec: a PDU cut short and one that is no hex are refused, none read past its end (%s %s %s)" % (w[1], w2[1], w3[1]))
    w = e.cmd("enc 12ab 6869 1 1 0")[0].split(" ")
    p = e.cmd("plan ff")[0].split(" ")
    check(w[1] == "-1" and p[1] == "-1", "codec: a number with letters and a text that is not UTF-8 are refused")
    e.close()


# ---------------------------------------------------------------- 2. scenarios
def scenarios(path):
    # the start
    s = Sim(path)
    check(s.ready() and s.settle(), "start: the modem is found and set up")
    st = s.status()
    check(st == {"modem": "ready", "model": "Emulated Modem, HM-AT1", "sim": "ready", "reg": "home", "operator": "T-Mobile", "signal": "4 -73 dBm", "volte": "unknown", "battery": "87 3950 mV"},
          "start: /phone/status: %r" % st)
    c = s.cmds()
    check(c[:2] == ["AT", "ATE0"] and "AT+CMGF=0" in c and "AT+CNMI=2,1,0,0,0" in c and "AT+CLIP=1" in c and "AT+CMGL=4" in c, "start: echo off, PDU mode, +CNMI=2,1, +CLIP=1, the stored messages listed (%d commands)" % len(c))
    check(s.counters() == {"unknown": 0, "resyncs": 0, "timeouts": 0, "smsbad": 0}, "start: no line the engine did not know, no timeout (%r)" % s.counters())
    n0 = len(s.cmds())
    s.run(40)
    c = s.cmds()[n0:]
    check(2 <= c.count("AT+CSQ") <= 3 and c.count("AT+CREG?") == c.count("AT+CSQ"), "idle: signal and registration asked every 15 s, nothing else (%d commands in 40 s)" % len(c))

    # an outgoing call
    check(s.req("dial +15551234567") == "ok" and s.run(until=lambda: "dial +15551234567" in s.modem.events, limit=5), "call out: dial -> ATD+15551234567;")
    check(s.has("call dialing +15551234567") and s.call().get("state") == "dialing" and s.call().get("dir") == "out", "call out: /phone/call says dialing, out")
    check(s.req("dial 5550000").startswith("err a call is up"), "call out: a second dial is refused")
    s.modem.command("remote alerting")
    check(s.run(until=lambda: s.has("call alerting +15551234567"), limit=5), "call out: the other side rings -> alerting (seen by +CLCC)")
    s.modem.command("remote answer")
    check(s.run(until=lambda: s.has("call active +15551234567"), limit=5), "call out: answered -> active")
    check(s.req("mute 1") == "ok" and s.req("dtmf 5") == "ok" and s.req("speaker 1") == "ok" and s.run(3) and "mute 1" in s.modem.events and "dtmf 5" in s.modem.events,
          "call out: mute -> AT+CMUT=1, a key -> AT+VTS=5")
    cl = s.call()
    check(cl.get("mute") == "on" and cl.get("speaker") == "on" and 2 <= int(cl.get("secs", "0")) <= 4, "call out: /phone/call: mute on, speaker on, %s s" % cl.get("secs"))
    s.run(7)
    s.modem.command("remote hangup")
    check(s.run(until=lambda: s.has("call idle -") or s.has("call idle +15551234567"), limit=5), "call out: the other side hangs up (NO CARRIER) -> idle")
    e = [x for x in s.ev if x.startswith("callend")]
    check(len(e) == 1 and e[0].startswith("callend 0 +15551234567 ") and 9 <= int(e[0].split()[3]) <= 11, "call out: one line for the log: out, the number, 10 s (%r)" % e)
    check(s.call() == {"state": "idle", "last": "ended"}, "call out: /phone/call: idle, last ended")
    s.close()

    for what, last in (("busy", "busy"), ("noanswer", "no answer"), ("hangup", "ended")):
        s = Sim(path)
        s.ready()
        s.req("dial 5550001")
        s.run(1.5)
        s.modem.command("remote " + what)
        ok = s.run(until=lambda: any(x.startswith("callend") for x in s.ev), limit=5)
        check(ok and s.call().get("last") == last and [x for x in s.ev if x.startswith("callend")] == ["callend 0 5550001 0"], "call out: %s -> idle, last %s, logged out 0 s" % (what, last))
        s.close()

    s = Sim(path)
    s.ready()
    s.req("dial 5550001")
    s.run(1.5)
    check(s.req("hangup") == "ok" and s.run(until=lambda: any(x.startswith("callend") for x in s.ev), limit=5) and "hangup" in s.modem.events and not s.modem.calls,
          "call out: hangup before it is answered -> AT+CHUP, idle")
    check(s.req("hangup").startswith("err no call") and s.req("answer").startswith("err no call is ringing") and s.req("dial abc").startswith("err not a number"), "requests that cannot be: refused with the reason")
    s.close()

    # incoming calls
    s = Sim(path)
    s.ready()
    s.modem.command("ring +15557654321")
    check(s.run(until=lambda: s.has("call ringing +15557654321"), limit=5), "call in: RING and +CLIP -> ringing, with the caller's number")
    s.run(7)
    check(s.ev.count("call ringing +15557654321") == 1 and s.ev.count("call ringing -") <= 1, "call in: three RINGs are one call")
    check(s.req("answer") == "ok" and s.run(until=lambda: s.has("call active +15557654321"), limit=5) and "answer" in s.modem.events, "call in: answer -> ATA -> active")
    s.run(5)
    check(s.req("hangup") == "ok" and s.run(until=lambda: any(x.startswith("callend") for x in s.ev), limit=5), "call in: hangup -> idle")
    e = [x for x in s.ev if x.startswith("callend")]
    check(len(e) == 1 and e[0].startswith("callend 1 +15557654321 ") and 4 <= int(e[0].split()[3]) <= 6, "call in: logged in, the number, 5 s (%r)" % e)
    s.modem.command("ring +15550002222")
    s.run(until=lambda: s.has("call ringing +15550002222"), limit=5)
    s.modem.command("remote hangup")
    check(s.run(until=lambda: s.has("callend 2 +15550002222 0"), limit=5) and s.call().get("last") == "missed", "call in: the caller gives up (NO CARRIER) -> missed")
    s.modem.command("ring +15550003333")
    s.run(until=lambda: s.has("call ringing +15550003333"), limit=5)
    s.modem.calls = []          # the modem says nothing
    check(s.run(until=lambda: s.has("callend 2 +15550003333 0"), limit=8), "call in: the ringing stops without a word -> missed (seen by +CLCC)")
    s.modem.command("ring +15550004444")
    s.run(until=lambda: s.has("call ringing +15550004444"), limit=5)
    check(s.req("hangup") == "ok" and s.run(until=lambda: s.has("callend 3 +15550004444 0"), limit=5) and s.call().get("last") == "declined", "call in: hangup while it rings -> declined")
    s.modem.command("ring ")
    check(s.run(until=lambda: s.has("call ringing -"), limit=5), "call in: a withheld number rings as -")
    s.modem.command("remote hangup")
    s.run(3)
    s.close()

    # messages coming in
    s = Sim(path)
    s.ready()
    s.settle()
    s.modem.command("sms +15551112222 Hello from the network")
    check(s.run(until=lambda: len(s.msgs) == 1, limit=5) and s.msgs[0] == ("+15551112222", "Hello from the network", False), "sms in: +CMTI -> +CMGR -> the text and the sender (%r)" % s.msgs)
    check(s.run(until=lambda: not s.modem.store, limit=5) and "cmgd 0 0" in s.modem.events, "sms in: ... then removed from the modem's store (+CMGD)")
    t = "café €5 [ok] {x} ~^|\\ ¿qué? Δ"
    s.modem.incoming_sms("+15551112222", t)
    check(s.run(until=lambda: len(s.msgs) == 2, limit=5) and s.msgs[1][1] == t, "sms in: the default alphabet's accents, Greek and its escapes come out as UTF-8 (%r)" % s.msgs[-1][1])
    t = "你好, привет \U0001F600"
    s.modem.incoming_sms("+15551112222", t)
    check(s.run(until=lambda: len(s.msgs) == 3, limit=5) and s.msgs[2][1] == t, "sms in: UCS2 with a character outside the BMP")
    long = " ".join("part %d of a long message that needs more than one SMS." % i for i in range(9))
    n = s.modem.incoming_sms("+15553334444", long)
    check(n == 4 and s.run(until=lambda: len(s.msgs) == 4, limit=10) and s.msgs[3] == ("+15553334444", long, False), "sms in: a message of %d parts is one message, whole (%d characters)" % (n, len(long)))
    check(s.run(until=lambda: not s.modem.store, limit=10), "sms in: ... its parts removed from the store when it was whole")
    s.modem.incoming_sms("+15553334444", long, order=[3, 1, 4, 2])
    check(s.run(until=lambda: len(s.msgs) == 5, limit=10) and s.msgs[4][1] == long, "sms in: parts that arrive as 3, 1, 4, 2 are put in order")
    s.modem.incoming_sms("+15553334444", "A" + long, order=[1, 2])
    s.modem.incoming_sms("+15559990000", "between the parts")
    s.run(5)
    check(len(s.msgs) == 6 and s.msgs[5][1] == "between the parts" and len(s.modem.store) == 2, "sms in: half a long message waits in the modem's store; another message meanwhile comes through")
    s.eng.cmd("set concat 20000")
    s.run(25)
    check(len(s.msgs) == 7 and s.msgs[6][2] and s.msgs[6][1] == ("A" + long)[:len(s.msgs[6][1])] and len(s.msgs[6][1]) > 150 and not s.modem.store,
          "sms in: the missing parts never come: after the wait what is there is handed over, marked incomplete (%d characters)" % len(s.msgs[6][1]))
    s.modem.cnmi[1] = 2
    s.modem.incoming_sms("+15551112222", "handed over directly")
    check(s.run(until=lambda: len(s.msgs) == 8, limit=5) and s.msgs[7][1] == "handed over directly", "sms in: a modem that hands messages over with +CMT instead: taken too")
    s.modem.cnmi[1] = 1
    s.modem.command("slow 800")
    s.run(16)                   # into a poll: the answers are 800 ms late
    s.modem.incoming_sms("+15551112222", "mid-command")
    check(s.run(until=lambda: len(s.msgs) == 9, limit=20) and s.msgs[8][1] == "mid-command" and s.counters()["timeouts"] == 0, "sms in: +CMTI between a command and its late answer: both are understood")
    s.modem.command("slow 0")
    s.modem.deliver(bytes.fromhex("0006"))
    s.modem.deliver(bytes.fromhex("00" + "06" + "05" + "0B915155214365F7" + "62214190030080" + "62214190030080" + "00"))    # a status report
    s.modem.incoming_sms("+15551112222", "after the bad ones")
    check(s.run(until=lambda: len(s.msgs) == 10, limit=10) and s.run(until=lambda: not s.modem.store, limit=10) and s.counters()["smsbad"] >= 1, "sms in: a stored PDU that is no message and a status report are removed, the next message comes through")
    check(s.counters()["unknown"] == 0, "sms in: no line the engine did not know")
    # the caller cannot keep a message (the card is full or gone): it stays in the modem
    s.eng.cmd("set keep 0")
    n0 = len(s.msgs)
    e0 = len(s.modem.events)
    s.modem.incoming_sms("+15551112222", "cannot be kept")
    s.run(until=lambda: len(s.msgs) == n0 + 1, limit=10)
    s.run(8)
    check(len(s.msgs) == n0 + 1 and len(s.modem.store) == 1 and not any(e.startswith("cmgd") for e in s.modem.events[e0:]), "sms in: a message the caller could not keep is not removed from the modem's store")
    s.eng.cmd("set keep 1")
    check(s.run(until=lambda: len(s.msgs) == n0 + 2, limit=40) and s.msgs[-1][1] == "cannot be kept" and s.run(until=lambda: not s.modem.store, limit=10), "sms in: ... and is given again half a minute later; kept then, it is removed")
    s.close()

    def pre(m):
        for i in range(20):
            m.store[i] = [1 if i % 2 else 0, smspdu.encode_deliver("+1555000%04d" % i, "stored %d" % i)[0]]
    s = Sim(path, pre=pre)
    s.ready()
    check(s.run(until=lambda: len(s.msgs) == 20 and not s.modem.store, limit=60) and sorted(m[1] for m in s.msgs) == sorted("stored %d" % i for i in range(20)),
          "sms in: 20 messages that arrived while nobody listened (read and unread) are taken at the start, each once (%d)" % len(s.msgs))
    s.close()

    # messages going out
    s = Sim(path)
    s.ready()
    s.settle()
    check(s.req("send +15551230000 " + hexs("Hello there")) == "ok" and s.run(until=lambda: s.sent == 1, limit=10) and s.modem.sent == [("+15551230000", "Hello there")], "sms out: a message is sent in PDU mode (%r)" % s.modem.sent)
    t = "¡Hola! €5 你好 \U0001F600"
    check(s.req("send 5551230000 " + hexs(t)) == "ok" and s.run(until=lambda: s.sent == 2, limit=10) and s.modem.sent[-1] == ("5551230000", t), "sms out: UCS2 when a character needs it; a national number")
    long = "".join("Sentence number %d of a message that is long. " % i for i in range(10))
    check(s.req("send +15551230000 " + hexs(long)) == "ok" and s.run(until=lambda: s.sent == 3, limit=20) and s.modem.sent[-1] == ("+15551230000", long)
          and len([e for e in s.modem.events if e.startswith("sentpart +15551230000 ") and "/3/" in e]) == 3, "sms out: a long message (450 characters) goes as 3 parts the other side puts together")
    check(s.req("send +15551230000 " + hexs("\u4f60" * 550)).startswith("err the text is too long"), "sms out: more than 8 parts is refused")
    s.modem.command("smsfail 1")
    check(s.req("send +15551230000 " + hexs("fails")) == "ok" and s.run(until=lambda: s.sendfail, limit=10) and s.sendfail == ["the network refused it: +CMS ERROR 500"] and s.sent == 3, "sms out: +CMS ERROR 500 -> said, not sent (%r)" % s.sendfail)
    check(s.req("send +15551230000 " + hexs("works again")) == "ok" and s.run(until=lambda: s.sent == 4, limit=10), "sms out: ... and the next one goes")
    s.modem.command("reg 2")
    s.run(1)
    check(s.req("send +15551230000 " + hexs("no service")) == "ok" and s.run(until=lambda: len(s.sendfail) == 2, limit=10) and s.sendfail[1].endswith("+CMS ERROR 331"), "sms out: no service -> +CMS ERROR 331, said")
    check(s.status().get("reg") == "searching" and s.status().get("operator") == "-" and s.status().get("signal") == "0 unknown" and s.req("dial 5550001").startswith("err no service"),
          "no service: +CREG: 2 -> reg searching, no operator; dial is refused")
    s.modem.command("reg 5 Roam-Net")
    check(s.run(until=lambda: s.status().get("operator") == "Roam-Net", limit=10) and s.status().get("reg") == "roaming", "roaming: reg roaming, the operator asked for at once")
    s.modem.command("signal 7")
    s.modem.command("battery 15 3500")
    check(s.run(until=lambda: s.status().get("signal") == "1 -99 dBm", limit=20) and s.status().get("battery") == "15 3500 mV", "status: signal and battery follow the modem (%s, %s)" % (s.status().get("signal"), s.status().get("battery")))
    check(s.req("ussd *#06#") == "ok" and s.run(until=lambda: any(e.startswith("ussd ") for e in s.ev), limit=5) and s.has("ussd Balance: 12.34 (*#06#)"), "ussd: the code is sent, the network's answer is an event")
    s.close()

    # robustness
    s = Sim(path)
    s.ready()
    s.settle()
    s.modem.command("garbage 00ff80417e7e0d0a2b2b2b")
    s.modem.command("urc +WHATEVER: 1,2,3")
    s.modem.command("urc " + "Z" * 900)
    s.modem.incoming_sms("+15551112222", "after garbage")
    check(s.run(until=lambda: len(s.msgs) == 1, limit=10) and s.counters()["unknown"] >= 2 and s.counters()["resyncs"] == 0, "garbage: bytes that are no text, an unknown line and a line of 900 characters are passed over (%r)" % s.counters())
    s.settle()
    s.modem.command("drop 1")
    n0 = s.counters()
    s.req("dial 5550001")
    ok = s.run(until=lambda: s.has("callend 0 5550001 0"), limit=40)
    check(ok and s.call().get("last") == "no answer from the modem", "a lost command: dial gets no answer in 30 s -> the call ends, said")
    check(s.run(until=lambda: s.status().get("modem") == "ready", limit=20) and s.counters()["resyncs"] == n0["resyncs"] + 1 and s.cmds().count("ATE0") == 2, "... the line is found again (AT) and set up again")
    s.modem.incoming_sms("+15551112222", "after the timeout")
    check(s.run(until=lambda: len(s.msgs) == 2, limit=10), "... and works")
    s.req("dial 5550001")
    s.run(1.5)
    s.modem.command("remote answer")
    s.run(until=lambda: s.has("call active 5550001"), limit=5)
    s.run(3)
    s.modem.command("reset")
    check(s.run(until=lambda: any(x.startswith("callend 0 5550001") for x in s.ev[-6:]), limit=5) and s.call().get("last") == "modem restarted", "the modem restarts in a call (RDY): the call is ended")
    check(s.run(until=lambda: s.status().get("modem") == "ready" and s.cmds().count("ATE0") == 3, limit=20) and s.modem.echo is False and s.modem.cnmi[1] == 1, "... and the modem set up again (echo off, +CNMI)")
    s.modem.reset_settings()            # a restart nobody announced: echo is on again
    s.run(until=lambda: s.cmds().count("ATE0") == 4, limit=40)
    check(s.cmds().count("ATE0") == 4 and s.modem.echo is False, "a restart without a word: the echo of a command gives it away, the set-up is made again")
    s.modem.incoming_sms("+15551112222", "after the restarts")
    check(s.run(until=lambda: len(s.msgs) == 3, limit=20), "... and works")
    s.modem.command("slow 2500")
    n0 = s.counters()
    s.modem.incoming_sms("+15551112222", "slow modem")
    check(s.run(until=lambda: len(s.msgs) == 4, limit=60) and s.counters()["timeouts"] == n0["timeouts"], "a slow modem (2.5 s an answer): no timeout, the message comes")
    s.modem.command("slow 0")
    s.modem.command("fragment on")
    s.modem.incoming_sms("+15551112222", "a byte at a time")
    check(s.run(until=lambda: len(s.msgs) == 5, limit=20), "answers that arrive a byte at a time")
    s.modem.command("fragment off")
    s.settle()
    check(s.req("power 0") == "ok" and s.run(until=lambda: s.status().get("modem") == "off", limit=10) and s.modem.cfun == 0 and s.status().get("reg") == "none", "power off: AT+CFUN=0, modem off, reg none")
    check(s.req("dial 5550001").startswith("err the modem is off"), "... dial is refused: the modem is off")
    n0 = len(s.cmds())
    s.run(40)
    check(len(s.cmds()) == n0, "... and nothing is asked of it while it is off")
    check(s.req("power 1") == "ok" and s.run(until=lambda: s.status().get("modem") == "ready" and s.status().get("reg") == "home", limit=30), "power on: AT+CFUN=1, set up, registered again")
    s.close()

    s = Sim(path, powered=False)
    s.run(12)
    check(s.status().get("modem") == "absent" and s.has("status"), "no modem: after five tries without an answer the modem is absent")
    check(s.req("dial 5550001").startswith("err the modem is not ready"), "... dial is refused")
    s.modem.command("on")
    check(s.run(until=lambda: s.status().get("modem") == "ready", limit=20), "... it appears later: found and set up")
    s.modem.command("off")
    check(s.run(until=lambda: s.status().get("modem") == "absent", limit=60), "... it disappears: absent again")
    s.close()

    s = Sim(path, pre=lambda m: setattr(m, "sim", "absent") or setattr(m, "stat", 0))
    s.ready()
    s.settle()
    check(s.status().get("sim") == "absent" and s.status().get("reg") == "none" and s.status().get("modem") == "ready", "no SIM: +CME ERROR: 10 -> sim absent, reg none")
    check(s.req("send +15551230000 " + hexs("x")) == "ok" and s.run(until=lambda: s.sendfail, limit=10) and s.sendfail[0].endswith("+CMS ERROR 310"), "... a message is refused by the modem, said")
    s.modem.command("sim ready")
    check(s.run(until=lambda: s.status().get("sim") == "ready" and s.status().get("reg") == "home" and s.status().get("operator") == "T-Mobile", limit=40), "... a SIM appears: seen at the next poll, registered")
    s.close()
    s = Sim(path, pre=lambda m: setattr(m, "sim", "pin") or setattr(m, "stat", 0))
    s.ready()
    s.settle()
    check(s.status().get("sim") == "pin", "a SIM that wants its PIN: sim pin")
    check(s.req("pin 12") .startswith("err a PIN") and s.req("pin 1234") == "ok" and s.run(until=lambda: s.status().get("sim") == "ready" and s.status().get("reg") == "home", limit=40), "... pin 1234 -> AT+CPIN, sim ready, registered")
    s.close()

    # the vendors' tables
    s = Sim(path, profile="simcom")
    s.ready()
    s.settle()
    st = s.status()
    s.req("dial 5550001")
    s.run(1.5)
    s.modem.command("remote answer")
    s.run(until=lambda: s.has("call active 5550001"), limit=5)
    s.req("speaker 1")
    s.run(3)
    s.req("hangup")
    s.run(until=lambda: any(x.startswith("callend") for x in s.ev), limit=5)
    check(not any(e.startswith("vendor ") for e in s.modem.events) and s.call().get("last") == "hung up",
          "SIMCom: a call without phoned -a: no audio command of the vendor's is sent; our hangup's VOICE CALL: END reads as hung up")
    s.eng.cmd("set audio 1")
    check(st.get("model", "").startswith("Manufacturer: SIMCOM") and st.get("volte") == "yes" and st.get("battery") == "- 3950 mV", "SIMCom: known by ATI; VoLTE from +CIREG; +CBC: 3.950V read (%r)" % st)
    s.req("dial 5550001")
    s.run(1.5)
    s.modem.command("remote answer")
    check(s.run(until=lambda: "vendor +CPCMREG=1" in s.modem.events, limit=5), "SIMCom, with the vendor's audio commands on (phoned -a): the call connects -> AT+CPCMREG=1")
    check(s.req("speaker 1") == "ok" and s.run(until=lambda: "vendor +CSDVC=3" in s.modem.events, limit=5), "SIMCom: speaker on -> AT+CSDVC=3")
    s.req("hangup")
    check(s.run(until=lambda: "vendor +CPCMREG=0" in s.modem.events, limit=5) and s.counters()["unknown"] == 0, "SIMCom: the call ends -> AT+CPCMREG=0; VOICE CALL: BEGIN / END are known lines")
    s.modem.command("ims 0")
    check(s.run(until=lambda: s.status().get("volte") == "no", limit=20), "SIMCom: IMS registration lost -> volte no")
    s.close()
    s = Sim(path, profile="quectel")
    s.eng.cmd("set audio 1")
    s.ready()
    s.settle()
    st = s.status()
    check(st.get("model") == "Quectel, EG25" and st.get("volte") == "yes" and st.get("battery") == "87 3950 mV", "Quectel: known by ATI; VoLTE from +QCFG: \"ims\" (%r)" % st)
    s.req("dial 5550001")
    s.run(1.5)
    s.modem.command("remote answer")
    s.run(2)
    check(s.req("speaker 1") == "ok" and s.run(until=lambda: "vendor +QAUDMOD=1" in s.modem.events, limit=5), "Quectel: speaker on -> AT+QAUDMOD=1")
    s.close()


# ---------------------------------------------------------------- 3. fuzz
def fuzz_one(path, seed):
    r = random.Random(seed)
    s = Sim(path, profile=r.choice(["generic", "simcom", "quectel"]))
    s.modem.command("fuzz %d %d" % (seed, r.choice([100, 300, 600])))
    if r.random() < 0.3:
        s.modem.command("fragment on")
    s.eng.cmd("set concat 100000000")      # (a part can be held back as long as there is no service)
    want_in, want_out = [], []
    harsh = 0
    k = 0
    end = 60.0 + r.random() * 60
    while s.t < end:
        s.run(r.random() * 4)
        a = r.randrange(12)
        k += 1
        if a <= 2:
            t = "in %d %s" % (k, r.choice(["short", "x" * r.randrange(1, 400), "你好" * r.randrange(1, 60), "{[€]} café"]))
            n = "+1555%07d" % r.randrange(10 ** 7)
            parts = len(smspdu.encode_deliver(n, t))
            order = list(range(1, parts + 1))
            r.shuffle(order)
            s.modem.incoming_sms(n, t, order)
            want_in.append((n, t))
        elif a <= 4:
            t = "out %d %s" % (k, r.choice(["short", "y" * r.randrange(1, 300), "привет \U0001F600"]))
            n = "+1555%07d" % r.randrange(10 ** 7)
            if s.req("send %s %s" % (n, hexs(t))) == "ok":
                want_out.append((n, t))
                s.run(until=lambda: s.sent + len(s.sendfail) == len(want_out), limit=90)
        elif a == 5:
            s.modem.command("ring +1555%07d" % r.randrange(10 ** 7))
            s.run(r.random() * 5)
            x = r.randrange(3)
            if x == 0:
                s.req("answer")
                s.run(r.random() * 4)
                s.req("hangup")
            elif x == 1:
                s.req("hangup")
            else:
                s.modem.command("remote hangup")
        elif a == 6:
            if s.req("dial 555%04d" % r.randrange(10 ** 4)) == "ok":
                s.run(r.random() * 3)
                s.modem.command("remote " + r.choice(["answer", "busy", "alerting", "hangup"]))
                s.run(r.random() * 4)
                if r.random() < 0.5:
                    s.req("hangup")
                else:
                    s.modem.command("remote hangup")
        elif a == 7 and r.random() < 0.5:
            s.modem.command("drop 1")
            harsh += 1
        elif a == 8 and r.random() < 0.4:
            s.modem.command("reset")
            harsh += 1
        elif a == 9:
            s.modem.command("slow %d" % r.choice([0, 0, 300, 1500]))
        elif a == 10:
            s.modem.command("reg %d" % r.choice([1, 1, 2, 5]))
        else:
            s.modem.command("signal %d" % r.randrange(32))
    # let everything come to rest
    s.modem.command("fuzz off")
    s.modem.drop = 0
    s.modem.command("slow 0")
    s.modem.command("fragment off")
    s.modem.command("reg 1")
    s.modem.command("remote hangup")
    s.req("hangup")
    s.run(until=lambda: s.status().get("modem") == "ready" and s.call().get("state") == "idle" and not s.modem.store and len(s.msgs) >= len(want_in)
          and s.sent + len(s.sendfail) >= len(want_out) and s.status().get("reg") == "home" and s.status().get("operator") == "T-Mobile", limit=150)
    s.run(3)
    bad = []
    got = sorted((m[0], m[1]) for m in s.msgs)
    if got != sorted(want_in):
        miss = [m for m in want_in if m not in got]
        extra = [m for m in got if m not in want_in]
        bad.append("messages in: %d wanted, %d got; missing %r, not wanted %r" % (len(want_in), len(got), [(a, b[:20]) for a, b in miss][:3], [(a, b[:20]) for a, b in extra][:3]))
    if any(m[2] for m in s.msgs):
        bad.append("a message marked incomplete")
    if s.sent + len(s.sendfail) != len(want_out):
        bad.append("messages out: %d asked, %d sent + %d failed" % (len(want_out), s.sent, len(s.sendfail)))
    if len(s.modem.sent) != len(set(s.modem.sent)) or not set(s.modem.sent) <= set(want_out) or len(s.modem.sent) < s.sent:
        bad.append("messages out: the modem sent %d (%d distinct), the engine says %d of %d asked" % (len(s.modem.sent), len(set(s.modem.sent)), s.sent, len(want_out)))
    if harsh == 0 and s.sendfail and not any("331" in f for f in s.sendfail):
        bad.append("a message failed with no command lost and no restart: %r" % s.sendfail[:2])
    if s.call().get("state") != "idle" or s.modem.calls:
        bad.append("a call is left: %r, the modem's %d" % (s.call(), len(s.modem.calls)))
    st = s.status()
    if st.get("modem") != "ready" or st.get("reg") != "home" or st.get("operator") != "T-Mobile" or s.modem.store:
        bad.append("status %r, %d in the store" % (st, len(s.modem.store)))
    ends = len([e for e in s.ev if e.startswith("callend")])
    begins = len([i for i, e in enumerate(s.ev) if e.startswith("call ") and not e.startswith("call idle") and (i == 0 or not s.ev[i - 1].startswith("call ") or s.ev[i - 1].startswith("call idle"))])
    if ends > begins:
        bad.append("%d calls ended, %d began" % (ends, begins))
    c = s.counters()
    s.close()
    return bad, len(want_in), len(want_out), harsh, c


def fuzz(path, n):
    global QUIET
    tot_in = tot_out = tot_h = tot_to = 0
    nbad = 0
    for seed in range(1, n + 1):
        bad, ni, no, h, c = fuzz_one(path, seed)
        tot_in += ni
        tot_out += no
        tot_h += h
        tot_to += c["timeouts"]
        if bad:
            nbad += 1
            print("[phone-host]   fuzz seed %d: %s" % (seed, "; ".join(bad)), flush=True)
    check(nbad == 0, "fuzz: %d runs (noise and unsolicited lines between the lines of answers, a byte at a time in a third of them, %d lost commands and restarts): all %d messages in arrived once and whole, "
          "each of %d messages out was sent once or said to have failed, no call left, the status the modem's (%d timeouts recovered from)" % (n, tot_h, tot_in, tot_out, tot_to))


def main():
    path = sys.argv[1]
    n = 150
    if "--fuzz" in sys.argv:
        n = int(sys.argv[sys.argv.index("--fuzz") + 1])
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else ""
    if only in ("", "codec"):
        codec(path)
    if only in ("", "scen"):
        scenarios(path)
    if only in ("", "fuzz") and n:
        fuzz(path, n)
    print("[phone-host] %d checks ok, %d failed" % (nok, fails), flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
