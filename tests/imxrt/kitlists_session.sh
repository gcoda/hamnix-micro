# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The session of tests/imxrt/kitlists.sh (sourced by tests/imxrt/kitsys.sh:
# sh, frame, touch_, key come from it): flick's lists with more in them
# than their tables held (2026-12-16); tests/imxrt/kitlists_check.py looks
# at the frames and the transcript.
#
# The card gets 12 more sound files in /sd/music (20 in all: Music listed
# 16) and a folder /sd/many of 40; the library, in /tmp and bound over
# /sd/books, has a book and three chapter files with long names (a book's
# was kept in 40 bytes, a chapter file's in 48), a folder of 60 files (48
# are listed) and 14 books in all (12 are listed).
sh 'mkdir /sd/many; b = open("/sd/music/low-8bit.wav", "rb").read()[:1200]'
sh 'for i in range(40): { f = open("/sd/many/Track " + ("%03d" % i) + ".wav", "wb") ; f.write(b) ; f.close() }'
sh 'for i in range(12): { f = open("/sd/music/Extra " + ("%02d" % i) + ".wav", "wb") ; f.write(b) ; f.close() }'
sh 'mkdir /tmp/books; f = open("/tmp/books/A book whose name is rather longer than forty bytes, as names are.wav", "wb") ; f.write(b) ; f.close()'
sh 'mkdir "/tmp/books/Long chapters"; mkdir /tmp/books/Sixty'
sh 'for i in range(3): { f = open("/tmp/books/Long chapters/" + str(i + 1) + " A chapter file whose name has more than forty-eight bytes in it.wav", "wb") ; f.write(b) ; f.close() }'
sh 'for i in range(60): { f = open("/tmp/books/Sixty/" + ("%03d" % (i + 1)) + ".wav", "wb") ; f.write(b) ; f.close() }'
sh 'for i in range(11): { f = open("/tmp/books/Volume " + ("%02d" % (i + 1)) + ".wav", "wb") ; f.write(b) ; f.close() }'
sh 'bind /tmp/books /sd/books; echo li-counts; ls /sd/music | wc -l; ls /sd/many | wc -l; ls /sd/books | wc -l; ls /sd/books/Sixty | wc -l'
sh 'flick -d 0 -o 0 &'
sh 'sleep 2'

# ---- Audiobooks opened once: the books it does not list are said
touch_ tap 266 166
sh 'sleep 1'
key f2
frame li-notes-books
key f1

# ---- Music: 20 files; flung to the end; the last tapped
touch_ tap 160 166
sh 'sleep 1'
frame li-music
for k in 1 2 3 4; do touch_ swipe 160 440 160 300 4 20; sh 'sleep 1'; done
frame li-music-end
touch_ tap 160 460
sh 'sleep 0.2'
frame li-music-last
sh 'sleep 2'
# a file of the folder of 40 plumbed: the list is that folder's, and the
# files after it play one after the other (0.15 s each), past the eight
# entries flick holds of the list
sh 'plumb "/sd/many/Track 017.wav"; echo li-plumb $status; sleep 0.1; echo frame li-many > /dev/model/panel'
sh 'sleep 5'
frame li-many-later
sh 'sleep 25'
frame li-many-ended
sh 'echo li-ps; ps'
key f1

# ---- Audiobooks: the library; what was left out is said; the book with
# the long name; the folder with the long chapter names; the folder of 60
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
touch_ tap 160 244                      # "Sixty"
sh 'sleep 2'
frame li-sixty
touch_ tap 24 42
frame li-books-after
key f2
frame li-notes
key f1
sh 'echo li-resume; cat /sd/books/RESUME0.TXT /sd/books/RESUME1.TXT; echo li-resume-end'
# flick ended and started again: the places come back from the resume file,
# those of the books with long names too
key f10
sh 'sleep 1; flick -d 0 -o 0 &'
sh 'sleep 2'
touch_ tap 266 166
sh 'sleep 1'
frame li-books-again
key f1
sh 'echo li-end; ps'
