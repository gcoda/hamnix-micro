#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The phone on the kit (docs/phone.md): tests/imxrt/kitsys.sh's system (the
# Teensy's programs and memory, the panel and the touch panel as models) with
# phoned, `phone` and `sms` in /bin, a fourth UART as /dev/eia2 and the
# emulated modem (tests/phone/modem.py) at its other end (KITSYS_PHONE=1).
# The session (tests/imxrt/kitphone_session.sh) dials from flick's Phone
# app, takes and declines calls that come in over another app, reads a
# message that arrives and writes one on the on-screen keyboard;
# tests/imxrt/kitphone_check.py looks at the frames, the transcript, the
# modem's log and the sound that went out while it rang.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
B=build/imxrt/kitphone; T=build/teensy41
mkdir -p $B
KITSYS_TAG=kitphone KITSYS_PHONE=1 KITSYS_SESSION=tests/imxrt/kitphone_session.sh bash tests/imxrt/kitsys.sh > $B/kitsys.log 2>&1; rc=$?
grep -a 'FAIL' $B/kitsys.log
[ $rc -eq 0 ] || { echo "[kitphone] FAIL: the system or the session (status $rc; $B/kitsys.log)"; exit 1; }
python3 -I tests/imxrt/kitphone_check.py $B/frames $T/c/font6x13.h $B/shell.txt $B/modem.log $B/audio.bin; crc=$?
echo "[kitphone] $crc failed"
exit $crc
