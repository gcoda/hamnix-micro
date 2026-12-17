# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The card of tests/imxrt/kitlists.sh (sourced by tests/imxrt/kitsys.sh,
# KITSYS_CARD_FILL, with $B): its large folders made on the PC
# (tests/imxrt/kitlists_card.py), in the room of /sd/books and /sd/mp3,
# which the session does not use (the card has 2 MB).
mdeltree -i $B/card.img ::books ::mp3 && rm -rf $B/extra && python3 -I tests/imxrt/kitlists_card.py $B/extra $B/gen \
    && mcopy -i $B/card.img -s $B/extra/fx ::fx && mcopy -i $B/card.img -s $B/extra/lib ::lib
