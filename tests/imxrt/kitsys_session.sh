# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The session tests/imxrt/kitsys.sh types at the kit system's shell (sourced
# there: sh, frame, touch_, key, typ come from it).  Every `frame NAME` is a
# picture tests/imxrt/kitsys_check.py looks at; every `pix NAME` records
# /dev/draw's counters (the pixels sent so far) for the numbers in
# docs/flick-micro.md, section 8.  Touch coordinates are the panel's
# (portrait 320 x 480).
pix() { sh "echo measure $1"; sh 'cat /dev/draw/ctl'; }
# start a background job; its pid in BGPID: the "[n] pid" line the shell
# prints for it, waited for (on a slow host it can come after the command's
# end mark), not whichever such line happens to be the last
njobs() { grep -ao '\[[0-9]*\] [0-9]*' $B/shell.out | wc -l; }
bg() { local c0 i=0; c0=$(njobs); sh "$1"; while [ "$(njobs)" -le "$c0" ] && [ $i -lt 300 ]; do sleep 0.1; i=$((i+1)); done; BGPID=$(grep -ao '\[[0-9]*\] [0-9]*' $B/shell.out | tail -1 | cut -d' ' -f2); }
# a tap and what follows it typed as ONE line: how long the guest waits
# between the two is then the guest's own business (sleep in guest time,
# kitsys.sh runs QEMU with -icount), not the host's typing and polling,
# which can take seconds on a loaded machine while the sound plays on
tapsh() { local x=$1 y=$2; shift 2; sh "echo tap $x $y > /dev/model/touch; $*"; }
# Two seconds of a screen that shows the time: frame NAME and the counters,
# 2 s of the guest's time later frame NAME-2 and the counters, all on one
# line.  It begins 0.5 s after a second of the system's clock began (the
# guest sleeps until then: /dev/ticks), as the switcher's scroll step below
# begins at 0.3 s: flick draws what a new second changes when it next wakes,
# 250 ms after the second at most, so at 0.5 s that commit is over and the
# next is half a second away, and the second reading falls at 2.5 s: exactly
# two seconds' commits lie between the two, whenever the host types the line.
twosec() { sh "t = int(open(\"/dev/ticks\").read()) ; w = 1500 - t % 1000 ; s = str(w // 1000) + \".\" + str(1000 + w % 1000)[1:] ; sleep \$s ; echo frame $1 > /dev/model/panel; echo measure $1; cat /dev/draw/ctl; sleep 2; echo frame $1-2 > /dev/model/panel; echo measure $1-2; cat /dev/draw/ctl"; }

# the shell's first lines on the panel: printed while the panel was being
# reset and woken (386 ms of waits in the display thread), drawn once it was.
# The second of sleep is the guest's: the set-up is over when the boot lines
# are read, however soon after the prompt the host types this (the first
# command came at 437 to 473 ms of guest time on an idle host, less on a busy
# one: the guest's clock runs behind the host's while it waits, and once the
# panel's mark was not there yet).
sh "sleep 1; echo panel-shell-lines \$(grep -c 'Type .help' /dev/screen/text); grep boot /dev/kmesg"
# the panel's read-back self-test (drivers/display/st7796.ad), through the
# Teensy's own bus code and the models: its line in the kernel log, and the
# same in /dev/screen/ctl; and no boot splash: this boot is at level 3,
# entered before the panel was up (drivers/display/ccon.ad)
sh "echo panel-rb; grep 'panel: read back' /dev/kmesg; cat /dev/screen/ctl; grep -c 'boot splash' /dev/kmesg"

# ---- sound (docs/audio.md; tests/imxrt/audio_check.py checks the capture) ----
# Each part: capture on, play, wait for the ring to drain, capture off, then
# "seg-NAME" and the model's counters, then /dev/audioctl.
seg() { sh "echo capture off > /dev/model/audio; echo seg-$1; cat /dev/model/audio; cat /dev/audioctl; echo seg-at \$(cat /dev/ticks)"; }
# Wait, by the sound's clock, until what was played has gone out: no stream
# left (a stream ends when its ring has played out), then 1024 more frames
# from the SAI model (the two blocks of the DMA's buffer and the FIFO), or
# the output off.  Until 2026-12-16 a part slept 1 s of the system's clock
# here; on a busy PC the sound's clock falls behind it (kitsys.sh, -icount),
# and with the host stalled a third of the time m8.mp3's last 112 frames were
# still to come when the capture stopped (2 of 6 runs).
sh 'def drain(): { for i in range(500): { if "streams 0\n" in open("/dev/audioctl").read(): { break } ; sleep 0.02 } ; f0 = int(open("/dev/model/audio").read().split()[9]) ; for i in range(500): { m = open("/dev/model/audio").read().split() ; if m[5] == "0" or int(m[9]) >= f0 + 1024: { break } ; sleep 0.01 } }'
sh 'cat /dev/audioctl'
sh 'ls /sd/music'
sh 'echo vol 100 > /dev/audioctl'
for f in sine-marker adpcm low-8bit high-96k; do
    sh 'echo capture on > /dev/model/audio'
    sh "play /sd/music/$f.wav"
    sh 'drain()'
    seg $f.wav
done
# MP3 (lib/mp3/minimp3.ad): four files, and one started 1 s in (play -t)
for f in s44 m22v m8 st48; do
    sh 'echo capture on > /dev/model/audio'
    sh "play /sd/mp3/$f.mp3"
    sh 'drain()'
    seg $f.mp3
