# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The session of tests/imxrt/kitlists.sh (sourced by tests/imxrt/kitsys.sh:
# sh, frame, touch_, key come from it): flick's lists with more in them
# than their tables held (2026-12-16, 2026-12-17);
# tests/imxrt/kitlists_check.py looks at the frames and the transcript.
#
# The card gets 12 more sound files in /sd/music (20 in all: Music listed
# 16) and a folder /sd/many of 40.  The card's large folders were made on
# the PC (tests/imxrt/kitlists_card.py): /sd/lib, bound over /sd/books, a
# library of 300 books (one with a long name, a folder with long chapter
# names, a folder of 500 files, a file with 100 chapter marks; Audiobooks
# held 12 books, 48 files, 32 marks), and /sd/fx, a folder of 504 entries
# for Files (it held 64).
# keys in pieces of 8 (the keyboard model's queue holds 64); c, not m: m is
# sh's count of commands, whose marks it waits for
# playing(): back when a stream plays (at most 3 s), in the guest: what is
# timed by a sound must be asked of the guest, not left to the PC's next
# command, which on a busy PC comes late (2026-12-17: Mark 100, 0.58 s to
# the book's end, ended before the pause key came)
sh 'def playing(): { for i in range(150): { if "state playing" in open("/dev/audioctl").read(): { break } ; sleep 0.02 } }'
keys() { local k=$1 n=$2 c; while [ $n -gt 0 ]; do c=$n; [ $c -gt 8 ] && c=8; sh "echo key$(for i in $(seq $c); do printf ' %s' $k; done) > /dev/model/cardkb; sleep 0.3"; n=$((n - c)); done; }

sh 'mkdir /sd/many; b = open("/sd/music/low-8bit.wav", "rb").read()[:1200]'
sh 'for i in range(40): { f = open("/sd/many/Track " + ("%03d" % i) + ".wav", "wb") ; f.write(b) ; f.close() }'
sh 'for i in range(12): { f = open("/sd/music/Extra " + ("%02d" % i) + ".wav", "wb") ; f.write(b) ; f.close() }'
sh 'bind /sd/lib /sd/books; echo li-counts; ls /sd/music | wc -l; ls /sd/many | wc -l; ls /sd/books | wc -l; ls /sd/books/Many | wc -l; ls /sd/fx | wc -l'
# play -i lists every chapter mark of the file with 100, by their start (it
# listed the tag's first 32)
sh 'echo li-playi; play -i /sd/books/Marks.mp3; echo li-playi-end'
sh 'flick -d 0 -o 0 &'
sh 'sleep 2'

# ---- Audiobooks opened once: nothing is left out, nothing to say
touch_ tap 266 166
sh 'sleep 2'
key f2
frame li-notes-books
key f1

# ---- Music: 20 files; flung to the end; the last tapped
touch_ tap 160 166
sh 'sleep 1'
frame li-music
for k in 1 2 3 4; do touch_ swipe 160 440 160 300 4 20; sh 'sleep 1'; done
frame li-music-end
# the photograph while it plays (1 s), on the tap's line
sh 'echo tap 160 460 > /dev/model/touch; playing(); sleep 0.2; echo frame li-music-last > /dev/model/panel; sleep 2'
# a file of the folder of 40 plumbed: the list is that folder's, and the
# files after it play one after the other (0.15 s each), past the eight
# entries flick holds of the list
# (the frame 5 s later on the plumb's line: the files play on while the PC
# types)
sh 'plumb "/sd/many/Track 017.wav"; echo li-plumb $status; sleep 0.1; echo frame li-many > /dev/model/panel; sleep 5; echo frame li-many-later > /dev/model/panel'
sh 'sleep 25'
frame li-many-ended
sh 'echo li-ps; ps'
key f1

