#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""The hand on the card, for the emulator's tests (import; not run).

The QEMU boards' card is the RAM disk (kernel/block/blk.ad), which models a
socket: the eight bytes "NOCARD\\0\\0" at its start are an empty socket, a
card image there is a card.  Socket is runlevel_card.py's Run with QEMU's
debugger port (a Unix socket in the test's directory) through which the
machine's memory is read and written while it runs:

  s.pull(save)     the card leaves the socket as it is at this instant (no
                   halt, nothing synced): its sectors are saved to `save`,
                   the socket is empty
  s.insert(img)    a card is put in
  s.swap(img, save)   one card out and another in with nothing between

EMPTY is what an empty socket looks like to QEMU's loader at boot
(empty_image(path) writes it to a file)."""
import os
import socket
import time

import runlevel_card as rc

BASE, SIZE = rc.BASE, rc.SIZE
EMPTY = b"NOCARD\0\0"


def empty_image(path):
    with open(path, "wb") as f:
        f.write(EMPTY + bytes(504))
    return path


class Gdb:
    """A GDB remote connection to QEMU: the machine stops while it is open
    and goes on when it is detached."""

    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(30)
        self.s.connect(path)
        self.buf = b""
        self.cmd(b"qSupported")             # (the first packet; QEMU has stopped the machine)
        # addresses are the machine's, not what the running program may touch
        # (the kernel's memory protection hides the RAM disk from a program)
        if self.cmd(b"Qqemu.PhyMemMode:1") != b"OK":
            raise IOError("QEMU's debugger port has no physical memory mode")

    def _packet(self):
        while True:
            a = self.buf.find(b"$")
            b = self.buf.find(b"#", a + 1) if a >= 0 else -1
            if a >= 0 and b >= 0 and len(self.buf) >= b + 3:
                body = self.buf[a + 1:b]
                self.buf = self.buf[b + 3:]
                self.s.sendall(b"+")
                return body
            d = self.s.recv(65536)
            if not d:
                raise IOError("the debugger port was closed")
            self.buf += d

    def cmd(self, body):
        self.s.sendall(b"$" + body + b"#" + b"%02x" % (sum(body) & 255))
        return self._packet()

    def read(self, addr, n):
        out = bytearray()
        while len(out) < n:
            k = min(1024, n - len(out))
            r = self.cmd(b"m%x,%x" % (addr + len(out), k))
            if r.startswith(b"E") or len(r) != 2 * k:
                raise IOError("memory read at 0x%x: %r" % (addr + len(out), r[:20]))
            out += bytes.fromhex(r.decode())
        return bytes(out)

    def write(self, addr, data):
        o = 0
        while o < len(data):
            k = min(1024, len(data) - o)
            r = self.cmd(b"M%x,%x:" % (addr + o, k) + data[o:o + k].hex().encode())
            if r != b"OK":
                raise IOError("memory write at 0x%x: %r" % (addr + o, r[:20]))
            o += k

    def detach(self):
        self.cmd(b"D")
        self.s.close()


class Socket(rc.Run):
    def __init__(self, card):
        self.gdb = os.path.join(rc.W, "gdb.sock")
        if os.path.exists(self.gdb):
            os.unlink(self.gdb)
        rc.Run.__init__(self, card, ["-gdb", "unix:%s,server=on,wait=off" % self.gdb])

    def _hand(self, save, image):
        g = Gdb(self.gdb)
        try:
            if save:
                with open(save, "wb") as f:
                    f.write(g.read(BASE, SIZE))
            if image is None:
                g.write(BASE, EMPTY)
            else:
                with open(image, "rb") as f:
                    d = f.read()
                g.write(BASE, d + bytes(SIZE - len(d)))
        finally:
            g.detach()
        time.sleep(0.1)

    def pull(self, save=None):
        self._hand(save, None)

    def insert(self, image):
        self._hand(None, image)

    def swap(self, image, save=None):
        self._hand(save, image)