done
sh 'echo capture on > /dev/model/audio'
sh 'play -t 1000 /sd/mp3/s44.mp3'
sh 'drain()'
seg s44.mp3_t1000
sh 'echo capture on > /dev/model/audio'
sh 'play -s 150 /sd/mp3/st48.mp3'
sh 'drain()'
seg st48.mp3_s150
sh 'play -i /sd/mp3/s44.mp3 /sd/mp3/m22v.mp3 "/sd/books/One File.mp3"'
# an underrun: the second half written 1 s after the first, through the
# same open file (one stream: two programs that each open /dev/audio are
# two streams, and the end of one is no underrun).  The second half comes
# as its first 64 frames, 8 ms of nothing (more than a block of the sink,
# 5.8 ms) and the rest: the stream ran dry and is not started again on 64
# frames (drivers/audio/audio.ad, AU_PRIME), so there is one underrun and
# the half is whole.  hamsh writes a file in pieces of 64 frames anyway;
# before the driver waited for a block's worth, the sink's interrupt
# falling between the first of them gave 64 or 192 frames, silence, the
# rest, and a second underrun: when the sound's clock had slipped against
# the system's on a busy host (kitsys.sh), 2 of 24 runs.
sh 'echo capture on > /dev/model/audio'
sh 'echo rate 44100 > /dev/audioctl; f = open("/dev/audio", "wb") ; f.write(open("/sd/music/part1.raw", "rb").read()) ; sleep 1 ; b = open("/sd/music/part2.raw", "rb").read() ; f.write(b[:256]) ; sleep 0.008 ; f.write(b[256:]) ; f.close() ; drain()'
seg underrun
# the mixer (drivers/audio/audio.ad): every open of /dev/audio a stream.
# Three plays at once, each started a little after the one before; two that
# clip; the master volume at 50 and a second stream (a 22.05 kHz file, so
# resampled) turned down to 50 while it plays alone (its id and pid: the
# last stream line), then paused and its play ended; one at 22050 Hz over
# one at 44100
sh 'echo capture on > /dev/model/audio'
sh 'play -q /sd/mp3/mix/mix-a.wav &; sleep 0.15 ; play -q /sd/mp3/mix/mix-b.wav &; sleep 0.1 ; play -q /sd/mp3/mix/mix-c.wav ; echo mix3-ctl ; cat /dev/audioctl ; drain()'
seg mix3
sh 'echo capture on > /dev/model/audio'
sh 'play -q /sd/mp3/mix/loud-a.wav &; sleep 0.1 ; play -q /sd/mp3/mix/loud-b.wav ; drain()'
seg clip
sh 'echo vol 50 > /dev/audioctl ; echo capture on > /dev/model/audio'
sh 'play -q /sd/mp3/mix/mix-a.wav &; sleep 0.1 ; play -q "/sd/music/A long tone.wav" &; sleep 2 ; for l in $(grep "^stream " /dev/audioctl) { sid = l.split()[1] ; spid = l.split()[3] } ; echo stream $sid vol 50 > /dev/audioctl ; echo vol-ctl ; cat /dev/audioctl ; sleep 0.6 ; echo stream $sid pause > /dev/audioctl ; sleep 0.3 ; echo kill > /proc/$spid/ctl ; sleep 0.5'
seg vol
sh 'echo vol 100 > /dev/audioctl ; echo capture on > /dev/model/audio'
sh 'play -q /sd/mp3/mix/mix-a.wav &; sleep 0.1 ; play -q /sd/music/low-8bit.wav ; drain()'
seg resample
sh 'play /sd/music/bad-24bit.wav; echo play-status $status'
sh 'play /sd/music/none.wav; echo play-status $status'
sh 'echo rate 96000 > /dev/audioctl'
sh 'sleep 3; echo idle-check; cat /dev/audioctl'   # off again after the idle time
# `rate N mix` (drivers/audio/audio.ad; flick's chime and ring): the writer
# of such a sound does not wait for the output.  "A long tone" (22050 Hz)
# played and paused: the output runs on at 22050 with nothing playing.  A
# 44100 Hz sound is written into that, timed (/dev/ticks, ms) from its
# `rate` command to the close of /dev/audio: mixed in, resampled, the
# output not started again.  Then four more, each when the output has
# been idle for its idle time (2 s) and ramps down (MQS: 100 ms and two
# blocks at 0 V) or is off: they must not wait for the ramp either (the
# sink turns round: "turns" of /dev/model/audio).  Last, the same sound with a plain `rate 44100` into
# the paused 22050 Hz output: that one waits for the ramp and starts the
# output at its own rate, as before.  Every timed step is on one line (the
# guest's time).
sh 'def tk(): { return int(open("/dev/ticks").read()) }'
sh 'def snd(r): { a = tk() ; f = open("/dev/audioctl", "w") ; f.write(r) ; f.close() ; f = open("/dev/audio", "w") ; f.write("abcd" * 4000) ; f.close() ; return tk() - a }'
sh 'play -q "/sd/music/A long tone.wav" &; sleep 0.5 ; echo pause > /dev/audioctl ; echo mixw-before ; cat /dev/audioctl ; a = snd("rate 44100 mix") ; echo mixw-running $a ; sleep 0.3 ; echo mixw-after ; cat /dev/audioctl'
# The sounds at the ramp down are written when the sink is where they are
# meant to hit it (the model's "out", polled every 2 ms of the guest's
# time): as its ramp down begins, half way down it (50 ms into the 104 ms),
# while it holds 0 V, and once it is off.  Until 2026-12-16 they came 2.08
# to 2.33 s after the one before, by the system's clock, while the idle
# time and the ramp go by the sound's: on a busy PC the sound's clock falls
# behind the system's (kitsys.sh, -icount) and every one of the seven
# missed the ramp ("turns 0", 1 of 7 loaded runs).  A 50 ms sleep can only
# be shorter by the sound's clock, so it stays inside the ramp.
sh 'def wout(lo, hi): { for i in range(2000): { o = int(open("/dev/model/audio").read().split()[-1]) ; if o >= lo and o <= hi: { return o } ; sleep 0.002 } ; return -1 }'
sh 'tb = open("/dev/model/audio").read().split()[-3] ; a1 = snd("rate 44100 mix") ; p1 = wout(3, 3) ; b1 = snd("rate 44100 mix") ; p2 = wout(3, 3) ; sleep 0.05 ; b2 = snd("rate 44100 mix") ; p3 = wout(4, 5) ; b3 = snd("rate 44100 mix") ; p4 = wout(0, 0) ; b4 = snd("rate 44100 mix") ; echo mixw-down $tb $a1 $p1 $b1 $p2 $b2 $p3 $b3 $p4 $b4 ; cat /dev/model/audio'
sh 'echo resume > /dev/audioctl ; sleep 0.3 ; echo pause > /dev/audioctl ; echo mixw-plain-before ; cat /dev/audioctl ; a = snd("rate 44100") ; echo mixw-plain $a ; sleep 0.3 ; echo mixw-plain-after ; cat /dev/audioctl'
sh 'for l in $(grep "^stream " /dev/audioctl) { spid = l.split()[3] } ; echo kill > /proc/$spid/ctl ; echo flush > /dev/audioctl ; echo resume > /dev/audioctl ; sleep 3 ; echo mixw-end ; cat /dev/audioctl'