# ---- Audiobooks: the library of 300; the book with the long name; the
# folder with the long chapter names
touch_ tap 266 166
sh 'sleep 1'
frame li-books
touch_ tap 160 128                      # the book with the long name
sh 'sleep 1'
frame li-longbook
touch_ tap 24 42                        # back
touch_ tap 160 186                      # "Long chapters"
sh 'sleep 1'
frame li-longch
touch_ tap 86 401                       # Chapters
sh 'sleep 1'
frame li-longch-list
touch_ tap 160 132                      # the second
sh 'sleep 1'
frame li-longch-2
touch_ tap 24 42
# ---- the folder of 500 files
touch_ tap 160 244                      # "Many"
sh 'sleep 2'
frame li-many-book
touch_ tap 86 401                       # Chapters
sh 'sleep 1'
frame li-many-list
for k in 1 2 3; do touch_ swipe 160 440 160 120 4 20; sh 'sleep 1'; done
frame li-many-fling
keys down 499                           # to the 500th, the last (the list opened at the first)
sh 'sleep 1'
frame li-many-end
key enter                               # it plays (0.05 s) and the book is finished (until
                                        # 2026-12-17 Enter on it started the book again: its end
                                        # was less than 0.5 s away; the test took the 499th)
sh 'sleep 2'
frame li-many-500
touch_ tap 52 359                       # -10 s: back across 199 files
sh 'sleep 1'
frame li-many-back
touch_ tap 224 288                      # +30 s: forward to the last file's end (25 s in all)
sh 'sleep 1'
frame li-many-fwd
touch_ tap 24 42
# ---- the file with 100 chapter marks
touch_ tap 160 302                      # "Marks"
sh 'sleep 2'
frame li-marks
touch_ tap 86 401                       # Chapters
sh 'sleep 1'
frame li-marks-list
keys down 52                            # the 53rd: rows 44 to 53, where 50 and 51 have no title
sh 'sleep 1'
frame li-marks-mid
keys down 47                            # the 100th
sh 'sleep 1'
frame li-marks-end
# it plays, from 39.6 s; paused as soon as it plays (0.58 s to the book's
# end: the pause comes on the same line, not from the PC's next command)
sh 'echo key enter > /dev/model/cardkb; playing(); sleep 0.1; echo key space > /dev/model/cardkb; sleep 1'
frame li-marks-100
touch_ tap 52 359                       # -10 s: 29.6 s, the 75th mark's chapter
sh 'sleep 1'
frame li-marks-back
touch_ tap 24 42
# ---- the library's end, by the keys
frame li-books-back
for k in 1 2 3; do touch_ swipe 160 440 160 120 4 20; sh 'sleep 1'; done
frame li-books-fling
keys down 296                           # the 300th (from the 4th)
sh 'sleep 1'
frame li-books-end
key enter                               # Volume 296 opens
sh 'sleep 1'
frame li-vol296
touch_ tap 24 42
key f2
frame li-notes
key f1
sh 'echo li-resume; cat /sd/books/RESUME0.TXT /sd/books/RESUME1.TXT; echo li-resume-end'
# flick ended and started again: the places come back from the resume file
key f10
sh 'sleep 1; flick -d 0 -o 0 &'
sh 'sleep 2'
touch_ tap 266 166
sh 'sleep 1'
frame li-books-again
key f1

# ---- Files: a folder of 504 entries (it listed 64: "and N more")
touch_ tap 54 276                       # Files: /
sh 'sleep 1'
touch_ tap 160 364                      # /sd (row 7: bin dev etc fd home mnt proc sd srv tmp)
sh 'sleep 1'
touch_ tap 160 124                      # /sd/fx (row 1: books fx home lib many music)
sh 'sleep 2'
frame li-fx
sh 'echo li-fx-ps; ps'
for k in 1 2 3; do touch_ swipe 160 440 160 120 4 20; sh 'sleep 1'; done
frame li-fx-fling
keys down 503                           # the last
sh 'sleep 1'
frame li-fx-end
key enter                               # the file with the long name opens in the editor
sh 'sleep 2'
frame li-fx-long
sh 'echo li-end; ps'
