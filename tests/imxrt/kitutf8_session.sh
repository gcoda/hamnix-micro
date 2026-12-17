# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The session of tests/imxrt/kitutf8.sh (sourced by tests/imxrt/kitsys.sh:
# sh, frame, touch_, key come from it): names outside ASCII in flick's
# lists, the editor and the terminal; tests/imxrt/kitutf8_check.py looks
# at the frames and the transcript.  The card's names were made on the PC
# (tests/imxrt/kitutf8_card.py); one more, with an emoji, is made here.
sh "echo emoji > '/sd/Ünï/😀 emoji.txt'; echo u-ls; ls '/sd/Ünï'; echo u-ls-end"
sh 'echo u-tags; play -i /sd/mp3/tags.mp3; echo u-tags-end'
sh 'flick -d 0 -o 0 &'
sh 'sleep 2'

# ---- Music: a name with accents plays; the list's end: CJK as boxes, and
# a name longer than the entry keeps, cut at a character with "..."
sh 'plumb "/sd/music/Café – Ünïcödé.wav"; echo u-plumb $status; sleep 0.2; echo frame u-play > /dev/model/panel'
sh 'sleep 2'
for k in 1 2 3; do touch_ swipe 160 440 160 300 4 20; sh 'sleep 1'; done
frame u-music-end
key f1

# ---- Audiobooks: the book "Révérence – Été" and its chapters
touch_ tap 266 166
sh 'sleep 1'
frame u-books
touch_ tap 160 186                      # the second book: One File, Révérence – Été, Short Stories
sh 'sleep 1'
frame u-book
touch_ tap 86 401                       # Chapters
sh 'sleep 1'
frame u-chapters
touch_ tap 24 42
touch_ tap 24 42
key f1

# ---- Files: /sd/Ünï (the fifth folder of /sd: books home mp3 music Ünï)
touch_ tap 54 276                       # Files: /
sh 'sleep 1'
touch_ tap 160 364                      # /sd
sh 'sleep 1'
touch_ tap 160 244                      # Ünï
sh 'sleep 2'
frame u-files
touch_ tap 160 84                       # the first: Café – Ünïcödé 日本.txt, in the editor
sh 'sleep 2'
frame u-editor
touch_ swipe 160 2 160 200              # closed: home
key f1

# ---- the terminal: ls of the folder
touch_ tap 54 64
sh 'sleep 2'
touch_ tap 216 8                        # the keyboard key in the bar: hidden, 35 rows
sh "plumb -p run 'ls /sd/Ünï'; sleep 3"
frame u-term
sh 'echo u-end'