bg 'flick -d 0 -o 0 -m 400 &'; flickpid=$BGPID    # the screen stays on here (its timeouts: the end of this file); a sleep-timer minute of 0.4 s
sh 'sleep 1'
frame home
pix home
sh 'sleep 1'
pix idle-1s                             # one second: the clock in the bar
# an edge swipe, photographed half way: the pill follows the finger
touch_ down 4 240
touch_ move 30 240
sh 'echo measure pill-a; cat /dev/draw/ctl; echo move 64 244 > /dev/model/touch; echo measure pill-b; cat /dev/draw/ctl'
frame pill
touch_ up
frame notifications
pix notifications
touch_ swipe 316 240 100 240            # leftwards: back home
frame home2
touch_ swipe 316 240 100 240            # from the right edge: open apps (none yet)
frame apps-empty
key f1                                  # F1: home
pix f1-home
touch_ tap 54 68                        # Terminal
sh 'sleep 2'
frame terminal
pix terminal
typ 'echo flick-ok\r'
sh 'sleep 1'
frame terminal-echo
pix terminal-echo
sh 'cat /proc/meminfo'
sh 'ps'
sh 'cat /proc/blocks'
touch_ swipe 160 476 160 200            # a full swipe up from the bottom: home, the terminal runs on
frame home-running
touch_ tap 160 68                       # System
sh 'sleep 1'
twosec system                           # its numbers are read again every second (frames system, system-2)
touch_ swipe 160 476 160 200            # home (a full swipe up)
touch_ tap 266 68                       # Clock: three apps open
sh 'sleep 1'
pix before-switcher
touch_ swipe 316 240 100 240            # open apps: the cards, Clock in the middle
pix switcher
frame apps-3
# scrolling: the cards follow the finger, photographed half way
touch_ down 220 240
touch_ move 180 240
# one step measured inside one command line: the counters just before and
# just after (the move is 30 ms)
# (and 0.3 s of guest time before the second reading, so the step's commit
# is over: since 2026-12-11 the panel's bytes go through the LPSPI model,
# and the reading once fell into the middle of the drawing: 56320 pixels
# in 0 commits)
# The step begins 0.3 s after a second of the system's clock began (the
# guest sleeps until then: /dev/ticks) and is over 0.4 s later.  flick
# redraws what a new second changes when it next wakes, by an input or
# after 250 ms at most; a step that began before it had came out in ONE
# commit with the second's changes in it, 130336 pixels for the step's
# 122880, more than the 128000 allowed (1 of 24 runs; 4 of 200 steps begun
# at any time).  Begun here, the second's commit is over and the next is
# 0.3 s away.
sh 't = int(open("/dev/ticks").read()) ; w = 1300 - t % 1000 ; s = str(w // 1000) + "." + str(1000 + w % 1000)[1:] ; sleep $s ; echo measure step-a; cat /dev/draw/ctl; echo move 140 240 > /dev/model/touch; sleep 0.3; echo measure step-b; cat /dev/draw/ctl'
frame apps-scroll
touch_ up                               # they come to rest: System in the middle
pix scroll-snap
frame apps-snap
touch_ swipe 160 240 160 60             # System flicked up: closed
frame apps-2
touch_ tap 160 240                      # the card in the middle (Terminal): to the front
frame terminal-again
# The on-screen keyboard (lib/flick/osk.ad).  Typing on the CardKB above hid
# it; the keyboard key in the status bar brings it back.  Keys are tapped
# where flick draws them (osk_init): rows at y 303 341 379 417 455.
olayer=0                                # the layer flick shows (0 letters, 1 123, 2 #+=)
ocaps=0
L1='1234567890|><&;$~"'"'"'()*?!=_'
L2='[]{}#@%^+\`,:<>|&;$()'"'"'"~!?'
oslot() {                               # tap character key N (0..25: rows 1, 2, 3)
    local s=$1
    if [ $s -lt 10 ]; then touch_ tap $((s * 32 + 16)) 341
    elif [ $s -lt 19 ]; then touch_ tap $((32 + (s - 10) * 32)) 379
    else touch_ tap $((64 + (s - 19) * 32)) 417; fi
}
okey() {                                # tap a named key
    case $1 in
        esc) touch_ tap 20 303 ;; tab) touch_ tap 60 303 ;; ctrl) touch_ tap 100 303 ;;
        left) touch_ tap 140 303 ;; down) touch_ tap 180 303 ;; up) touch_ tap 220 303 ;;
        right) touch_ tap 260 303 ;; hide) touch_ tap 300 303 ;;
        shift) touch_ tap 24 417 ;; bksp) touch_ tap 296 417 ;;
        layer) touch_ tap 22 455 ;; minus) touch_ tap 60 455 ;; space) touch_ tap 134 455 ;;
        dot) touch_ tap 208 455 ;; slash) touch_ tap 240 455 ;; enter) touch_ tap 288 455 ;;
    esac
}
olay() {                                # bring layer $1 up, as a person would
    while [ $olayer -ne $1 ]; do
        if [ $1 -eq 0 ] || [ $olayer -eq 0 ]; then okey layer; [ $olayer -eq 0 ] && olayer=1 || olayer=0
        else okey shift; olayer=$((3 - olayer)); fi
    done
}
otype() {                               # type TEXT on the keyboard
    local t="$1" i c k pre
    for ((i = 0; i < ${#t}; i++)); do
        c="${t:i:1}"
        case "$c" in
            ' ') okey space ;; -) okey minus ;; .) okey dot ;; /) okey slash ;;
            [[:lower:]]) olay 0; pre="${L0%%"$c"*}"; oslot ${#pre} ;;
            [[:upper:]]) olay 0; [ $ocaps -eq 1 ] || okey shift
                   k="$(printf '%s' "$c" | tr A-Z a-z)"; pre="${L0%%"$k"*}"; oslot ${#pre} ;;
            *) if [[ "$L1" == *"$c"* ]]; then olay 1; pre="${L1%%"$c"*}"
               else olay 2; pre="${L2%%"$c"*}"; fi
               oslot ${#pre} ;;
        esac
    done
}
L0=qwertyuiopasdfghjklzxcvbnm
touch_ tap 216 8                        # the keyboard key in the status bar
sh 'sleep 1'
frame keyboard
pix osk-0
touch_ down 80 341                      # 'e' held: pressed, and its balloon
sh 'sleep 1'
pix osk-down
frame keyboard-press
touch_ up                               # lifted: 'e' typed, echoed
sh 'sleep 1'
pix osk-up
okey bksp
otype 'echo hi'
okey enter
sh 'sleep 1'
frame keyboard-echo
otype 'echo '
pix osk-preshift
okey shift                              # shift: the next letter a capital
sh 'sleep 1'
pix osk-shift
frame keyboard-shift
oslot 15                                # H
otype 'i;'
frame keyboard-123
otype 'echo a_b=x'
okey bksp                               # the x erased
# caps lock: shift twice within 0.4 s (one command line, the taps are 0.1 s)
olay 0
sh 'echo tap 24 417 > /dev/model/touch; echo tap 24 417 > /dev/model/touch'
ocaps=1
otype 'OK'
okey shift                              # caps lock off
ocaps=0
okey enter
otype 'echo bad'
okey ctrl                               # Ctrl + c: the line is dropped
otype 'c'
okey up                                 # the arrow: the last command again
okey enter
sh 'sleep 1'
frame keyboard-ctrl
otype "echo '|><&;\$~/\\-_=\"\`*?[]{}()#!@%^+"
frame keyboard-sym2                     # the last of them is on the #+= layer
otype "'"
okey enter
otype 'echo "it'"'"'s"'
okey enter
sh 'sleep 1'
frame keyboard-sym
okey hide                               # the keyboard's own key: hidden
sh 'sleep 1'
frame keyboard-hidden
touch_ swipe 160 476 160 400            # a short swipe up from the bottom (as in Flick): the keyboard
frame keyboard-swipe-up
touch_ swipe 160 300 160 420            # swiped down on the keyboard: hidden again
frame keyboard-swipe-down
# a line longer than the terminal's 53 columns (David, 2026-12-11: it was
# painted again on a new row for every key after the wrap): the shell's line
# editor wraps it itself, at $COLUMNS, which the terminal gives it
typ 'echo long-abcdefghijABCDEFGHIJabcdefghijABCDEFGHIJabcdefghijABCDEFGHIJ'
frame terminal-long
typ '\r'
sh 'sleep 1'
frame terminal-long-run
touch_ swipe 160 2 160 200              # down from the top: the terminal is closed
frame closed
pix closed
key f3                                  # F3: open apps: only Clock
frame apps-1
key esc right enter                     # Esc: home; right: System selected; Enter: open
sh 'sleep 1'
frame keys-system
key f4                                  # F4: close it
touch_ tap 54 172                       # Calculator
typ '12*34='
frame calc
touch_ tap 46 166                       # C
touch_ tap 46 234                       # 7
touch_ tap 274 370                      # +
touch_ tap 122 302                      # 5
touch_ tap 236 438                      # =
frame calc-tap
key f4
touch_ tap 266 68                       # Clock (open since before: to the front)
sh 'sleep 1'
# the clock goes on by itself, Music not opened yet (frames clock, clock-2).
# From 2026-12-02 to 2026-12-14 it stood still until Music posted a note.
twosec clock
key f2                                  # F2: notifications
frame notifications-2
key f1
# ---- the Music app (lib/flick/music.ad): files from /sd/music -------------
sh 'echo vol 60 > /dev/audioctl'
touch_ tap 160 172                      # Music
sh 'sleep 1'
frame music
touch_ swipe 316 240 100 240            # open apps: Music's card (its 32-, 16-pixel icons and text, scaled)
frame apps-music
# from the left edge, in the open apps: a short swipe goes back where it came
# from (Music), a far one (160 pixels or more) home (David, 2026-12-11)
touch_ swipe 4 240 100 240
frame apps-left-short
touch_ swipe 316 240 100 240            # open apps again
touch_ down 4 240
touch_ move 100 240
touch_ move 180 240
frame apps-left-pill
touch_ up
frame apps-left-far
touch_ tap 160 172                      # Music's tile: back to it
# the first file, "A long tone" (8 s), tapped; home (a full swipe up): the
# sound goes on; notifications: now playing, on top; its pause button.  One
# line, the guest's time between the steps its own (4.2 s in all): as ten
# commands the PC's turnarounds came between them, and with them up to
# 0.4 s late (KITSYS_LAG=400, 2026-12-17) the file ran out before the pause
# in 3 of 4 runs: Music went on to "Ab tone" by itself, was paused there,
# and "next" then played adpcm ("next: Ab tone playing" failed, and the
# notification's chime over it)
sh "echo tap 160 334 > /dev/model/touch; sleep $SETTLE; sleep 2; echo frame music-playing > /dev/model/panel; echo music-1; cat /dev/audioctl; echo swipe 160 476 160 200 > /dev/model/touch; sleep $SETTLE; sleep 1; echo frame music-home > /dev/model/panel; echo music-2; cat /dev/audioctl; echo swipe 4 240 200 240 > /dev/model/touch; sleep $SETTLE; echo frame music-notification > /dev/model/panel; echo tap 248 59 > /dev/model/touch; sleep $SETTLE; sleep 1; echo frame music-paused > /dev/model/panel; echo music-3; cat /dev/audioctl"
# play again, back home, Music to the front, volume down, next: one line,
# so that the guest's time between them is its own (SETTLE each), not the
# host's typing: "A long tone" (8 s) has under 3 s left, and on a loaded
# host five round trips took longer, it ended and Music went on by itself
# (2026-12-13: "Ab tone playing" failed with adpcm playing)
sh "echo tap 248 59 > /dev/model/touch; sleep $SETTLE; echo swipe 316 240 100 240 > /dev/model/touch; sleep $SETTLE; echo tap 160 172 > /dev/model/touch; sleep $SETTLE; echo tap 42 290 > /dev/model/touch; sleep $SETTLE; echo music-4; cat /dev/audioctl; echo tap 246 228 > /dev/model/touch; sleep 1; echo frame music-next > /dev/model/panel"
sh 'echo music-5; cat /dev/audioctl'
# a notification from another program (/mnt/plumb/notify): posted, with its
# sound mixed over the music, "Ab tone" (tests/imxrt/audio_check.py, part
# notify).  The capture is started 0.3 s of the guest's time before the
# note is posted, on the same line: the check wants the capture's first
# 64 ms without the chime ("none before"), and with the two on two lines
# the time between them was the host's typing: 224 to 288 ms as a rule,
# 64 and 96 ms seen, and once (1 of 6 runs side by side, 2026-12-14) so
# little that the chime began in the first 64 ms.
sh 'echo capture on > /dev/model/audio; sleep 0.3; echo notify Backup done > /mnt/plumb/send ; sleep 1'
seg notify
# next again: adpcm (1 s); 5 s later adpcm has ended, bad-24bit was
# skipped, and the rest play on (high-96k, low-8bit, sine-marker: 5.9 s)
# Music is closed on the same line, once the last file, sine-marker, plays
# (asked every 0.1 s of the guest's time, 3 s at most), so that the file
# that played last is the same in every run.  (It was meant to decide
# which row the tap for books-6 below found; it did not decide it alone,
# and books-6 now chooses its file with the keys.)
tapsh 246 228 "sleep 5; echo music-6; cat /dev/audioctl; for i in range(30): { if \"title sine-marker\" in open(\"/dev/audioctl\").read(): { break } ; sleep 0.1 } ; echo swipe 160 2 160 200 > /dev/model/touch; sleep $SETTLE"
sh 'sleep 1'
sh 'echo music-7; cat /dev/audioctl'
key f2
frame music-notes
key f1
# ---- the Audiobooks app (lib/flick/books.ad): books in /sd/books ------------
# (player buttons, screen coordinates: play 160 288, -30 s 96 288, +30 s
# 224 288, previous / next chapter 38 / 282 288, -10 s 52 359, sleep 160
# 359, +10 s 268 359, chapters 86 401, speed 234 401)
touch_ tap 266 172                      # Audiobooks
sh 'sleep 1'
frame books
touch_ tap 160 203                      # "Short Stories": a folder, three chapters
sh 'sleep 1'
frame books-player
touch_ tap 160 288                      # play
sh 'sleep 2'
sh 'echo books-1; cat /dev/audioctl'
frame books-playing
touch_ tap 224 288                      # +30 s: past 0:30 of chapter 1 (0:40)
sh 'sleep 1'
sh 'echo books-2; cat /dev/audioctl'
touch_ tap 224 288                      # +30 s again: into chapter 2
sh 'sleep 1'
frame books-skip
sh 'echo books-3; cat /dev/audioctl; cat /sd/books/RESUME0.TXT; cat /sd/books/RESUME1.TXT'
touch_ tap 52 359                       # -10 s
sh 'sleep 1'
frame books-back10
touch_ tap 86 401                       # the chapter list
sh 'sleep 1'
frame books-chapters
touch_ tap 160 178                      # "10 End"
sh 'sleep 1'
sh 'echo books-4; cat /dev/audioctl'
touch_ tap 160 359                      # the sleep timer: 15 minutes (of 0.4 s: 6 s)
sh 'sleep 1'
frame books-sleep
sh 'sleep 7'
sh 'echo books-5; cat /dev/audioctl'
key f2
frame books-notes
key f1
# Music takes the sound: the book pauses at its place; the book again: Music pauses
touch_ tap 266 172                      # Audiobooks: play
touch_ tap 160 288
sh 'sleep 1'
touch_ swipe 160 476 160 200            # home
touch_ tap 160 172                      # Music
# Music's file chosen with the keys and the device read on one line, as
# soon as its title is no longer the book's ("10 End": /dev/audioctl's own
# title line is the stream that has the sound; sine-marker, or the file
# after it should the book take longer than its 1.1 s to give the sound
# up), looked at every 0.1 s of the guest's time
# for 3 s.  Up ten times (the first row, from wherever the selection was),
# down six: sine-marker (44100 Hz, 1.1 s), Enter.  Until 2026-12-16 this
# was a tap at (160, 334), the list's first row in view, and which file
# that was depended on where the list stood when Music was opened again:
# its scroll is kept from before and the chosen row (the file that played
# last) brought into view by as little as it takes (lib/flick/scroll.ad
# sl_show), so the row under the finger came from the list's history:
# sine-marker in most runs, bad-24bit in one gate (refused; high-96k and
# low-8bit after it, never 44100: "off" when read), low-8bit in another
# (2026-12-16, both).  And the reading waited for the output to run at
# 44100 Hz, which it does from Music's first block while the book's stream,
# not yet paused by Audiobooks, still plays (resampled) and is the title:
# "10 End, playing" (gate2, 2026-12-16, the first run with the keys).
sh 'echo key up up up up up up up up up up down down down down down down enter > /dev/model/cardkb ; for i in range(30): { sleep 0.1 ; t = open("/dev/audioctl").read() ; if "state playing" in t and "\ntitle 10 End\n" not in t: { break } } ; echo books-6; cat /dev/audioctl'
touch_ swipe 160 476 160 200            # home
touch_ tap 266 172                      # Audiobooks (open: to the front)
frame books-yielded
touch_ tap 160 288                      # play
sh 'sleep 1'
sh 'echo books-7; cat /dev/audioctl'
frame books-resumed
touch_ swipe 4 240 200 240              # notifications: the book's card
frame books-notification
touch_ tap 248 59                       # pause, from the card
sh 'sleep 1'
sh 'echo books-8; cat /dev/audioctl; cat /sd/books/RESUME0.TXT; cat /sd/books/RESUME1.TXT'
touch_ swipe 316 240 100 240            # back
# flick ended and started again (as after a power cut): the places are kept.
# Killed from outside, its play process lives on (paused, waiting to
# write): ended too, as a power cut would
sh "kill $flickpid"
sh 'ps'
for p in $(tr -d '\r' < $B/shell.out | awk '/PID  PPID/{n=0; delete l} {l[n++]=$0} END{for(i=0;i<n;i++) print l[i]}' | awk '$NF=="play"{print $1}'); do sh "kill $p"; done
sh 'sleep 1'
key enter
bg 'flick -d 0 -o 0 -m 400 &'; flickpid=$BGPID
sh 'sleep 1'
touch_ tap 266 172                      # Audiobooks: the library, with the places
sh 'sleep 1'
frame books-relaunch
touch_ tap 160 203                      # "Short Stories": where it was
sh 'sleep 1'
frame books-resume
touch_ tap 160 288                      # play, from there
sh 'sleep 2'
sh 'echo books-9; cat /dev/audioctl'
frame books-resume-playing
touch_ swipe 160 2 160 200              # close it: stopped, the place kept
sh 'sleep 1'
sh 'echo books-10; cat /dev/audioctl'
# ---- Files and the editor (tests/imxrt/kitsys_files.sh) --------------------
. tests/imxrt/kitsys_files.sh
# the plumber from the PC's shell (drivers/plumb.ad): a line for the port
# run, which flick reads: it opens its terminal and types the line there
# (the taps above went the same way: Files sends what is tapped to the port
# the rules name).  The line asks the terminal's shell for its window
# (/dev/wctl: flick said its 53 columns and the rows it shows for that
# shell's namespace group), into a file on the card, by a program with a
# redirection (`cat F > /sd/G` was refused for the card until 2026-12-08,
# fs/hvfs.ad vfs_openchan; seen here first).  The probe reads the port
# itself: empty when flick took the message.
sh "plumb -p run 'cat /dev/wctl > /sd/wctl.txt'; echo plumb-kit \$status; sleep 3; echo plumb-taken x\$(cat /mnt/plumb/run)x; echo plumb-term-size \$(cat /sd/wctl.txt); rm /sd/wctl.txt"
sh 'echo plumb-wctl $(cat /dev/wctl)'
# a shell inside a shell (handbook 8.6a), on the Teensy's image: in flick's
# terminal (the lines go there through the plumber, as above; the terminal's
# shell is a session's first, SHLVL 1), and at this console.  The nested
# shell answers the line typed behind `hamsh` without a wait; `exit N` gives
# the status.
sh "plumb -p run 'hamsh'; sleep 3; plumb -p run 'echo \$SHLVL > /sd/tsub.txt'; sleep 3; plumb -p run 'exit 6'; sleep 3"
sh "plumb -p run 'echo \$status \$SHLVL > /sd/tback.txt'; sleep 3; echo term-sub x\$(cat /sd/tsub.txt)x term-back x\$(cat /sd/tback.txt)x; rm /sd/tsub.txt /sd/tback.txt"
say $'hamsh\r'
sh 'echo "kit-sub-$SHLVL-"'
say $'exit 5\r'
sh 'echo "kit-back-$status-$SHLVL-"'
touch_ swipe 160 2 160 200              # the terminal closed: home
sh 'cat /dev/draw/scene | wc'
sh 'cat /proc/meminfo'
sh 'ps'
# flick ended from outside (as a crash would end it): the next key gives the
# screen back to the console, landscape, redrawn
sh "kill $flickpid"
sh 'sleep 1'
key enter
sh 'cat /dev/draw/ctl'
frame console-back

