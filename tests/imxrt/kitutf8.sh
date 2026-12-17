#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Names outside ASCII in flick (2026-12-17; docs/flick-micro.md):
# tests/imxrt/kitsys.sh's system with a session of its own
# (tests/imxrt/kitutf8_session.sh) and a card with such names made on the PC
# (kitutf8_fill.sh, kitutf8_card.py): Music, Audiobooks, Files, the editor
# and the terminal show them in UTF-8, the panel font's glyphs where it has
# them and a hollow box where it has not, and a name cut with "..." is cut
# at a character.  tests/imxrt/kitutf8_check.py looks at the frames and the
# transcript.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
B=build/imxrt/kitutf8; T=build/teensy41
mkdir -p $B
KITSYS_TAG=kitutf8 KITSYS_SESSION=tests/imxrt/kitutf8_session.sh KITSYS_CARD_FILL=tests/imxrt/kitutf8_fill.sh bash tests/imxrt/kitsys.sh > $B/kitsys.log 2>&1; rc=$?
grep -a 'FAIL' $B/kitsys.log
[ $rc -eq 0 ] || { echo "[kitutf8] FAIL: the system or the session (status $rc; $B/kitsys.log)"; exit 1; }
python3 -I tests/imxrt/kitutf8_check.py $B/frames $T/c/font6x13.h $B/shell.txt; crc=$?
echo "[kitutf8] $crc failed"
exit $crc
