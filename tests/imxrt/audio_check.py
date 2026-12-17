#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""What the SAI model sent while the kit system test played its files
(tests/imxrt/kitsys.sh, the sound part of kitsys_session.sh).

    python3 -I tests/imxrt/audio_check.py CAPTURE SHELL_TXT [MP3REF_DIR]

CAPTURE is every frame the SAI3 model sent while `capture on`, 4 bytes
each (left, right, s16le).  The session ends each part with a line
"seg-NAME" and the model's counters ("... captured N"), so part NAME is
the frames between the previous count and N.  Checked per part:
  * the rate the clock registers make (the model's own arithmetic) is the
    file's, exactly;
  * the samples are the file's, bit for bit, from the first that is not
    silence (vol 100: gain 1), so nothing was lost, doubled, swapped or
    reordered at the DMA's half-buffer boundaries, the ring's wrap or the
    player's writes; for the resampled file, the tone's frequency;
  * each channel's tone has its own frequency (zero crossings);
  * a start begins with the MQS driver's DC ramp (0 V up to the middle);
  * the underrun part: both halves arrive whole, with silence between, and
    /dev/audioctl counts exactly one underrun (the second half is written
    as 64 frames, a pause longer than a block, and the rest: a stream that
    ran dry is not started again on less than a block);
  * the model saw no FIFO underflow, no request unserved, no frame sent
    with the SAI set up wrongly;
  * MP3 parts (seg-FILE.mp3, seg-FILE.mp3_tMS for play -t MS, seg-FILE.mp3_sPCT
    for play -s PCT: the number of frames and the tones' pitch): the samples
    against minimp3's own decode on the host (MP3REF_DIR/FILE.raw, made by
    tests/imxrt/mp3ref.c), bit for bit (or at least 90 dB SNR), from the end
    of the output's fade-in to the end of the file, and play's count of
    the frames it wrote.
Exit status: the number of failures.
"""
import math, os, re, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio_gen  # noqa: E402

fails = 0
def ok(m): print('[audio] ok: ' + m)
def bad(m):
    global fails
    fails += 1
    print('[audio] FAIL: ' + m)


def freq(xs, rate):
    """Hz from the rising zero crossings of xs."""
    up = [i for i in range(1, len(xs)) if xs[i - 1] < 0 <= xs[i]]
    if len(up) < 3:
        return 0.0
    return (len(up) - 1) * rate / (up[-1] - up[0])


def sound(seg):
    """seg without the silence before and after it (and without the DC
    ramp of a start, which ends in the file's leading silence)."""
    a, b = 0, len(seg)
    while b > a and seg[b - 1] == (0, 0):
        b -= 1
    # the sound starts after the last stretch of 64 or more silent frames
    # (a tone has no such stretch inside; ramps and silences lie before it)
    run = 0
    for i in range(b):
        run = run + 1 if seg[i] == (0, 0) else 0
        if run >= 64:
            a = i
    while a < b and seg[a] == (0, 0):
        a += 1
    return seg[a:b]


def find(seg, want, n=16):
    """Where the frames want[0:n] start in seg, or -1."""
    head = want[:n]
    for i in range(0, len(seg) - n + 1):
        if seg[i] == head[0] and seg[i:i + n] == head:
            return i
    return -1


MP3REF = None
MP3_RATES = {'s44': 44100, 'm22v': 22050, 'm8': 8000, 'st48': 48000}
FADE = 1280             # the output's fade-in at a start: 4 blocks of 256 (and a block spare)


def snr(a, b):
    """dB of b over the difference a - b (both lists of frames)."""
    sig = sum(x * x + y * y for x, y in b) or 1
    err = sum((x - u) ** 2 + (y - v) ** 2 for (x, y), (u, v) in zip(a, b))
    return float('inf') if err == 0 else 10 * math.log10(sig / err)


def mp3_part(name, seg, fs, rem, txt):
    """An MP3 part (seg-FILE.mp3, or seg-FILE.mp3_tMS for play -t MS): the
    captured frames against minimp3's own decode on the host (mp3ref.c),
    from the end of the output's fade-in to the end of the file; and play's
    count of the frames it wrote, which with that shows the start is to
    the frame (a frame more or less would shift where the file ends)."""
    base, _, at = name.partition('_t')
    base, _, sp = base.partition('_s')
    stem = base[:-4]
    ms = int(at or 0)
    raw = open(os.path.join(MP3REF, stem + '.raw'), 'rb').read()
    ref = [struct.unpack_from('<hh', raw, i) for i in range(0, len(raw) - 3, 4)]
    rate = MP3_RATES[stem]
    if fs != rate or rem != 0:
        bad('%s: the clock registers make %d Hz + %d millionths, the file is %d Hz' % (name, fs, rem, rate))
    else:
        ok('%s: the clock registers make exactly %d Hz' % (name, fs))
    k = txt.find('\nseg-' + name + '\n')
    m = None
    for m in re.finditer(r'play: (\d+) frames', txt[:max(k, 0)]):
        pass
    if sp:
        # play -s PCT: WSOLA; as many frames as the speed says, the tones' pitch kept
        pct = int(sp)
        want_n = len(ref) * 100 / pct
        n = int(m.group(1)) if m else 0
        if abs(n - want_n) <= want_n * 0.02:
            ok('%s: play -s %d wrote %d frames for the file\'s %d (%.3f of them)' % (name, pct, n, len(ref), n / len(ref)))
        else:
            bad('%s: play -s %d wrote %d frames, want about %d' % (name, pct, n, want_n))
        nz = sound(seg)
        mid = nz[len(nz) // 5:len(nz) * 4 // 5]     # (not the encoder's delay: near-silence)
        fl = freq([f[0] for f in mid], rate)
        fr = freq([f[1] for f in mid], rate)
        wl, wr = {'st48': (660, 990)}.get(stem, (0, 0))
        if abs(fl - wl) < wl * 0.01 and abs(fr - wr) < wr * 0.01 and len(nz) > want_n * 0.9:
            ok('%s: the tones still %.1f Hz and %.1f Hz (the file\'s %d and %d): the pitch kept, %d frames of sound' % (name, fl, fr, wl, wr, len(nz)))
        else:
            bad('%s: tones %.1f Hz and %.1f Hz (want %d and %d), %d frames of sound' % (name, fl, fr, wl, wr, len(nz)))
        return
    off = ms * rate // 1000
    want = ref[off + FADE:]
    i = find(seg, want)
    got = seg[i:i + len(want)] if i >= 0 else []
    if i >= 0 and got == want and all(f == (0, 0) for f in seg[i + len(want):]):
        ok('%s: %d frames bit for bit against minimp3 (host), to the end of the file (SNR inf)' % (name, len(want)))
    elif i >= 0 and len(got) == len(want) and snr(got, want) >= 90:
        ok('%s: %d frames, SNR %.1f dB against minimp3 (host), %d differ' % (name, len(want), snr(got, want), sum(1 for a, b in zip(got, want) if a != b)))
    else:
        n = 0
        while i >= 0 and n < len(want) and i + n < len(seg) and seg[i + n] == want[n]:
            n += 1
        bad('%s: the reference decode was not found whole (start %d, %d of %d frames match%s)' % (name, i, n, len(want), (', SNR %.1f dB' % snr(got, want)) if got else ''))
    if m and int(m.group(1)) == len(ref) - off:
        ok('%s: play wrote %d frames, the reference\'s %d%s' % (name, int(m.group(1)), len(ref), (' less the %d before %d ms' % (off, ms)) if ms else ''))
    else:
        bad('%s: play wrote %s frames, want %d' % (name, m.group(1) if m else '?', len(ref) - off))


def clip(v):
    return max(-32768, min(32767, v))


def scaled(fr, g):
    """frames at gain g (Q15), as audio_fill applies it: (s * g) >> 15"""
    return [((l * g) >> 15, (r * g) >> 15) for l, r in fr]


def resampled(fr, step):
    """fr at a step of `step` (16.16 input frames an output frame), as
    audio_fill resamples a stream: linear interpolation from silence before
    its first frame, the fraction taken as 15 bits."""
    out, phase, h, pl, pr = [], 0, 0, 0, 0
    while h < len(fr):
        cl, cr = fr[h]
        f = phase >> 1
        out.append((pl + (((cl - pl) * f) >> 15), pr + (((cr - pr) * f) >> 15)))
        phase += step
        while phase >= 65536 and h < len(fr):
            phase -= 65536
            pl, pr = fr[h]
            h += 1
    return out


def mixed(seg, streams, lo):
    """seg against the clipped sum of streams [(template, start)], from
    frame lo on: the number of frames that differ, and the first."""
    bad_n, first = 0, -1
    for j in range(lo, len(seg)):
        l = r = 0
        for t, d in streams:
            if d <= j < d + len(t):
                l += t[j - d][0]
                r += t[j - d][1]
        if seg[j] != (clip(l), clip(r)):
            bad_n += 1
            if first < 0:
                first = j
    return bad_n, first


def start_of(seg, known, t, lo, n=64):
    """Where stream t starts in seg, given the streams `known` (whose sum
    is all there is before it): the first frame from lo on where the next
    n frames are the clipped sum of them and t."""
    def at(j, extra):
        l = r = 0
        for tt, d in known + extra:
            if d <= j < d + len(tt):
                l += tt[j - d][0]
                r += tt[j - d][1]
        return (clip(l), clip(r))
    k = 0
    while k < len(t) - n and t[k] == (0, 0):
        k += 1
    for d in range(lo, len(seg) - n - k):
        if seg[d + k] == at(d + k, [(t, d)]) and seg[d + k] != at(d + k, []):
            if all(seg[d + j] == at(d + j, [(t, d)]) for j in range(k, k + n)):
                return d
    return -1


def first_of(seg, t, n=16):
    """Where t starts in seg when it starts alone (after the output's fade-in)."""
    i = find(seg, t[FADE:], n)
    return i - FADE if i >= 0 else -1


def wav_frames(blob):
    """The frames of an 8-bit mono WAV file as play writes them."""
    k = blob.find(b'data') + 8
    return [((b - 128) * 256, (b - 128) * 256) for b in blob[k:]]


def mix_part(name, seg, txt, want):
    """The mixer's parts (kitsys_session.sh): the captured frames must be
    the clipped sum of the streams, each at its gain, resampled to 44.1 kHz
    where it is not, and shifted to where it started, frame for frame."""
    fr = {k[4:-4]: want[k][1] for k in want if k.startswith('mix/')}
    step22 = (22050 << 16) // 44100
    if name in ('mix3', 'clip', 'resample'):
        if name == 'mix3':
            order = [fr['mix-a'], fr['mix-b'], fr['mix-c']]
        elif name == 'clip':
            order = [fr['loud-a'], fr['loud-b']]
        else:
            order = [fr['mix-a'], resampled(want['low-8bit.wav'][1], step22)]
        d0 = first_of(seg, order[0])
        if d0 < 0:
            bad('%s: the first stream was not found whole after its fade-in' % name)
            return
        streams = [(order[0], d0)]
        for t in order[1:]:
            d = start_of(seg, streams, t, streams[-1][1] + 1)
            if d < 0:
                bad('%s: stream %d of %d was not found in the mix' % (name, len(streams) + 1, len(order)))
                return
            streams.append((t, d))
        nbad, first = mixed(seg, streams, d0 + FADE)
        starts = ', '.join('%.0f ms' % ((d - d0) * 1000.0 / 44100) for t, d in streams[1:])
        clipped = sum(1 for j in range(len(seg)) if 32767 in seg[j] or -32768 in seg[j])
        if nbad == 0:
            what = {'mix3': 'three streams of 44.1 kHz noise (+-6000), the 2nd and 3rd joining at %s: every frame the exact sum, through one, two, three, two and one streams' % starts,
                    'clip': 'two streams of +-20000 noise (the 2nd at %s): every frame the sum clipped to 16 bits (%d frames clipped)' % (starts, clipped),
                    'resample': 'a 22.05 kHz stream over a 44.1 kHz one, joining at %s: every frame the 44.1 kHz one plus the other interpolated to 44.1 kHz' % starts}[name]
            ok('%s: %s, %d frames' % (name, what, len(seg) - d0 - FADE))
        else:
            bad('%s: %d frames differ from the sum, the first at %d (streams at %s)' % (name, nbad, first, [d for t, d in streams]))
        if name == 'clip' and clipped == 0:
            bad('clip: nothing clipped (the test signals are too soft)')
        if name == 'mix3':
            m = re.search(r'mix3-ctl\s*\n((?:[a-z]+ .*\n)+)', txt)
            lines = m.group(1).splitlines() if m else []
            st = [l for l in lines if l.startswith('stream ')]
            ns = [l for l in lines if l.startswith('streams ')]
            if len(st) >= 2 and ns and int(ns[0].split()[1]) == len(st) and all(' rate 44100 vol 100 ' in l for l in st):
                ok('mix3: /dev/audioctl lists %d streams while they play, each at 44100 Hz, vol 100' % len(st))
            else:
                bad('mix3: /dev/audioctl\'s streams: %s' % lines)
        m = re.search(r'seg-%s\s*\n.*\n(?:.*\n)*?underruns (\d+)' % name, txt)
        if m and int(m.group(1)) == 1:
            ok('%s: no underrun counted (still the one of the underrun part)' % name)
        else:
            bad('%s: underruns %s' % (name, m.group(1) if m else '?'))
        return
    if name == 'vol':
        # master volume 50 (gain 8192); the 22.05 kHz stream, alone once the
        # first has ended, then turned down to 50 as well (its gain 8192 *
        # 8192 >> 15 = 2048), then paused
        a = scaled(fr['mix-a'], 8192)
        tone = resampled(wav_frames(want['A long tone.wav'][0]), step22)
        b1 = scaled(tone, 8192)
        b2 = scaled(tone, 2048)
        d0 = first_of(seg, a)
        db = start_of(seg, [(a, d0)], b1, d0 + 1) if d0 >= 0 else -1
        if d0 < 0 or db < 0:
            bad('vol: the streams were not found (%d, %d)' % (d0, db))
            return
        res = [(seg[j][0] - (a[j - d0][0] if d0 <= j < d0 + len(a) else 0), seg[j][1] - (a[j - d0][1] if d0 <= j < d0 + len(a) else 0)) for j in range(len(seg))]
        x = db
        while x < len(seg) and x - db < len(b1) and res[x] == b1[x - db]:
            x += 1
        # the gain moves within one block (256 frames), then the new gain
        # until the pause, which fades it out over up to 4 blocks to silence
        y = x + 256
        while y < len(seg) and y - db < len(b2) and res[y] == b2[y - db]:
            y += 1
        z = len(seg)
        while z > y and res[z - 1] == (0, 0):
            z -= 1
        quiet = z - y <= 1024 + 256
        if x > d0 + len(a) and y - x > 0.4 * 44100 and quiet:
            ok('vol: master vol 50: both streams at gain 0.25 exactly, the 22.05 kHz one resampled; "stream ID vol 50" on it, alone: at 0.0625 exactly within a block, for %.0f ms; "stream ID pause": faded out within %d frames, then silence to the end (%d frames)' % ((y - x - 256) * 1000.0 / 44100, z - y, len(seg) - z))
        else:
            bad('vol: not as expected (first stream %d..%d, second from %d: gain 0.25 to %d, 0.0625 from %d to %d, silent from %d: %s)' % (d0, d0 + len(a), db, x, x + 256, y, z, quiet))
        m = re.search(r'vol-ctl\s*\n((?:[a-z]+ .*\n)+)', txt)
        lines = m.group(1).splitlines() if m else []
        st = [l for l in lines if l.startswith('stream ')]
        if any(l == 'vol 50' for l in lines) and len(st) == 1 and ' rate 22050 vol 50 ' in st[0]:
            ok('vol: /dev/audioctl: the master at 50, the stream at 22050 Hz at 50')
        else:
            bad('vol: /dev/audioctl says %s' % lines)
        return


def tone(xs, rate, f):
    """The amplitude of the f Hz component of xs (a correlation)."""
    c = sum(x * math.cos(2 * math.pi * f * i / rate) for i, x in enumerate(xs))
    s_ = sum(x * math.sin(2 * math.pi * f * i / rate) for i, x in enumerate(xs))
    return 2 * math.hypot(c, s_) / max(1, len(xs))


def notify_part(seg, fs):
    """A notification (flick, /mnt/plumb/notify) while Music plays "Ab
    tone" (440 Hz at 16000 Hz): the chime's two notes, 880 Hz and then
    1320 Hz, mixed over the tone, which goes on."""
    W = 1024
    win = [[f[0] for f in seg[i:i + W]] for i in range(0, len(seg) - W, W // 2)]
    a880 = [tone(w, fs, 880) for w in win]
    a1320 = [tone(w, fs, 1320) for w in win]
    a330 = [tone(w, fs, 440) for w in win]
    i880 = max(range(len(win)), key=lambda i: a880[i]) if win else -1
    i1320 = max(range(len(win)), key=lambda i: a1320[i]) if win else -1
    music = min(a330) if win else 0
    if win and a880[i880] > 400 and a1320[i1320] > 400 and i1320 > i880 and a880[0] < 100 and a880[-1] < 100 and music > 2000:
        ok('notify: the chime over the music: 880 Hz (amplitude %.0f) at %.0f ms, then 1320 Hz (%.0f) at %.0f ms, none before or after; the 440 Hz tone throughout (at least %.0f)'
           % (a880[i880], i880 * W / 2 * 1000.0 / fs, a1320[i1320], i1320 * W / 2 * 1000.0 / fs, music))
    else:
        bad('notify: chime not found as expected (880 Hz %s, 1320 Hz %s, 440 Hz min %.0f)' % ([round(x) for x in a880], [round(x) for x in a1320], music))


def mix_wait(txt):
    """`rate N mix`: the writer of a sound to be mixed in never waits for
    the output (2026-12-16; the session's mixw- lines).  Until then flick's
    chime, written with a plain `rate 44100` while Music was paused on a
    22050 Hz file, stopped the output and waited for its ramp down, and a
    sound that came while the output ramped down after its idle time waited
    for the ramp's end."""
    def ctl(mark):
        m = re.search(mark + r'\s*\nstate (\w+)\s*\nrate (\d+)(?:.*\n)*?irqs \d+ errors \d+ starts (\d+)', txt)
        return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None
    b, a = ctl('mixw-before'), ctl('mixw-after')
    m = re.search(r'^mixw-running (\d+)\s*$', txt, re.M)
    if b and a and m and b[0] == 'paused' and b[1] == 22050 and a[1] == 22050 and a[2] == b[2] and int(m.group(1)) <= 20:
        ok('rate N mix: a 44100 Hz sound into the output that runs at 22050 Hz with only a paused stream: written in %s ms (20 at most), the output not stopped for it (still 22050 Hz, %d starts)' % (m.group(1), a[2]))
    else:
        bad('rate N mix: into the running 22050 Hz output: took %s ms; /dev/audioctl before %s, after %s (state, rate, starts)' % (m.group(1) if m else '?', b, a))
    # mixw-down TURNS-BEFORE then pairs: the sink's place ("out" of the
    # model) waited for, the ms the sound's writer took; the first sound
    # starts the idle time
    m = re.search(r'^mixw-down((?: -?\d+){10})\s*\n.* turns (\d+) out \d+\s*$', txt, re.M)
    v = [int(x) for x in m.group(1).split()] if m else []
    if v:
        ms, at, dt = [v[1], v[3], v[5], v[7], v[9]], [v[2], v[4], v[6], v[8]], int(m.group(2)) - v[0]
    if v and max(ms) <= 20 and at[0] == 3 and at[1] == 3 and at[2] in (4, 5) and at[3] == 0 and dt == 3:
        ok('rate N mix: sounds written as the output ramps down after its idle time, half way down, while it holds 0 V, and once it is off: %s ms each (20 at most); the first three turned the ramp round (turns +%d), the last started the output' % (' '.join(str(x) for x in ms[1:]), dt))
    else:
        bad('rate N mix: sounds at the output\'s ramp down: %s (turns before, then ms of the first; where the sink was (3 ramp down, 4-5 0 V, 0 off) and the ms of each: 20 ms at most, and 3 turns: %s)' % (v, (int(m.group(2)) - v[0]) if v else '?'))
    b, a = ctl('mixw-plain-before'), ctl('mixw-plain-after')
    m = re.search(r'^mixw-plain (\d+)\s*$', txt, re.M)
    if b and a and m and b[1] == 22050 and a[1] == 44100 and a[2] == b[2] + 1 and 80 <= int(m.group(1)) <= 300:
        ok('rate N (no mix), the same sound: the output is stopped and started at 44100 Hz for it, and its writer waits for the ramp down: %s ms (the ramp is 100 ms)' % m.group(1))
    else:
        bad('rate N (no mix) into the paused 22050 Hz output: took %s ms (80..300); /dev/audioctl before %s, after %s (state, rate, starts)' % (m.group(1) if m else '?', b, a))
    e = ctl('mixw-end')
    if e and e[0] == 'off' and re.search(r'mixw-end\s*\n(?:.*\n){0,12}?streams 0\s*$', txt, re.M):
        ok('... the paused play ended, no stream left, the output off')
    else:
        bad('after the mix part: /dev/audioctl %s, or a stream is left' % (e,))


def main(argv):
    global MP3REF
    MP3REF = argv[3] if len(argv) > 3 else None
    cap = open(argv[1], 'rb').read()
    txt = open(argv[2], errors='replace').read()
    frames = [struct.unpack_from('<hh', cap, i) for i in range(0, len(cap) - 3, 4)]
    segs = re.findall(r'seg-(\S+)\s*\n\s*fs (\d+) rem (\d+) te (\d) mqs (\d) frames (\d+) empty (\d+) unserved (\d+) overflow (\d+) badcfg (\d+) dmairqs (\d+) irqs (\d+) fifoerr (\d+) dmaerr (\d+) captured (\d+)', txt)
    if not segs:
        bad('no parts found in the shell output')
        return fails
    ok('%d frames captured, %d parts: %s' % (len(frames), len(segs), ' '.join(s[0] for s in segs)))
    want = audio_gen.files()
    prev = 0
    for s in segs:
        name, fs, rem, te, mqs, nfr, empty, unserved, overflow, badcfg, dmairqs, irqs, fifoerr, dmaerr, captured = s
        fs, rem, captured = int(fs), int(rem), int(captured)
        seg = frames[prev:captured]
        prev = captured
        info = '%s: %d frames, fs %d' % (name, len(seg), fs)
        if int(mqs) != 1:
            bad(info + ': the SAI / GPR2 / clock gates are not set up for MQS')
        if int(empty) or int(unserved) or int(overflow) or int(badcfg) or int(fifoerr) or int(dmaerr):
            fe = re.search(r'seg-%s\s*\n.* firstempty (\S+)' % re.escape(name), txt)
            bad(info + ': model errors: FIFO empty %s, unserved %s, overflow %s, bad set-up %s, FIFO errors %s, DMA errors %s (the first empty at system ms / sink place: %s)' % (empty, unserved, overflow, badcfg, fifoerr, dmaerr, fe.group(1) if fe else '?'))
        else:
            ok(info + ': the FIFO never ran empty, every DMA request served (%s DMA interrupts so far)' % dmairqs)
        if name == 'notify':
            notify_part(seg, fs)
            continue
        if name in ('mix3', 'clip', 'resample', 'vol'):
            mix_part(name, seg, txt, want)
            continue
        if name == 'underrun':
            raw = want['part1.raw'][0] + want['part2.raw'][0]
            exp = [struct.unpack_from('<hh', raw, i) for i in range(0, len(raw), 4)]
            half = len(exp) // 2
            # the first half after the fade-in of the output's start (4 blocks)
            i1 = find(seg, exp[1024:half]) - 1024
            i2 = find(seg, exp[half:]) if i1 >= 0 else -1
            if i1 >= 0 and seg[i1 + 1024:i1 + half] == exp[1024:half] and i2 > i1 + half and seg[i2:i2 + half] == exp[half:] and all(f == (0, 0) for f in seg[i1 + half:i2]):
                ok('underrun: both halves whole (the first after its fade-in), %d frames of silence between them (%.0f ms)' % (i2 - i1 - half, (i2 - i1 - half) * 1000.0 / 44100))
            else:
                bad('underrun: the halves were not found whole (at %d, %d)' % (i1, i2))
            m = re.search(r'seg-underrun\s*\n.*\n(?:.*\n)*?underruns (\d+) silence (\d+)', txt)
            if m and int(m.group(1)) == 1 and int(m.group(2)) > 0:
                ok('underrun: /dev/audioctl counts 1 underrun, %s frames of silence' % m.group(2))
            else:
                bad('underrun: /dev/audioctl says %s' % (str(m.groups()) if m else 'nothing'))
            continue
        if name == 'sine-marker.wav':
            # the output started in this part: the DC ramp first
            r = seg[:4608]
            if r and r[0] == (-32768, -32768) and all(f[0] == f[1] for f in r) and all(r[i][0] <= r[i + 1][0] for i in range(len(r) - 1)) and -100 < r[-1][0] < 0 and seg[4608] == (0, 0):
                ok('sine-marker: the output began with the DC ramp: 4608 frames from -32768 (0 V) up to %d, then silence' % r[-1][0])
            else:
                bad('sine-marker: no DC ramp at the start (%s ... %s)' % (r[:2], r[-2:]))
        if '.mp3' in name:
            mp3_part(name, seg, fs, rem, txt)
            continue
        blob, exp, rate = want[name]
        if fs != rate or rem != 0:
            bad('%s: the clock registers make %d Hz + %d millionths, the file wants %d' % (name, fs, rem, rate))
        else:
            ok('%s: the clock registers make exactly %d Hz' % (name, fs))
        if exp is not None:
            body = exp
            k = 0
            while k < len(body) and body[k] == (0, 0):
                k += 1
            body = body[k:]
            while body and body[-1] == (0, 0):
                body = body[:-1]
            i = find(seg, body)
            if i >= 0 and seg[i:i + len(body)] == body:
                ok('%s: all %d frames of the file, bit for bit, in order, from frame %d of the part' % (name, len(body), i))
            else:
                n = 0
                if i >= 0:
                    while n < len(body) and i + n < len(seg) and seg[i + n] == body[n]:
                        n += 1
                bad('%s: the file\'s frames were not found whole (start %d, %d frames match of %d)' % (name, i, n, len(body)))
            nz = sound(seg)
            fl = freq([f[0] for f in nz], rate)
            fr = freq([f[1] for f in nz], rate)
            print('[audio]   %s: tones measured left %.1f Hz, right %.1f Hz' % (name, fl, fr))
        else:
            nz = sound(seg)
            fl = freq([f[0] for f in nz], rate)
            same = all(f[0] == f[1] for f in nz)
            if abs(fl - 1000) < 5 and same and len(nz) > rate // 3:
                ok('%s: resampled to %d Hz: a %.1f Hz tone (the file\'s 1000 Hz), both channels the same, %d frames' % (name, rate, fl, len(nz)))
            else:
                bad('%s: resampled: %.1f Hz, channels equal %s, %d frames' % (name, fl, same, len(nz)))
        if name == 'sine-marker.wav':
            seg_nz = sound(seg)
            # the sine part: after the marker
            sl = [f[0] for f in seg_nz[4096:4096 + 44100]]
            sr = [f[1] for f in seg_nz[4096:4096 + 44100]]
            fl, fr = freq(sl, fs), freq(sr, fs)
            if abs(fl - 1000) < 1 and abs(fr - 441) < 1:
                ok('sine-marker: left %.2f Hz, right %.2f Hz: the channels where they belong' % (fl, fr))
            else:
                bad('sine-marker: left %.2f Hz, right %.2f Hz (want 1000, 441)' % (fl, fr))
        if name == 'adpcm.wav':
            if abs(fl - 700) < 2 and abs(fr - 1300) < 2:
                ok('adpcm: left %.1f Hz, right %.1f Hz' % (fl, fr))
            else:
                bad('adpcm: left %.1f Hz, right %.1f Hz (want 700, 1300)' % (fl, fr))
    st = re.findall(r'play: (/sd/music/\S+): (.*)\n\s*play-status (\d+)', txt)
    if [(a, c) for a, b, c in st] == [('/sd/music/bad-24bit.wav', '1'), ('/sd/music/none.wav', '1')] and 'only 8- and 16-bit' in st[0][1]:
        ok('play refuses a 24-bit file and a missing one, status 1: ' + '; '.join(b for a, b, c in st))
    else:
        bad('play\'s refusals: %s' % str(st))
    if 'echo: audio: rate 8000..48000' in txt:
        ok('/dev/audioctl refuses rate 96000 with its range')
    else:
        bad('/dev/audioctl took rate 96000')
    m = re.search(r'idle-check\s*\nstate (\w+)', txt)
    if m and m.group(1) == 'off':
        ok('the output is off again after the idle time (state off)')
    else:
        bad('the output did not go off after the idle time: %s' % (m.group(1) if m else '?'))
    mix_wait(txt)
    print('[audio] %d failures' % fails)
    return fails


if __name__ == '__main__':
    sys.exit(main(sys.argv))