# The screen's power (docs/power.md): flick with a 2 s dim and a 6 s off
# timeout.  On, dimmed, off (the panel's controller asleep, the touch panel
# in monitor mode, the keyboard polled slower), then a tap on the Terminal
# tile wakes it and does nothing else; the next tap opens the terminal.
bg 'flick -d 2 -o 6 &'; flickpid2=$BGPID
# (each step and its reading on one line, timed by the guest: as separate
# commands the PC's turnarounds came between, and with them up to 0.4 s
# late, KITSYS_LAG=400, 2026-12-17, the woken screen had dimmed again, its
# 2 s gone, before it was read)
sh 'sleep 1; echo pw-on; cat /dev/draw/ctl; sleep 3; echo pw-dim; cat /dev/draw/ctl; cat /dev/model/panel; sleep 4; echo pw-off; cat /dev/draw/ctl; cat /dev/model/panel; cat /dev/touchctl'
# the Terminal tile, while the screen is off: held 200 ms (the driver polls
# every 100 ms while the screen is off; the model's `tap` is held only 60 ms,
# which a poll could miss)
sh "echo down 54 68 > /dev/model/touch; sleep $SETTLE; echo wait 200 > /dev/model/touch; sleep $SETTLE; echo up > /dev/model/touch; sleep $SETTLE; sleep 1; echo pw-woken; cat /dev/draw/ctl; cat /dev/model/panel; cat /dev/touchctl"
# pixel data as plain bytes ("wide off"): the same picture, by the slower way
sh 'echo wide off > /dev/screen/ctl; sleep 1; echo wide-off; cat /dev/screen/ctl; echo wide on > /dev/screen/ctl'
frame wake-home
touch_ tap 54 68                        # now it opens
sh 'sleep 2'
frame wake-terminal
sh "kill $flickpid2"
sh 'sleep 1'
key enter
sh 'echo pw-end; cat /dev/draw/ctl'

