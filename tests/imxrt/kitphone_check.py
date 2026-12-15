#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""kitphone_check.py FRAMES_DIR FONT_H SHELL_TXT MODEM_LOG AUDIO_BIN

The checks of tests/imxrt/kitphone.sh: flick's Phone and Messages on the
Teensy's image, phoned behind them, the emulated modem at phoned's other
end (docs/phone.md).  Positions are the apps' layouts (lib/flick/phone.ad,
lib/flick/msgs.ad; docs/flick-micro.md, section 6e)."""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitsys_check as K  # noqa: E402
import audio_check as A  # noqa: E402

OK = K.c565(0x22c55e)
OURS = K.c565(0x1d4ed8)
GREEN_TILE, PINK_TILE = K.c565(0x16a34a), K.c565(0xdb2777)
TXT, DIM, PRI, ACC, SURF, BG = K.TXT, K.DIM, K.PRI, K.ACC, K.SURF, K.BG
fails = 0
checks = 0


def check(cond, msg):
    global fails, checks
    checks += 1
    print(('ok: ' if cond else 'FAIL: ') + msg)
    if not cond:
        fails += 1


def main(fdir, font, shell, mlog, audio):
    K.FONT = K.load_font(font)
    txt = open(shell, errors='replace').read()
    lines = txt.split('\n')
    modem = open(mlog, errors='replace').read().split('\n')

    def part(a, n=40):
        """The lines after the line `a`."""
        if a not in lines:
            return []
        i = lines.index(a) + 1
        return lines[i:i + n]

    def frame(name):
        try:
            f = K.Frame(f'{fdir}/{name}.rgb565')
        except OSError:
            f = None
        check(f is not None and (f.w, f.h) == (320, 480), f'frame {name}: taken')
        return f

    def big(f, y, s, fg, sc=2):
        return K.text_at(f, K.textc_x(0, 320, s, sc), y, s, fg, sc)

    def cen(f, x, w, y, s, fg):
        return K.text_at(f, K.textc_x(x, w, s), y, s, fg)

    def timer(f, y=94):
        for s in range(0, 30):
            t = '0:%02d' % s
            if big(f, y, t, OK, 3):
                return s
        return -1

    st = part('kp-status', 12)
    check('modem ready' in st and 'reg home' in st and 'operator T-Mobile' in st, 'phoned runs on the Teensy\'s image with the modem on /dev/eia2: modem ready, reg home, T-Mobile')

    f = frame('kp-home')
    if f:
        check(cen(f, 213, 106, 318, 'Phone', TXT) and f.at(238, 250) == GREEN_TILE and cen(f, 1, 106, 422, 'Messages', TXT) and f.at(26, 354) == PINK_TILE,
              'home: the Phone and Messages tiles, the ninth and tenth')
        check(cen(f, 0, 320, 436, 'swipe from an edge: notifications, open apps', DIM) and cen(f, 213, 106, 110, 'Clock', TXT), 'home: the other tiles where they were; the hint below the fourth row')
    f = frame('kp-phone')
    if f:
        check(K.text_at(f, 16, 28, 'T-Mobile', DIM) and all(f.at(277 + 7 * b, 39) == OK for b in range(4)), 'Phone: the operator and four bars of signal (from /phone/status)')
        check(cen(f, 12, 144, 59, 'Keypad', TXT) and f.at(20, 56) == PRI and cen(f, 164, 144, 59, 'Recent', TXT) and f.at(172, 56) == SURF and cen(f, 0, 320, 102, 'Enter a number', DIM),
              'Phone: the keypad view: Keypad lit, Recent, "Enter a number"')
        keys = '123456789*0#'
        check(all(K.text_at(f, K.textc_x(20 + (k % 3) * 96, 88, keys[k], 2), 160 + (k // 3) * 58, keys[k], TXT, 2) for k in range(12)) and f.at(160, 400) == OK,
              'Phone: twelve keys, the green button')
    f = frame('kp-number')
    if f:
        check(big(f, 94, '5550123', TXT), 'Phone: seven taps on the keypad: 5550123')
    f = frame('kp-number2')
    if f:
        check(big(f, 94, '5550129', TXT), 'Phone: backspace and 9: 5550129')
    check('dial 5550129' in modem, 'Phone: the green button -> "dial 5550129" to /phone/ctl -> ATD5550129; at the modem')
    f = frame('kp-dialing')
    if f:
        check(big(f, 54, '5550129', TXT) and cen(f, 0, 320, 104, 'Dialing...', DIM) and f.at(160, 400) == ACC, 'Phone: the call\'s screen: the number, "Dialing...", the red button')
        check(cen(f, 18, 92, 258, 'Mute', DIM) and cen(f, 114, 92, 258, 'Keys', DIM) and cen(f, 210, 92, 258, 'Speaker', DIM) and f.at(64, 186) == SURF, 'Phone: Mute, Keys, Speaker')
    f = frame('kp-alerting')
    if f:
        check(cen(f, 0, 320, 104, 'Ringing...', DIM), 'Phone: the other side rings: "Ringing..."')
    f = frame('kp-active')
    t1 = -1
    if f:
        t1 = timer(f)
        check(0 <= t1 <= 6, f'Phone: answered: the call\'s time counts, green (0:{t1:02d})')
    f = frame('kp-muted')
    c = part('kp-call', 8)
    if f:
        t2 = timer(f)
        check(f.at(64, 186) == PRI and f.at(256, 186) == PRI and 'mute on' in c and 'speaker on' in c and 'mute 1' in modem,
              'Phone: Mute and Speaker tapped: both lit, /phone/call says mute on, speaker on, the modem got AT+CMUT=1')
        check(t2 > t1 >= 0, f'Phone: ... and the time went on (0:{t2:02d})')
    f = frame('kp-keys')
    if f:
        check(K.text_at(f, K.textc_x(116, 88, '5', 2), 218, '5', TXT, 2) and cen(f, 20, 88, 414, 'Hide keys', TXT), 'Phone: Keys: the keypad in the call')
    check('dtmf 5' in modem and 'dtmf #' in modem, 'Phone: 5 and # tapped there -> AT+VTS=5, AT+VTS=#')
    check('hangup' in modem, 'Phone: the red button -> hangup -> AT+CHUP')
    f = frame('kp-ended')
    if f:
        check(cen(f, 0, 320, 102, 'Enter a number', DIM) and f.at(160, 400) == OK, 'Phone: the call over: the keypad again')
    f = frame('kp-recent')
    if f:
        check(f.at(172, 56) == PRI and K.text_at(f, 52, 100, '5550129', TXT) and K.text_at(f, 52, 118, 'Outgoing  0:', PRI), 'Phone: Recent: the call, Outgoing, with its time (from /phone/log)')
    f = frame('kp-redial')
    if f:
        check(big(f, 94, '5550129', TXT) and f.at(20, 56) == PRI, 'Phone: a tap on it: its number on the keypad')

    f = frame('kp-ring')
    if f:
        check(cen(f, 0, 320, 160, 'Incoming call', DIM) and big(f, 190, '+15557654321', TXT), 'a call comes in while the Clock is on the screen: "Incoming call", the caller\'s number, over the whole screen')
        check(f.at(232, 356) == OK and cen(f, 180, 104, 422, 'Answer', DIM) and f.at(88, 356) == ACC and cen(f, 36, 104, 422, 'Decline', DIM), '... Answer, green, and Decline, red')
    f2 = frame('kp-ring2')
    if f2:
        check(cen(f2, 0, 320, 160, 'Incoming call', DIM) and big(f2, 190, '+15557654321', TXT), '... a swipe up and a tap beside the buttons leave it where it is')
    rc = part('kp-ringctl', 14)
    check('rate 16000' in rc, 'the ring: /dev/audio runs at the ring\'s 16000 Hz (%r)' % [l for l in rc if l.startswith('rate')][:1])
    try:
        raw = open(audio, 'rb').read()
    except OSError:
        raw = b''
    xs = [struct.unpack_from('<h', raw, i)[0] for i in range(0, len(raw) - 3, 4)]
    W = 560                                 # half a note at 16 kHz
    win = [xs[i:i + W] for i in range(0, max(0, len(xs) - W), W)]
    hi = [A.tone(w, 16000, 1175) for w in win]
    lo = [A.tone(w, 16000, 880) for w in win]
    nhi = len([a for a in hi if a > 3000])
    nlo = len([a for a in lo if a > 3000])
    check(nhi >= 2 and nlo >= 2, 'the ring: its two notes are in what the sound output sent (1175 Hz in %d half-notes, 880 Hz in %d, of %d frames captured; amplitude up to %.0f)'
          % (nhi, nlo, len(xs), max(hi + [0])))
    check('answer' in modem, 'Answer tapped -> answer -> ATA')
    f = frame('kp-answered')
    if f:
        check(big(f, 54, '+15557654321', TXT) and timer(f) >= 0 and K.text_at(f, K.textc_x(0, 320, 'Phone'), 4, 'Phone', TXT), '... and the Phone app is in front with the call: the number, its time')
    f = frame('kp-hungup')
    if f:
        check(cen(f, 0, 320, 102, 'Enter a number', DIM) or big(f, 94, '5550129', TXT), 'the caller hangs up: the keypad again')
    f = frame('kp-declined')
    lg = part('kp-log', 6)
    if f:
        check(not cen(f, 0, 320, 160, 'Incoming call', DIM) and modem.count('hangup') >= 2, 'a second call, Decline tapped: the screen is gone, hangup -> AT+CHUP')
    check(len(lg) >= 3 and re.match(r'^\d{10} out 5550129 \d+$', lg[0] or '') and re.match(r'^\d{10} in \+15557654321 \d+$', lg[1] or '') and re.match(r'^\d{10} declined \+15550003333 0$', lg[2] or ''),
          '/phone/log: out, in, declined (%r)' % lg[:3])

    sl = part('kp-smslog', 4)
    check(any(re.match(r'^000001 u \d{10} \+15551112222 Hello from the network$', l) for l in sl), 'a message arrives: its line in /phone/sms/log, unread')
    f = frame('kp-notif')
    if f:
        check(K.text_at(f, 62, 44, '+15551112222: Hello from the network', TXT), '... and a notification: "+15551112222: Hello from the network" (phoned -> the plumber\'s notify port -> flick)')
    f = frame('kp-msgs')
    if f:
        check(K.text_at(f, 16, 28, 'Messages', TXT, 2) and cen(f, 236, 72, 37, 'New', TXT), 'Messages: the title, New')
        check(K.text_at(f, 24, 77, '+15551112222', TXT) and K.text_at(f, 24, 95, 'Hello from the network', TXT) and f.at(283, 77) == ACC and cen(f, 270, 26, 78, '1', TXT),
              'Messages: the conversation: the number, the message\'s beginning, 1 unread')
    f = frame('kp-thread')
    seen = part('kp-seen', 4)
    if f:
        check(K.text_at(f, 56, 28, '+15551112222', TXT, 2) and K.text_at(f, 16, 223, 'Hello from the network', TXT) and f.at(12, 230) == SURF,
              'Messages: the conversation opened: the message in a bubble on the left')
        check(K.text_at(f, 22, 256, 'Message', DIM) and cen(f, 258, 54, 256, 'Send', TXT) and f.at(160, 300) != BG, '... the line to write on and Send above the on-screen keyboard, which came up')
    check(any(re.match(r'^000001 r ', l) for l in seen), '... and the message is read now (flag r: "seen NUMBER" to /phone/sms/ctl)')
    f = frame('kp-typed')
    if f:
        check(K.text_at(f, 16, 256, 'on my way', TXT) and f.at(262, 252) == PRI, 'Messages: "on my way" typed on the on-screen keyboard; Send lit')
    check('sent +15551112222 on my way' in modem, 'Send tapped -> "to +15551112222\\non my way" to /phone/sms/send -> the modem received it (PDU mode)')
    snt = part('kp-sent', 4)
    f = frame('kp-sent')
    if f:
        check(K.text_at(f, 250, 223, 'on my way', TXT) and f.at(246, 230) == OURS and K.text_at(f, 16, 201, 'Hello from the network', TXT) and K.text_at(f, 22, 256, 'Message', DIM),
              'Messages: ours in a bubble on the right, blue once it was sent; theirs above it; the line empty again')
    check(any(re.match(r'^000002 s \d{10} \+15551112222 on my way$', l) for l in snt), '... /phone/sms/log: message 2, sent')
    f = frame('kp-msgs2')
    if f:
        check(K.text_at(f, 24, 77, '+15551112222', TXT) and K.text_at(f, 24, 95, 'on my way', DIM) and f.at(283, 77) == SURF, 'Messages: back: the conversation shows the last message, nothing unread')
    f = frame('kp-new')
    if f:
        check(K.text_at(f, 56, 26, 'To:', DIM), 'Messages: New: a number is asked for')

    # the line: the Teensy's LPUART driver, the LPUART model, the emulated modem behind it
    ln = part('kp-line', 5)
    m = re.match(r'^rx (\d+) tx (\d+) overruns (\d+) dropped (\d+) errors (\d+) peak (\d+) throttled (\d+) stalled (\d+) irqs (\d+)$', ln[2] if len(ln) > 2 else '')
    check(len(ln) > 3 and ln[0] == 'baud 115200 flow off up 1' and ln[1] == 'rts on cts on dtr on ri off reset off power on', '/dev/eia2ctl: 115200 baud, up, the lines (%r)' % ln[:2])
    check(bool(m) and int(m.group(1)) > 1000 and int(m.group(2)) > 300 and m.group(3, 4, 5) == ('0', '0', '0') and int(m.group(9)) > 500,
          'the whole session went over the interrupt-driven line: %s' % (ln[2] if len(ln) > 2 else '?'))
    if m:
        print('info: /dev/eia2: the fullest the 2048-byte receive ring has been: %s bytes' % m.group(6))
    check(len(ln) > 3 and ln[3].startswith('rts on dtr on reset off power on cts on ri off resets 0 '), 'the model\'s lines before the reset (%r)' % (ln[3] if len(ln) > 3 else '?'))
    rs = part('kp-reset', 14)
    check('line reset' in modem and modem.count('restart') >= 1 and 'modem ready' in rs and any(l.startswith('rts on dtr on reset off power on cts on ri off resets 1 ') for l in rs),
          '"reset" written to /dev/eia2ctl: the reset line pulsed once, the modem restarted, phoned set it up again (modem ready)')
    fl = part('kp-flow', 14)
    check(len(fl) > 2 and fl[0] == 'baud 115200 flow on up 1' and fl[1] == 'rts on cts on dtr off ri off reset off power on' and 'modem ready' in fl and 'line dtr 0' in modem and 'line dtr 1' in modem,
          'flow on, dtr off: shown in /dev/eia2ctl, DTR reaches the modem, the phone goes on with RTS/CTS in use')
    # what it costs, for docs/phone.md
    blk = [l for l in part('kp-blocks', 14) if re.search(r' (phoned|flick)( |$)', l)]
    for l in blk:
        print('info: /proc/blocks: ' + ' '.join(l.split()))
    ph = [l for l in blk if l.split()[-1] == 'phoned']
    check(len(ph) >= 1 and all(int(l.split()[2]) <= 40 * 1024 for l in ph), 'phoned\'s memory on the Teensy\'s image (its code runs in place): %s bytes' % ', '.join(l.split()[2] for l in ph))
    check('kp-end' in lines and 'draw refused' not in txt, 'the session ran to its end; /dev/draw refused no screen')
    print(f'[kitphone] {checks} checks, {fails} failed')
    return fails


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:6]))
