#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Flick's polish on the kit (docs/flick-micro.md, section 6f; David,
# 2026-12-15: "we should polish the hell out of the software"): tests/imxrt/
# kitsys.sh's system with a session of its own
# (tests/imxrt/kitpolish_session.sh), driven by touch: lists that scroll
# under the finger and go on when flung (Music, the Audiobooks' library and
# chapters, the notifications), what is pressed shown pressed, long names
# and texts cut with "...", numbers that fit the calculator's display, the
# Clock's zone, seconds drawn at the second, a terminal full of colours
# with the on-screen keyboard still there.  tests/imxrt/kitpolish_check.py
# looks at the frames and the transcript.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
B=build/imxrt/kitpolish; T=build/teensy41
mkdir -p $B
KITSYS_TAG=kitpolish KITSYS_SESSION=tests/imxrt/kitpolish_session.sh bash tests/imxrt/kitsys.sh > $B/kitsys.log 2>&1; rc=$?
grep -a 'FAIL' $B/kitsys.log
[ $rc -eq 0 ] || { echo "[kitpolish] FAIL: the system or the session (status $rc; $B/kitsys.log)"; exit 1; }
python3 -I tests/imxrt/kitpolish_check.py $B/frames $T/c/font6x13.h $B/shell.txt; crc=$?
echo "[kitpolish] $crc failed"
exit $crc