# ---- every app open, and two terminals: the open apps (David on the board,
# 2026-12-12: "I opened up each app and tried to get to the app switcher
# card view, and it never loaded properly").  With eight cards the list was
# more than the 256 ops /dev/draw takes and was refused whole: the screen
# stayed as the entry animation left it.  Now each card's preview is drawn
# only where the card is seen, and a list that still does not fit is built
# again with fewer previews (user/progs/flick.ad render).  The Terminal's
# tile with a terminal open starts another ("Terminal 2", its own hamsh).
# Then a card lifted with the finger (it follows, smaller and darker; past
# 80 pixels the hint says it will close), let go: it flies off and the row
# closes up; lifted short of that it springs back; and all closed by flicks.
# (-r 5: its first five screens get a line /dev/draw refuses; flick says
# so on the console once and shows the reason instead, 2026-12-12: a refused
# screen was silent, which is how the open apps' bug stayed hidden)
# (the shell sleeps a second of the guest's time on the same line: flick
# writes its line about the refused screen meanwhile, and the shell echoes
# nothing while it sleeps.  With the sleep on a line of its own flick's line
# could come while the shell echoed the host's typing of the next command,
# after a carriage return and inside an escape sequence of the line editor
# ("...^M^[[flick: /dev/draw refused..."): kitsys.sh's reading of the output
# then leaves "lick: /dev/draw ..." and the check finds no such line, 1 of 6
# runs side by side, 2026-12-14)
bg 'flick -d 0 -o 0 -r 5 &; sleep 1'; flickpid4=$BGPID
sh 'sleep 1'
frame all-refused
sh 'sleep 6'
frame all-home
for t in "54 68" "160 68" "266 68" "54 172" "160 172" "266 172" "54 276" "160 276" "54 68"; do
    touch_ tap $t                       # Terminal, System, Clock, Calculator, Music, Audiobooks, Files, Editor, Terminal again
    sh 'sleep 1'
    touch_ swipe 160 476 160 200        # home
