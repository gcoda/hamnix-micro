#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Flick's lists with more in them than their tables held (2026-12-16;
# docs/flick-micro.md): tests/imxrt/kitsys.sh's system with a session of
# its own (tests/imxrt/kitlists_session.sh).  Music with 20 files and with
# a folder of 40 (it listed 16 and left the rest out without a word);
# Audiobooks with a book and chapter files whose names are longer than 40
# and 48 bytes (left out without a word), a folder of 60 files and 14 books
# (48 and 12 are listed, and a notification says how many are not).
# tests/imxrt/kitlists_check.py looks at the frames and the transcript.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
B=build/imxrt/kitlists; T=build/teensy41
mkdir -p $B
KITSYS_TAG=kitlists KITSYS_SESSION=tests/imxrt/kitlists_session.sh bash tests/imxrt/kitsys.sh > $B/kitsys.log 2>&1; rc=$?
grep -a 'FAIL' $B/kitsys.log
[ $rc -eq 0 ] || { echo "[kitlists] FAIL: the system or the session (status $rc; $B/kitsys.log)"; exit 1; }
python3 -I tests/imxrt/kitlists_check.py $B/frames $T/c/font6x13.h $B/shell.txt; crc=$?
echo "[kitlists] $crc failed"
exit $crc
