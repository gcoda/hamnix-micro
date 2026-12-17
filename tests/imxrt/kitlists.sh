#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Flick's lists with more in them than their tables held (2026-12-16 and
# 2026-12-17; docs/flick-micro.md): tests/imxrt/kitsys.sh's system with a
# session of its own (tests/imxrt/kitlists_session.sh) and a card with large
# folders made on the PC (kitlists_fill.sh, kitlists_card.py).  Music with
# 20 files and with a folder of 40 (it listed 16); Audiobooks with 300
# books, a folder of 500 files, a file with 100 chapter marks and long names
# (it listed 12, 48 and 32); Files with a folder of 504 entries (64).
# tests/imxrt/kitlists_check.py looks at the frames and the transcript.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
B=build/imxrt/kitlists; T=build/teensy41
mkdir -p $B
KITSYS_TAG=kitlists KITSYS_SESSION=tests/imxrt/kitlists_session.sh KITSYS_CARD_FILL=tests/imxrt/kitlists_fill.sh bash tests/imxrt/kitsys.sh > $B/kitsys.log 2>&1; rc=$?
grep -a 'FAIL' $B/kitsys.log
[ $rc -eq 0 ] || { echo "[kitlists] FAIL: the system or the session (status $rc; $B/kitsys.log)"; exit 1; }
python3 -I tests/imxrt/kitlists_check.py $B/frames $T/c/font6x13.h $B/shell.txt; crc=$?
echo "[kitlists] $crc failed"
exit $crc