done
touch_ swipe 316 240 100 240            # open apps: Terminal 2 in the middle
touch_ tap 160 240                      # to it
typ 'echo two-ok\r'
sh 'sleep 1'
frame all-term2
touch_ swipe 316 240 100 240            # open apps
sh 'sleep 1'
frame all-0
for k in 1 2 3 4 5 6 7 8; do
    touch_ swipe 220 240 130 240        # one card on
    frame all-$k
done
# Swiping through the cards (David on the board, 2026-12-13: "you have to
# swipe way too much ... a tiny swipe should switch between the card views,
# potentially with velocity"): 20 pixels move one card, a slow 60 one, a
# fast 60 (three steps 15 ms apart) several, by the speed at the lift (the
# touch events' own times); a tap still opens a card, the edge swipe from
# the left still goes back, and a fast long fling stops at the end of the row.
touch_ swipe 200 240 220 240 2 30       # 20 pixels to the right: one card back (System)
frame fl-step
touch_ swipe 140 240 200 240 6 100      # 60 pixels slowly (100 pixels a second): one more (Clock)
frame fl-slow
sh 'echo measure fling-a; cat /dev/draw/ctl; echo swipe 100 240 160 240 3 15 > /dev/model/touch; sleep 1; echo measure fling-b; cat /dev/draw/ctl'
frame fl-fast                           # 60 pixels in 45 ms: two or three cards back (1000 or 1500 pixels a second, by where the driver's polls fall in it)
touch_ tap 160 240                      # the card in the middle: opened
sh 'sleep 1'
frame fl-tap
touch_ swipe 316 240 100 240            # open apps: it is in the middle, the most recent
touch_ swipe 4 240 100 240              # from the left edge, short: back to it
frame fl-back
touch_ swipe 316 240 100 240            # open apps again
touch_ swipe 260 240 60 240 4 10        # 200 pixels in 40 ms to the left: to the end of the row (Terminal)
frame fl-end
touch_ down 160 300                     # the last card (Terminal) lifted
touch_ move 160 280
# (the step begins 0.3 s into a second and is over 0.5 s later, as the scroll
# step above: with System and Clock among the cards a new second changes
# their cards as well as the bar, and a move drawn in one commit with that
# was 113243 pixels for the step's 99176, the move before it 151040)
sh 't = int(open("/dev/ticks").read()) ; w = 1300 - t % 1000 ; s = str(w // 1000) + "." + str(1000 + w % 1000)[1:] ; sleep $s ; echo measure lift-a; cat /dev/draw/ctl; echo move 160 260 > /dev/model/touch; sleep 0.5; echo measure lift-b; cat /dev/draw/ctl'
frame all-lift40
touch_ move 160 160
frame all-lift140
sh 'echo measure close-a; cat /dev/draw/ctl; echo up > /dev/model/touch; sleep 2; echo measure close-b; cat /dev/draw/ctl'
frame all-closed
touch_ down 160 300                     # System lifted 30 pixels and let go: back
touch_ move 160 285
touch_ move 160 270
frame all-short
touch_ up
frame all-sprung
for k in 1 2 3 4 5 6 7 8; do
    touch_ swipe 160 240 160 60         # the middle card flicked up: closed
