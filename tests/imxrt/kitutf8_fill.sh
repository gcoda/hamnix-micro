# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The card of tests/imxrt/kitutf8.sh (sourced by tests/imxrt/kitsys.sh,
# KITSYS_CARD_FILL, with $B): names outside ASCII made on the PC
# (tests/imxrt/kitutf8_card.py), copied in by mtools in a UTF-8 locale.
rm -rf $B/extra && python3 -I tests/imxrt/kitutf8_card.py $B/extra $B/gen \
    && for f in $B/extra/music/*; do LC_ALL=C.UTF-8 mcopy -i $B/card.img "$f" "::music/$(basename "$f")" || exit 1; done \
    && LC_ALL=C.UTF-8 mcopy -i $B/card.img -s "$B/extra/books/Révérence – Été" "::books/" \
    && LC_ALL=C.UTF-8 mcopy -i $B/card.img -s "$B/extra/Ünï" "::" \
    && mcopy -i $B/card.img $B/extra/tags.mp3 ::mp3/tags.mp3
