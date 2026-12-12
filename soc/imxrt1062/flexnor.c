// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David Hamner
// Hamnix Micro -- programming and erasing the Teensy 4.1's own flash chip
// (a W25Q64JV on FlexSPI1, the chip the system's code runs from), for the
// flash file system in the chip's last 252 KB (soc/imxrt1062/progflash.ad;
// docs/flash.md, "The Teensy 4.1").
//
// While the chip programs or erases it answers no read, so nothing may be
// fetched from it: on the board this file's functions are linked into RAM
// (section .ramfunc: ITCM, boards/teensy41/link.ld) and run with interrupts
// masked from the first command until the chip is idle again and FlexSPI's
// read buffers are thrown away.  They call nothing and use no data outside
// their own section and stack (tests/imxrt/check_ramfunc.py reads the
// linked image for that).
//
// THE REGION.  The only bytes this file will ever change are those of
// [FLEXNOR_LO, FLEXNOR_HI): 0x7C0000..0x7FF000 of the chip, the 63 sectors
// that PJRC's layout leaves to a program's own data above the 7936 KB
// program area (its EEPROM emulation's place) and below the chip's last
// sector, which belongs to the bootloader's restore image.  Every request
// is checked against these two constants HERE, whatever the caller checked:
// a request that touches a byte outside is refused before the first
// register is written.
//
// How (reference manual, FlexSPI; the W25Q64JV data sheet; the order of
// register accesses is that of PJRC's EEPROM emulation for the Teensy 4,
// teensy4/eeprom.c, which programs this chip in this way on every Teensy
// 4; no code is copied from it): each command
// is an IP command run from look-up sequence 15, which is rewritten for it
// (the boot ROM's read sequence, sequence 0, which executing in place
// uses, is never touched):
//     06h                      write enable
//     02h + 24-bit address     page program, data on one line, up to 256
//                              bytes that must not cross a 256-byte page
//     20h + 24-bit address     erase the 4 KB sector
//     05h, read one byte       the status register: bit 0 is "busy"
// then the status is read until the chip is idle, and MCR0's SWRESET
// empties FlexSPI's AHB read buffers (they may hold what the sector held
// before).  The caller invalidates the data cache for the range.
//
// Compiled twice:
//   - for the board, -DFLEXNOR_RAM: the registers are the chip's own
//     (volatile accesses inlined), the functions are in .ramfunc;
//   - for the emulator's tests, without it: every register access is a
//     call that the tests answer with a model of FlexSPI1 and the chip
//     (tests/imxrt/models/flexnor_model.ad, flexnor_glue.ad), so the same
//     sequence of accesses that runs on the board is what the model sees.
// UNTESTED ON HARDWARE.

#include <stdint.h>

#define FLEXNOR_LO 0x7C0000u
#define FLEXNOR_HI 0x7FF000u
#define FLEXNOR_SECTOR 4096u
#define FLEXNOR_PAGE 256u

#define FLEXSPI1 0x402A8000u
#define MCR0 0x00u
#define INTR 0x14u
#define LUTKEY 0x18u
#define LUTCR 0x1Cu
#define IPCR0 0xA0u
#define IPCR1 0xA4u
#define IPCMD 0xB0u
#define IPRXFCR 0xB8u
#define IPTXFCR 0xBCu
#define RFDR0 0x100u
#define TFDR0 0x180u
#define LUT60 (0x200u + 60u * 4u)

#define MCR0_SWRESET 0x1u
#define INTR_IPCMDDONE 0x1u
#define INTR_IPCMDERR 0x8u
#define INTR_IPRXWA 0x20u
#define INTR_IPTXWE 0x40u
#define LUT_KEY 0x5AF05AF0u
#define LUTCR_UNLOCK 0x2u

// a look-up instruction: opcode << 10 | pads << 8 | operand (one line: pads 0)
#define I(op, operand) (((uint32_t)(op) << 10) | (uint32_t)(operand))
#define CMD_SDR 0x01u
#define RADDR_SDR 0x02u
#define WRITE_SDR 0x08u
#define READ_SDR 0x09u

// how often the status is read before the chip is given up as stuck: a
// sector erase takes 45 ms as a rule and 400 ms at most, and one reading
// takes some tens of microseconds, so this is many seconds
#ifndef FLEXNOR_POLLS
#define FLEXNOR_POLLS 4000000u
#endif
// how often INTR is read for one IP command to finish
#define FLEXNOR_SPINS 4000000u

#ifdef FLEXNOR_RAM
#define RAMFN __attribute__((section(".ramfunc"), noinline))
static inline __attribute__((always_inline)) uint32_t rd(uint32_t off) { return *(volatile uint32_t *)(FLEXSPI1 + off); }
static inline __attribute__((always_inline)) void wr(uint32_t off, uint32_t v) { *(volatile uint32_t *)(FLEXSPI1 + off) = v; }
static inline __attribute__((always_inline)) uint32_t irq_off(void) {
    uint32_t m;
    __asm__ volatile("mrs %0, primask\n cpsid i" : "=r"(m));
    return m;
}
static inline __attribute__((always_inline)) void irq_back(uint32_t m) { __asm__ volatile("msr primask, %0" : : "r"(m)); }
#else
#define RAMFN
// the tests' register access and interrupt mask: Adder functions exported
// to C (tests/imxrt/models/flexnor_glue.ad), which pass every access to the
// model of FlexSPI1 and the chip
extern uint32_t flexnor_test_rd(uint32_t off);
extern void flexnor_test_wr(uint32_t off, uint32_t v);
extern uint32_t flexnor_test_irq_off(void);
extern void flexnor_test_irq_back(uint32_t m);
static inline uint32_t rd(uint32_t off) { return flexnor_test_rd(off); }
static inline void wr(uint32_t off, uint32_t v) { flexnor_test_wr(off, v); }
static inline uint32_t irq_off(void) { return flexnor_test_irq_off(); }
static inline void irq_back(uint32_t m) { flexnor_test_irq_back(m); }
#endif