done
frame all-none
key f2
frame all-notes
key f1
for k in 1 2 3 4 5 6 7; do
    touch_ tap 54 68                    # terminals 1 to 6, and one more: refused
    sh 'sleep 1'
    touch_ swipe 160 476 160 200
done
# six (three until 2026-12-14: the pipes' rings are in the kernel's pool in
# PSRAM, mm/slab.ad, and a terminal keeps none of flick's descriptors);
# typed at the sixth, its shell answers through its own pipes
touch_ swipe 316 240 100 240            # open apps: Terminal 6 in the middle
touch_ tap 160 240                      # to it
typ 'echo six-ok\r'
sh 'sleep 1'
frame all-term6
touch_ swipe 160 476 160 200            # home
sh 'echo six-terms; cat /proc/meminfo; cat /proc/kheap; ps; echo six-end'
key f2
frame all-cap
key f1
sh "kill $flickpid4"
sh 'sleep 1'
key enter
sh 'sleep 1'
sh 'echo after-terms; ps'

# Audiobooks with the screen off: the next chapter starts by itself
bg 'flick -d 1 -o 2 &'; flickpid3=$BGPID
sh 'sleep 1'
touch_ tap 266 172                      # Audiobooks
touch_ tap 160 203                      # "Short Stories"
touch_ tap 86 401                       # the chapter list
touch_ tap 160 98                       # chapter 1: plays from its start
touch_ tap 224 288                      # +30 s
sh 'sleep 4'
sh 'echo bk-dark-1; cat /dev/draw/ctl; cat /dev/audioctl'
# chapter 1 has 10 s left; waited for by the sound's clock, asked in the
# guest every 0.1 s (30 s at most): a fixed 9 s of the system's clock was
# too little when the sound's clock falls behind on a busy host (kitsys.sh;
# KITSYS_LATENESS=40:30, 2026-12-17: 4 of 4 runs, 5.7 s of sound in those
# 9 s)
sh 'for i in range(300): { if "title 2 Middle" in open("/dev/audioctl").read(): { break } ; sleep 0.1 } ; echo bk-dark-2; cat /dev/draw/ctl; cat /dev/audioctl'
sh "kill $flickpid3"
sh 'sleep 1'
key enter
# ---- threads in a process and 9P with many requests at once (docs/handbook.md,
# sections 6 and 10): the same programs as make test's shell session
# (from the card, after /bin: kitsys.sh puts them in /sd/mp3/tbin); before the
# background play below, whose decoding would take the guest's time; and
# without the books' play that flick's kill above left playing (its audio
# buffers are kernel heap, which three threads' kernel stacks need)
sh 'ps'
for p in $(tr -d '\r' < $B/shell.out | awk '/PID  PPID/{n=0; delete l} {l[n++]=$0} END{for(i=0;i<n;i++) print l[i]}' | awk '$NF=="play"{print $1}'); do sh "kill $p"; done
sh 'sleep 1'
sh 'cat /proc/meminfo'
sh 'bind -a /sd/mp3/tbin /bin'
# the kernel's clock in microseconds (system call 531), directly and from
# Python around a 50 ms sleep (tests/imxrt/kitsys.sh checks both lines)
sh 'ptest ticks'
sh 'grep display /proc/tasks'          # its priority (kitsys.sh)
sh "echo 'import time' > /tmp/tk.py ; echo 'a = time.ticks_us()' >> /tmp/tk.py ; echo 'time.sleep_ms(50)' >> /tmp/tk.py ; echo 'd = time.ticks_diff(time.ticks_us(), a)' >> /tmp/tk.py ; echo 'print(\"slept\", 45000 <= d <= 90000)' >> /tmp/tk.py ; hamsh /tmp/tk.py"
sh 'thrtest'
sh 'p9test 1 2'                        # two reads waiting beside a third request, two servers,
                                        # as on the Feather: every thread and exportfs is a kernel
                                        # stack from the Teensy's kernel heap (6 KB each since
                                        # 2026-12-04; with 16 KB a second reader's thread and a
                                        # second exportfs did not fit here)
