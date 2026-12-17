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
# at x 46 + 76 c, y 166 + 68 r; the editor's toolbar buttons at x 143 + 39 i,
# y 40.
pix() { sh "echo measure $1"; sh 'cat /dev/draw/ctl'; }
# to PHASE ms into a second of the system's clock (a guest-side sleep)
phase() { echo "t = int(open(\"/dev/ticks\").read()) ; w = $((1000 + $1)) - t % 1000 ; s = str(w // 1000) + \".\" + str(1000 + w % 1000)[1:] ; sleep \$s"; }
twosec() { sh "$(phase 500) ; echo frame $1 > /dev/model/panel; echo measure $1; cat /dev/draw/ctl; sleep 2; echo frame $1-2 > /dev/model/panel; echo measure $1-2; cat /dev/draw/ctl"; }
etb() { echo $((143 + $1 * 39)); }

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
# flick --help: the usage on standard output, status 0 (an option it does
# not have: the usage on standard error, status 2)
sh 'flick --help > /tmp/fh ; echo fh-$status ; echo po-help ; cat /tmp/fh ; flick -z 2> /tmp/fh ; echo fz-$status ; echo po-help-z ; cat /tmp/fh ; rm /tmp/fh'
sh 'flick -d 0 -o 0 &'
sh 'sleep 2'
frame po-home

# ---- fast edge swipes as the glass sees them: the finger lands LATE ms
# before the driver's first read (the chip's scan and the 20 ms poll), so a
# fast one is first seen 30-40 px in, past the 24-pixel edge; taken as edge
# swipes by their speed (flick's edge_late).  Each moves 3-4 px every 2 ms
touch_ swipe 4 240 244 240 80 2 20      # 1.5 px/ms from x 4, first seen at x 34: the notifications
frame po-edge-fast-left
touch_ swipe 160 478 160 238 60 2 15    # 2 px/ms up from y 478, first seen at y 448: home
frame po-edge-fast-bottom
touch_ swipe 316 240 76 240 60 2 18     # 2 px/ms from x 316, first seen at x 280: the open apps
frame po-edge-fast-right
key f1
touch_ swipe 60 240 300 240 60 2        # as fast, but from x 60 (past 48): no edge, home stays
frame po-edge-fast-mid

# ---- the Clock: the zone's name under the zone's time
touch_ tap 266 64
sh 'sleep 1'
frame po-clock

# ---- the seconds are drawn at the second (the Clock is in front): no commit
# in the 0.6 s before one (from 0.25 s into a second to 0.85 s), one in the
# 0.3 s around it, three times, each begun at another place in flick's own
# quarter seconds
for k in 1 2 3; do
    sh "$(phase 250) ; echo measure tick$k-a; cat /dev/draw/ctl; sleep 0.6; echo measure tick$k-b; cat /dev/draw/ctl; sleep 0.3; echo measure tick$k-c; cat /dev/draw/ctl"
    sh 'sleep 0.37'
done

# ---- the Clock closed
key f4

# ---- the Calculator: a key pressed shows it; 17 digits fit the display;
# a product that does not fit 64 bits is an error
touch_ tap 54 166
touch_ down 46 234                      # 7 held
frame po-calc-press
touch_ up
frame po-calc-7
typ 'c12345678901234567'
frame po-calc-long
typ '*999999999='
frame po-calc-over
key f4

# ---- Music: eight files in a box of four rows.  A row pressed; dragged 100
# pixels and held; let go at rest: it stays, nothing plays; flung: it runs
# on to the end; the last file tapped; the play button pressed
touch_ tap 160 166
sh 'sleep 1'
frame po-music
touch_ down 160 420                     # the third row held
frame po-music-rowpress
touch_ move 160 400
touch_ move 160 360
touch_ move 160 320
frame po-music-drag
sh 'echo wait 300 > /dev/model/touch; echo up > /dev/model/touch; sleep 1'
frame po-music-rest
touch_ swipe 160 440 160 360 4 20       # 80 pixels in 80 ms: 1000 pixels a second
sh 'sleep 1'
frame po-music-flung
# "Tone mp3", the last, tapped and photographed while it plays (1 s long),
# on one line: in the PC's time between two commands it ran out on a busy
# PC (2026-12-17: "Stopped", 2 of 3 runs with the PC's answers up to 0.4 s
# late, KITSYS_LAG=400)
sh 'echo tap 160 460 > /dev/model/touch; for i in range(150): { if "state playing" in open("/dev/audioctl").read(): { break } ; sleep 0.02 } ; sleep 0.2; echo frame po-music-last > /dev/model/panel'
sh 'sleep 2'                            # (1 s long: it has ended)
touch_ swipe 160 330 160 470 7 40       # dragged back down 140 pixels: the first row at the top again (20 scrolled)
# "A long tone" (8 s) tapped, and half a second later the play/pause button
# held, photographed, lifted: paused, so the now-playing card stays.  One
# line: the file must not run out between the steps on a slow host
sh "echo tap 160 330 > /dev/model/touch; sleep 0.5; echo down 160 228 > /dev/model/touch; sleep 0.3; echo frame po-music-btnpress > /dev/model/panel; echo up > /dev/model/touch; sleep 0.5"
frame po-music-paused
key f1

