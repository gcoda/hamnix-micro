# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The session of tests/imxrt/kitpolish.sh (sourced by tests/imxrt/kitsys.sh:
# sh, frame, touch_, key, typ, bad come from it): flick's polish, driven
# through the touch model; tests/imxrt/kitpolish_check.py looks at the
# frames and the transcript.  As in tests/imxrt/kitsys_session.sh, a step
# that is timed is ONE line with its waits slept in the guest, begun at a
# fixed place in a second (/dev/ticks), so the host's load does not move it.
#
# Where things are (portrait): the tiles' rows at y 64, 166, 268, 370
# (columns x 54, 160, 266); Music's play button (160, 228), its list from
# y 320, rows of 40; the Audiobooks' library from y 120, rows of 58, the
# chapter list from y 80, rows of 40, the player's Chapters (86, 401) and
# play (160, 288); the notifications' cards from y 32 (94 under the
# now-playing card), 62 apart, "Clear all" (160, 427); the calculator's keys
# at x 46 + 76 c, y 166 + 68 r; the editor's toolbar buttons at x 168 + 34 i,
# y 34.
pix() { sh "echo measure $1"; sh 'cat /dev/draw/ctl'; }
# to PHASE ms into a second of the system's clock (a guest-side sleep)
phase() { echo "t = int(open(\"/dev/ticks\").read()) ; w = $((1000 + $1)) - t % 1000 ; s = str(w // 1000) + \".\" + str(1000 + w % 1000)[1:] ; sleep \$s"; }
twosec() { sh "$(phase 500) ; echo frame $1 > /dev/model/panel; echo measure $1; cat /dev/draw/ctl; sleep 2; echo frame $1-2 > /dev/model/panel; echo measure $1-2; cat /dev/draw/ctl"; }
etb() { echo $((168 + $1 * 34)); }

# the zone and the clock (20:30:10 UTC on 2026-12-12: 14:30 US Central); a
# library of nine books (eight files and a folder of twelve chapters, each
# the first 1200 bytes of a WAV) in /tmp, bound over the card's /sd/books
# for flick, which is started after it; a long file name; a program that
# fills a terminal with colours (26 runs a row)
sh "echo 'CST6CDT,M3.2.0,M11.1.0' > /dev/timezone ; echo 1797107410 > /dev/time"
sh 'mkdir /tmp/books; mkdir /tmp/books/Twelve; b = open("/sd/music/low-8bit.wav", "rb").read()[:1200]'
sh 'for i in range(8): { f = open("/tmp/books/Book number " + str(i + 1) + ".wav", "wb") ; f.write(b) ; f.close() }'
sh 'for i in range(12): { f = open("/tmp/books/Twelve/" + str(i + 1) + " Part.wav", "wb") ; f.write(b) ; f.close() }'
sh 'bind /tmp/books /sd/books; mkdir /tmp/t; echo hello > /tmp/t/a-very-long-file-name-that-does-not-fit-on-the-screen.txt'
sh "echo 'for r in range(34): print(\"\".join([chr(27) + \"[3\" + str(1 + (i + r) % 6) + \"m\" + \"ab\" for i in range(26)]))' > /tmp/c.py"
sh 'flick -d 0 -o 0 &'
sh 'sleep 2'
frame po-home

# ---- the Clock: the zone's name under the zone's time
touch_ tap 266 64
sh 'sleep 1'
frame po-clock

# ---- the Clock closed
key f4

# ---- Files: a long name ends in "..."; the date is the zone's
touch_ tap 54 268
sh 'sleep 1'
touch_ tap 160 444                      # /tmp (the tenth row)
touch_ tap 160 124                      # books, t, c.py (folders first): t
sh 'sleep 1'
frame po-files-long
touch_ tap 160 84                       # the long-named file: the editor
sh 'sleep 1'
frame po-editor-title
touch_ tap 20 341                       # q typed: unsaved
touch_ tap "$(etb 1)" 34                # Sel: its message whole
frame po-editor-sel
touch_ tap 20 303                       # esc
# another file sent to the editor while this one is unsaved: a message
# longer than the toolbar's place, shown in a strip of its own
sh "plumb -p edit /tmp/c.py; sleep 1"
frame po-editor-strip
touch_ swipe 160 2 160 200              # close: asks
touch_ tap 160 177                      # Discard
touch_ tap 160 268                      # Editor's tile: a new buffer
sh 'sleep 1'
touch_ tap 20 341                       # q
touch_ tap "$(etb 4)" 34                # Save: "Save as", two buttons
sh 'sleep 1'
frame po-editor-saveas
touch_ tap 248 177                      # Cancel
touch_ swipe 160 2 160 200
touch_ tap 160 177                      # Discard
key f1

# ---- a terminal full of colours: 34 rows of 26 runs are 884 ops, /dev/draw
# takes 256.  Every row is there; and with the keyboard up (the terminal
# then has 20 rows) every row and the keyboard
touch_ tap 54 64
sh 'sleep 2'
touch_ tap 216 8                        # the keyboard key in the bar: hidden, 35 rows
sh "plumb -p run 'hamsh /tmp/c.py'; sleep 4"
frame po-term-colours
sh 'echo po-scene-1; cat /dev/draw/scene | wc'
touch_ tap 216 8                        # the keyboard again
sh "plumb -p run 'hamsh /tmp/c.py'; sleep 4"
frame po-term-colours-osk
sh 'echo po-scene-2; cat /dev/draw/scene | wc'
touch_ swipe 160 2 160 200
sh 'echo po-end; ps; cat /proc/meminfo'