# where play's memory is: PSRAM (EXTMEM_play, boards/teensy41/board.mk).
# Last, so that its job number does not stand where the flick pids above
# are read from
sh 'play "/sd/music/A long tone.wav" &'     # 8 s: still playing at the next line
sh 'cat /proc/blocks'
sh 'sleep 9'

# the deepest kernel stack any thread and any ended process used in all of
# the above (display, touch, sound, the card, 9P, threads): what
# KSTACK_DEFAULT and KSTACK_THREAD are chosen from (boards/teensy41/config.ad)
sh 'cat /proc/stacks'

# the kernel heap over the whole session (kitsys.sh: its headroom as numbers)
sh 'echo heap-at-the-end ; cat /proc/meminfo'

# ---- runlevels: flick as the service of level 5 (docs/services.md, 2026-12-11) ----
# Last, after every count above was taken.  The boot shell entered level 3
# (no /etc/runlevel); init 5 starts flick (the shell's built-in definition),
# init 3 stops it and the panel is the console's again, a killed flick comes
# back by itself, and with `echo 5 > /etc/runlevel` the next boot shell
# starts it without being asked.  The supervisor looks at its services when
# the shell is at its prompt: the waits are lines of their own.
sh 'echo rl5-start ; runlevel ; svc status flick'
sh 'init 5'
sh 'sleep 2'
sh 'echo rl5-on ; runlevel ; svc status flick ; cat /dev/draw/ctl'
frame rl5-home
sh 'init 3'
sh 'sleep 1'
sh 'echo rl5-off ; svc status flick ; cat /dev/draw/ctl ; grep -c hamsh /dev/screen/text'
frame rl5-console
sh 'init 5'
sh 'sleep 2'
sh 's = open("/proc/svc/flick").read() ; fp = s.split("pid=")[1].split(" ")[0] ; echo rl5-kill ; kill $fp'
sh 'sleep 1'
sh 'echo rl5-killed ; svc status flick ; cat /dev/draw/ctl'
sh 'sleep 3'
sh 'sleep 2'
sh 'echo rl5-back ; svc status flick ; cat /dev/draw/ctl'
frame rl5-again
sh 'init 3'
sh 'sleep 1'
sh 'echo 5 > /etc/runlevel ; echo rl5-file ; cat /etc/runlevel'
say 'exit'; say $'\r'
wait_for "starting another" || bad "init did not start another shell after exit"
wait_for "ed-readline-first" 2 || bad "no second boot shell"
sh 'sleep 2'
sh 'echo rl5-boot ; runlevel ; svc status flick ; cat /dev/draw/ctl'
frame rl5-boot
sh 'rm /etc/runlevel ; init 3'
sh 'sleep 1'
sh 'echo rl5-end ; runlevel ; svc status flick ; cat /dev/draw/ctl'

# ---- the default runlevel kept on the card (docs/services.md, 2026-12-11) ----
# The Teensy has no flash file system: `init default 5` writes
# /sd/etc/runlevel (making /sd/etc), the level now stays, and the next boot
# shell, with no /etc/runlevel, takes 5 from the card and starts flick.
sh 'echo rld-set ; init default ; init default 5 ; init default ; runlevel ; cat /sd/etc/runlevel'
say 'exit'; say $'\r'
wait_for "starting another" 2 || bad "init did not start another shell after the second exit"
wait_for "ed-readline-first" 3 || bad "no third boot shell"
sh 'sleep 2'
sh 'echo rld-boot ; runlevel ; svc status flick ; cat /dev/draw/ctl'
frame rld-boot
# the time in the bar is the zone's time of day (2026-12-12; it was UTC):
# 20:30:10 UTC on 2026-12-12 is 14:30 in US Central
sh "echo 'CST6CDT,M3.2.0,M11.1.0' > /dev/timezone ; echo 1797107410 > /dev/time ; sleep 2"
frame zone-home
# With the clock set the bar shows hours and minutes and changes once a
# minute: what goes on every second must do so without it.  A note's age
# (its "3 s ago" was only drawn again when something else changed the
# screen) and the Clock app's time of day (frames zone-notes, zone-notes-2,
# zone-clock, zone-clock-2)
sh "echo notify Age check > /mnt/plumb/send ; sleep $SETTLE"
key f2
twosec zone-notes
key f1
touch_ tap 266 68                       # Clock
twosec zone-clock
key f4
sh 'init default 3 ; init 3'
sh 'sleep 1'
sh 'echo rld-end ; init default ; runlevel ; svc status flick'