// Sequence 15 := the instructions of the words a and b (two each), then
// stop.  The table is unlocked for it and left so, as PJRC's EEPROM code,
// which runs on every Teensy 4, leaves it.
static inline __attribute__((always_inline)) void seq(uint32_t a, uint32_t b) {
    wr(LUTKEY, LUT_KEY);
    wr(LUTCR, LUTCR_UNLOCK);
    wr(LUT60, a);
    wr(LUT60 + 4, b);
    wr(LUT60 + 8, 0);
    wr(LUT60 + 12, 0);
}

// Run sequence 15 at chip address addr with n bytes of data: tx != 0 is
// what to send (fed eight bytes at a time as the FIFO asks), else n bytes
// are read (n <= 4) and the first word of the read FIFO is put in *rx.
// 0, or -5: the command failed or never finished.
static inline __attribute__((always_inline)) int ip(uint32_t addr, const uint8_t *tx, uint32_t n, uint32_t *rx) {
    // (IPTXWE is not among the flags cleared here: writing 1 to it is how
    // data put in TFDR is pushed into the FIFO)
    wr(INTR, INTR_IPCMDDONE | INTR_IPCMDERR | INTR_IPRXWA);
    wr(IPRXFCR, 1);                             // empty the two FIFOs
    wr(IPTXFCR, 1);
    wr(IPCR0, addr);
    wr(IPCR1, (15u << 16) | n);
    wr(IPCMD, 1);
    uint32_t left = tx ? n : 0, spins = 0, s;
    while (((s = rd(INTR)) & INTR_IPCMDDONE) == 0) {
        if ((s & INTR_IPTXWE) != 0 && left != 0) {
            // eight bytes (two words) into the FIFO, then tell it so
            uint32_t w0 = 0xFFFFFFFFu, w1 = 0xFFFFFFFFu, k = left < 8 ? left : 8, i;
            for (i = 0; i < k; i++) {
                uint32_t sh = (i & 3) * 8, byte = tx[i];
                if (i < 4) w0 = (w0 & ~(0xFFu << sh)) | (byte << sh);
                else w1 = (w1 & ~(0xFFu << sh)) | (byte << sh);
            }
            wr(TFDR0, w0);
            wr(TFDR0 + 4, w1);
            tx += k;
            left -= k;
            wr(INTR, INTR_IPTXWE);
        }
        if (++spins >= FLEXNOR_SPINS) return -5;
    }
    if ((s & INTR_IPCMDERR) != 0 || left != 0) {
        wr(INTR, INTR_IPCMDERR);
        return -5;
    }
    if (rx) *rx = rd(RFDR0);
    return 0;
}

// The chip's read buffers in FlexSPI thrown away (they may hold the old
// bytes), and the controller idle again.
static inline __attribute__((always_inline)) void purge(void) {
    uint32_t spins = 0;
    wr(MCR0, rd(MCR0) | MCR0_SWRESET);
    while ((rd(MCR0) & MCR0_SWRESET) != 0 && ++spins < FLEXNOR_SPINS) { }
}

// Wait until the chip is idle.  0, or -5.
static inline __attribute__((always_inline)) int idle(void) {
    uint32_t polls = 0, st = 0;
    seq(I(CMD_SDR, 0x05) | (I(READ_SDR, 1) << 16), 0);
    for (;;) {
        if (ip(0, 0, 1, &st) != 0) return -5;
        if ((st & 1) == 0) return 0;
        if (++polls >= FLEXNOR_POLLS) return -5;
    }
}

// op 1: program the n bytes at data to chip address addr (n 1..256, all in
// one 256-byte page).  op 2: erase the 4 KB sector at addr.  The range
// must lie in [FLEXNOR_LO, FLEXNOR_HI).  0; -22: refused (the range, the
// operation); -5: the chip or the controller did not do it.
RAMFN int flexnor_op(uint32_t op, uint32_t addr, const uint8_t *data, uint32_t n) {
    if (op == 2) n = FLEXNOR_SECTOR;
    if (op != 1 && op != 2) return -22;
    if (n == 0 || addr < FLEXNOR_LO || addr >= FLEXNOR_HI || n > FLEXNOR_HI - addr) return -22;
    if (op == 2 && (addr % FLEXNOR_SECTOR) != 0) return -22;
    if (op == 1 && (n > FLEXNOR_PAGE || (addr % FLEXNOR_PAGE) + n > FLEXNOR_PAGE || data == 0)) return -22;
    uint32_t m = irq_off();
    int r;
    seq(I(CMD_SDR, 0x06), 0);                   // write enable
    r = ip(addr, 0, 0, 0);
    if (r == 0) {
        if (op == 1) {
            seq(I(CMD_SDR, 0x02) | (I(RADDR_SDR, 24) << 16), I(WRITE_SDR, 1));
            r = ip(addr, data, n, 0);
        } else {
            seq(I(CMD_SDR, 0x20) | (I(RADDR_SDR, 24) << 16), 0);
            r = ip(addr, 0, 0, 0);
        }
    }
    // whatever happened, nothing runs from the chip before it is idle
    if (idle() != 0) r = -5;
    purge();
    irq_back(m);
    return r;
}

// The two ends of the region, for the caller's own arithmetic.
uint32_t flexnor_lo(void) { return FLEXNOR_LO; }
uint32_t flexnor_hi(void) { return FLEXNOR_HI; }
