# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""etcsys_patch.py KITSYS_DEVICES_AD OUT: the kit image's device file with
the Teensy 4.1's flash region driver added (tests/imxrt/kitsys.sh,
KITSYS_FLASH=1; tests/imxrt/etc_test.py): soc/imxrt1062/progflash.ad over
the model of FlexSPI1 and the chip (tests/imxrt/models/flexnor_model.ad),
whose memory is the emulator's flash model area (0x20100000, which the
test loads and saves, as a chip keeps its content), and /dev/model/nor,
the model's counters."""
import sys

q = open(sys.argv[1]).read()
old = "def board_devices_start() -> int32:\n"
assert q.count(old) == 1
q = q.replace(old, '''extern def __flash_model_start()


def _nor_read(addr: uint32, b: Ptr[uint8], n: uint32) -> int32:
    mfn_read(addr, b, n)
    return 0


def _nor_rd(arg: uint64, buf: Ptr[uint8], n: uint64, pos: uint64) -> int64:
    t: Array[200, uint8]
    o: DtOut
    o.p = &t[0]
    o.n = 0
    o.cap = 200
    dt_s(&o, "programs ")
    dt_u(&o, cast[uint64](mfn_progs))
    dt_s(&o, " erases ")
    dt_u(&o, cast[uint64](mfn_erases))
    dt_s(&o, " purges ")
    dt_u(&o, cast[uint64](mfn_purges))
    dt_s(&o, " outside ")
    dt_u(&o, cast[uint64](mfn_outside))
    dt_s(&o, " irq_on ")
    dt_u(&o, cast[uint64](mfn_irq_on))
    dt_s(&o, " fetch ")
    dt_u(&o, cast[uint64](mfn_fetch))
    dt_s(&o, " bad ")
    dt_u(&o, cast[uint64](mfn_bad + mfn_no_wel + mfn_short + mfn_lut_other + mfn_locked_writes))
    dt_s(&o, " refused ")
    dt_u(&o, cast[uint64](pf_refused))
    dt_s(&o, " failed ")
    dt_u(&o, cast[uint64](pf_failed))
    dt_c(&o, 10)
    return devtree_text(&t[0], o.n, buf, n, pos)


def board_devices_start() -> int32:
    mfn_reset(cast[Ptr[uint8]](cast[uint64](&__flash_model_start)))
    pf_read_fn = _nor_read
    pf_read_set = 1
    progflash_start()
    devtree_add("model/nor", cast[uint64](&_nor_rd), 0, 0)
''')
old = "from soc.imxrt.reg import reg_rd\n"
assert q.count(old) == 1
q = q.replace(old, old + '''from soc.imxrt1062.progflash import progflash_start, pf_read_fn, pf_read_set, pf_refused, pf_failed
from tests.imxrt.models.flexnor_model import mfn_reset, mfn_read, mfn_progs, mfn_erases, mfn_purges, mfn_outside, mfn_irq_on, mfn_fetch, mfn_bad, mfn_no_wel, mfn_short, mfn_lut_other, mfn_locked_writes
from tests.imxrt.models.flexnor_glue import flexnor_test_rd
''')
open(sys.argv[2], "w").write(q)