# ---- the notifications under the now-playing card: six notes, the first
# longer than a line; the sixth is not under "Clear all"; dragged: the
# oldest comes into the box; a note pressed, then dismissed
# (one after the other, no time between them, Music paused on a 22050 Hz
# file: until 2026-12-16 the plumber's port held one message and flick was
# in its chime for 0.5 s here, waiting for the output to stop for the
# chime's rate; a note sent meanwhile was refused, "the port's last message
# was not taken yet", and lost.  The port is a queue now and the chime does
# not wait: every one is sent with status 0 and all six are there)
sh 'for i in range(5): { echo notify Note number $i > /mnt/plumb/send ; echo note-sent $i $status }'
sh 'echo notify This is a rather long notification text that should go on > /mnt/plumb/send; echo note-sent 5 $status; sleep 0.5'
key f2
frame po-notes
touch_ swipe 160 350 160 250 5 60       # dragged up 100 pixels, slowly
sh 'sleep 1'
frame po-notes-scrolled
touch_ down 160 180                     # a note held
frame po-notes-press
touch_ up
frame po-notes-dismissed
# two seconds of the five ages: what /dev/draw's eight damage rectangles send
twosec po-notes-sec
touch_ tap 160 427                      # Clear all
frame po-notes-cleared
# a text with characters of two bytes (UTF-8), longer than a line: broken
# at a word, counted in characters; then dismissed
sh 's = "notify Gr" + chr(252) + chr(223) + "e aus M" + chr(252) + "nchen, und noch viel mehr Text dahinter am Ende" ; f = open("/mnt/plumb/send", "w") ; f.write(s + chr(10)) ; f.close() ; sleep 1'
frame po-notes-utf8
touch_ tap 160 120
key f1

# ---- Audiobooks: nine books in a box of six rows; dragged; the folder of
# twelve chapters opened; its chapter list flung to its end; the last
# chapter tapped; a button pressed
touch_ tap 266 166
sh 'sleep 1'
frame po-books
touch_ swipe 160 400 160 200 8 40       # dragged up 200 pixels: to the end (162)
sh 'sleep 1'
frame po-books-scrolled
touch_ tap 160 440                      # "Twelve", the last
sh 'sleep 1'
frame po-books-twelve
touch_ tap 86 401                       # Chapters
sh 'sleep 1'
frame po-chapters
touch_ swipe 160 400 160 300 4 20       # flung: to the end (80)
sh 'sleep 1'
frame po-chapters-flung
touch_ tap 160 460                      # "12 Part", the last
sh 'sleep 1'
frame po-chapter-12
touch_ down 160 288                     # play/pause held
frame po-books-btnpress
touch_ up
# taps near the left edge whose finger rolls 8 px inwards in the first
# 20 ms (0.4 px/ms: fast enough to be taken for an edge swipe first seen
# late): still taps, as at the edge.  The back key (x 12..48) at x 26: the
# library; "Twelve", its last row, at x 26: back to the book
touch_ swipe 26 48 34 48 1 20
sh 'sleep 1'
frame po-edge-tap-back
touch_ swipe 26 440 34 440 1 20
sh 'sleep 1'
frame po-edge-tap-row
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
touch_ tap "$(etb 1)" 40                # Sel: its message whole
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
touch_ tap "$(etb 4)" 40                # Save: "Save as", two buttons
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
# ---- the bar's battery (home).  The kit has no gauge: no /dev/battery,
# nothing drawn.  The model's gauge appears (/dev/model/battery:
# tests/imxrt/kitsys/devices.ad); flick reads /dev/battery every 5 s
sh 'echo po-nobatt; ls /dev | grep battery; echo po-nobatt-end'
frame po-batt-none
sh 'echo 87 3950 discharging > /dev/model/battery; echo po-batt; cat /dev/battery; sleep 6'
frame po-batt-87
sh 'sleep 1'
pix po-batt-a
sh 'echo 80 3900 discharging > /dev/model/battery; sleep 6'
pix po-batt-b
sh 'echo 15 3600 discharging > /dev/model/battery; sleep 6'
frame po-batt-15
sh 'echo 5 3400 discharging > /dev/model/battery; sleep 6'
frame po-batt-5
sh 'echo 60 4100 charging > /dev/model/battery; sleep 6'
frame po-batt-chg
sh 'echo - 3900 - > /dev/model/battery; echo po-batt-unk; cat /dev/battery; sleep 6'
frame po-batt-unk
sh 'echo none > /dev/model/battery; echo po-batt-gone; cat /dev/battery; sleep 6'
frame po-batt-gone

# ---- a sound file whose name has 75 bytes (2026-12-16): copied onto the
# card, plumbed (Music plays it: its name, cut, on the card), and when it
# has ended Music opened again: it is in the list, the last row.  Until
# then Music kept a path in 64 bytes and left a longer one out of its list
# without a word (and `plumb` said there was no such file: its stat buffer
# of 128 bytes was too small for the name)
key f1
sh 'cp /sd/music/low-8bit.wav "/sd/music/Zz a song whose name goes on and on to seventy-four characters, it does.wav"; echo longname-cp $status; plumb "/sd/music/Zz a song whose name goes on and on to seventy-four characters, it does.wav"; echo longname-plumb $status; sleep 0.4; echo frame po-longname-play > /dev/model/panel'
sh 'sleep 2'                            # (0.6 s long: it has ended)
touch_ swipe 160 2 160 200              # Music closed
key f1
touch_ tap 160 166                      # ... and opened: the list is read again
sh 'sleep 1'
touch_ swipe 160 440 160 300 4 20       # flung to its end
sh 'sleep 1'
frame po-longname-list
touch_ swipe 160 2 160 200
sh 'echo po-end; ps; cat /proc/meminfo'
