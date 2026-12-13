#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""hmfs.py -- read, check and build images of hmfs, Hamnix Micro's
copy-on-write file system for the card and the flash (docs/fs.md).

    hmfs.py ls IMAGE                      the tree: mode, owner, size, name
    hmfs.py cat IMAGE PATH                one file to standard output
    hmfs.py extract IMAGE DIR             every file and directory into DIR
    hmfs.py check IMAGE                   every block's CRC, every inode and
                                          directory entry, the counts; exit 1
                                          on a problem
    hmfs.py mkfs IMAGE --size BYTES [--block BYTES] [--flash]
                                          an empty file system (a new file,
                                          or over an existing one)
    hmfs.py build DIR IMAGE --size BYTES [--block BYTES] [--flash]
                                          one that holds DIR's files

An image is the raw content of the device: the card's file /sd/hamnix.fs
as it is, or the flash region (`hm9p get /dev/flash`).  --flash makes the
flash variant (64-byte commit slots, erased bytes 0xFF); without it, the
card's (512-byte slots, zeros).  --block: 4096 (default), 2048, 1024 or 512.

Written from docs/fs.md, not from the kernel's code (fs/hmfs.ad): the tests
use it to check that the two agree.  Python standard library only.
"""
import os
import struct
import sys
import time
import zlib

MAGIC = 0x53464D48
VERSION = 1
REC = 64
INO = 128
K = 12
INLINE = 96
HMAX = 4
T_FILE, T_DIR = 1, 2
OWNER, NONE = 1, 2


class Bad(Exception):
    pass


def crc(b):
    return zlib.crc32(bytes(b)) & 0xFFFFFFFF


class Image:
    """A parsed image: the newest commit record and the trees below it."""

    def __init__(self, img):
        self.img = img
        self.problems = []
        best = None
        for bshift in (12, 11, 10, 9):
            B = 1 << bshift
            for sshift in (6, 9):
                if 2 * B > len(img):
                    continue
                for s in range(2 * (B >> sshift)):
                    r = img[s << sshift:(s << sshift) + REC]
                    if len(r) < REC:
                        continue
                    magic, ver, seq = struct.unpack_from("<III", r, 0)
                    if magic != MAGIC or ver != VERSION or crc(r[:60]) != struct.unpack_from("<I", r, 60)[0]:
                        continue
                    if r[12] != bshift or r[13] != sshift:
                        continue
                    n = struct.unpack_from("<I", r, 16)[0]
                    if n != len(img) >> bshift:
                        continue
                    if best is None or seq > best[0]:
                        best = (seq, bytes(r), s)
            if best:
                break
        if not best:
            raise Bad("no hmfs commit record: not an hmfs image (or not of this size)")
        self.seq, r, self.slot = best
        self.bshift = r[12]
        self.B = 1 << self.bshift
        self.F = self.B // 8
        self.kind = r[14]
        self.ih = r[15]
        self.nblocks = struct.unpack_from("<I", r, 16)[0]
        self.itop = r[20:28]
        self.ninodes, self.iblocks, self.fblocks, self.cursor, self.time = struct.unpack_from("<IIIII", r, 28)
        self.ipb = self.B // INO

    def block(self, ptr, what="a block"):
        b, c = struct.unpack_from("<II", ptr, 0)
        if b == 0:
            return bytes(self.B)
        if b < 2 or b >= self.nblocks:
            raise Bad("%s: pointer to block %d, outside the device" % (what, b))
        d = self.img[b * self.B:(b + 1) * self.B]
        if crc(d) != c:
            raise Bad("%s: block %d does not match its CRC" % (what, b))
        return d

    def span(self, h):
        return self.F ** (h - 1)

    def tget(self, top, nk, h, i):
        sp = self.span(h)
        t = i // sp
        if t >= nk:
            return bytes(8)
        p = top[t * 8:t * 8 + 8]
        x = i % sp
        lv = h - 1
        while lv > 0:
            if struct.unpack_from("<I", p, 0)[0] == 0:
                return bytes(8)
            node = self.block(p, "an index block")
            sp //= self.F
            e = x // sp
            x %= sp
            p = node[e * 8:e * 8 + 8]
            lv -= 1
        return p

    def inode(self, ino):
        if ino >= self.ninodes:
            return bytes(INO)
        p = self.tget(self.itop, 1, self.ih, ino // self.ipb)
        blk = self.block(p, "an inode block")
        o = (ino % self.ipb) * INO
        return blk[o:o + INO]

    def content(self, m):
        typ, h, mode, uid, size = struct.unpack_from("<BBHII", m, 0)
        if h == 0:
            return bytes(m[32:32 + size])
        out = bytearray()
        nb = (size + self.B - 1) // self.B
        for i in range(nb):
            out += self.block(self.tget(m[32:128], K, h, i), "a data block")
        return bytes(out[:size])

    def entries(self, m):
        d = self.content(m)
        res = []
        for bo in range(0, len(d), self.B):
            o = 0
            while o < self.B:
                ino, rl, nl, t = struct.unpack_from("<IHBB", d, bo + o)
                if rl < 8 or rl % 4 or o + rl > self.B:
                    raise Bad("a directory entry with a wrong length")
                if ino:
                    res.append((d[bo + o + 8:bo + o + 8 + nl].decode("utf-8", "replace"), ino, t))
                o += rl
        return res

    def walk(self, ino=1, prefix=""):
        for name, x, t in sorted(self.entries(self.inode(ino))):
            yield prefix + name, x, t
            if t == T_DIR:
                yield from self.walk(x, prefix + name + "/")

    def find(self, path):
        ino = 1
        for part in [p for p in path.split("/") if p]:
            m = self.inode(ino)
            if m[0] != T_DIR:
                raise Bad("%s: not a directory on the way" % path)
            hit = [x for n, x, t in self.entries(m) if n == part]
            if not hit:
                raise Bad("%s: no such file" % path)
            ino = hit[0]
        return ino

    # -- check: the same checks as the kernel's hm_fsck
    def check(self):
        seen = {}
        used = set()
        counts = {"files": 0, "dirs": 0, "bytes": 0}

        def bad(why):
            self.problems.append(why)

        def walk_tree(top, nk, h, leaf):
            n = 0
            for k in range(nk):
                p = top[k * 8:k * 8 + 8]
                n += walk_node(p, h - 1, k * self.span(h), leaf)
            return n

        def walk_node(p, lv, first, leaf):
            b, c = struct.unpack_from("<II", p, 0)
            if b == 0:
                return 0
            if b < 2 or b >= self.nblocks:
                bad("a pointer names a block outside the device")
                return 0
            if b in used:
                bad("block %d is reached twice" % b)
            used.add(b)
            d = self.img[b * self.B:(b + 1) * self.B]
            if crc(d) != c:
                bad("block %d does not match the CRC its pointer holds" % b)
                return 1
            n = 1
            if lv == 0:
                if leaf:
                    leaf(first, d)
                return n
            sp = self.span(lv)
            for j in range(self.F):
                n += walk_node(d[j * 8:j * 8 + 8], lv - 1, first + j * sp, leaf)
            return n

        dirs = []
        nblk = {"f": 0}

        def inode_block(bi, d):
            for k in range(self.ipb):
                ino = bi * self.ipb + k
                m = d[k * INO:(k + 1) * INO]
                if m[0] == 0:
                    continue
                typ, h, mode, uid, size, mtime, nb, parent, gen = struct.unpack_from("<BBHIIIIII", m, 0)
                if typ not in (T_FILE, T_DIR):
                    bad("inode %d: unknown type %d" % (ino, typ))
                    continue
                if h > HMAX or (h == 0 and (typ != T_FILE or size > INLINE)):
                    bad("inode %d: wrong height" % ino)
                    continue
                if typ == T_DIR:
                    counts["dirs"] += 1
                    dirs.append(ino)
                else:
                    counts["files"] += 1
                    counts["bytes"] += size
                if h:
                    got = walk_tree(m[32:128], K, h, None)
                    if got != nb:
                        bad("inode %d: block count %d, its tree holds %d" % (ino, nb, got))
                    nblk["f"] += nb
        ib = walk_tree(self.itop, 1, self.ih, inode_block)
        if 2 + ib + nblk["f"] != 2 + self.iblocks + self.fblocks:
            bad("the commit record's block counts are not what the trees hold")
        for d in dirs:
            try:
                for name, x, t in self.entries(self.inode(d)):
                    if "/" in name or "\0" in name or not name:
                        bad("a bad name in directory %d" % d)
                    if x < 2 or x >= self.ninodes:
                        bad("an entry names inode %d, which does not exist" % x)
                        continue
                    if x in seen:
                        bad("inode %d is named twice" % x)
                    seen[x] = d
                    m = self.inode(x)
                    if m[0] == 0:
                        bad("an entry names the free inode %d" % x)
                    elif m[0] != t:
                        bad("inode %d: the entry's type is not the inode's" % x)
                    elif struct.unpack_from("<I", m, 20)[0] != d:
                        bad("inode %d: its parent is not the directory that names it" % x)
            except Bad as e:
                bad(str(e))
        for ino in range(2, self.ninodes):
            try:
                if self.inode(ino)[0] and ino not in seen:
                    bad("inode %d is in use and in no directory" % ino)
            except Bad as e:
                bad(str(e))
                break
        if self.inode(1)[0] != T_DIR:
            bad("the root is not a directory")
        counts["blocks"] = 2 + len(used)
        return counts


class Builder:
    """Builds an image in memory, writing each block once, then one commit
    record, as the kernel would after a mkfs and a series of operations."""

    def __init__(self, size, B=4096, flash=False):
        if B not in (512, 1024, 2048, 4096):
            raise Bad("the block size is 512, 1024, 2048 or 4096")
        self.B = B
        self.bshift = B.bit_length() - 1
        self.F = B // 8
        self.n = size // B
        if self.n < 8:
            raise Bad("too small: 8 blocks at least")
        self.flash = flash
        self.img = bytearray((b"\xff" if flash else b"\x00") * (self.n * B))
        self.next = 2
        self.inodes = {}
        self.dirs = {1: []}
        self.ninodes_next = 2
        self.now = int(time.time())

    def put(self, data):
        if self.next >= self.n:
            raise Bad("the image is full")
        b = self.next
        self.next += 1
        d = bytes(data).ljust(self.B, b"\0")
        self.img[b * self.B:(b + 1) * self.B] = d
        return struct.pack("<II", b, crc(d))

    def tree(self, ptrs, nk):
        """ptrs: block pointers 0..n-1 of a content.  Returns (top, h, blocks)."""
        n = len(ptrs)
        h = 1
        while n > nk * self.F ** (h - 1):
            h += 1
        if h > HMAX:
            raise Bad("a file too large for the tree")
        count = n
        level = list(ptrs)
        for _ in range(h - 1):
            nxt = []
            for i in range(0, len(level), self.F):
                nxt.append(self.put(b"".join(level[i:i + self.F])))
                count += 1
            level = nxt
        top = b"".join(level).ljust(nk * 8, b"\0")
        return top, h, count

    def new_ino(self):
        x = self.ninodes_next
        self.ninodes_next += 1
        return x

    def add_dir(self, parent, name, mode=0o755, uid=OWNER, mtime=None):
        x = self.new_ino()
        self.dirs[x] = []
        self.dirs[parent].append((name, x, T_DIR))
        self.inodes[x] = [T_DIR, mode, uid, parent, mtime or self.now, None]
        return x

    def add_file(self, parent, name, data, mode=0o644, uid=OWNER, mtime=None):
        x = self.new_ino()
        self.dirs[parent].append((name, x, T_FILE))
        self.inodes[x] = [T_FILE, mode, uid, parent, mtime or self.now, bytes(data)]
        return x

    def add_tree(self, path, parent=1):
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            st = os.stat(full)
            mode = st.st_mode & 0o777
            if os.path.isdir(full):
                self.add_tree(full, self.add_dir(parent, name, mode, mtime=int(st.st_mtime)))
            elif os.path.isfile(full):
                with open(full, "rb") as f:
                    self.add_file(parent, name, f.read(), mode, mtime=int(st.st_mtime))

    def dir_bytes(self, ents):
        out = bytearray()
        blk = bytearray()
        last = None
        for name, x, t in ents:
            nb = name.encode()
            if not 1 <= len(nb) <= 255 or b"/" in nb or b"\0" in nb:
                raise Bad("a name hmfs cannot hold: %r" % name)
            sz = (8 + len(nb) + 3) & ~3
            if len(blk) + sz > self.B:
                struct.pack_into("<H", blk, last + 4, self.B - last)
                out += blk.ljust(self.B, b"\0")
                blk = bytearray()
            last = len(blk)
            blk += struct.pack("<IHBB", x, sz, len(nb), t) + nb + bytes(sz - 8 - len(nb))
        if blk:
            struct.pack_into("<H", blk, last + 4, self.B - last)
            out += blk.ljust(self.B, b"\0")
        return bytes(out)

    def inode_bytes(self, x):
        typ, mode, uid, parent, mtime, data = self.inodes[x]
        if typ == T_DIR:
            data = self.dir_bytes(self.dirs[x])
        gen = 1
        if typ == T_FILE and len(data) <= INLINE:
            return struct.pack("<BBHIIIIIII", typ, 0, mode, uid, len(data), mtime, 0, parent, gen, 0) + data.ljust(INLINE, b"\0")
        ptrs = [self.put(data[i:i + self.B]) for i in range(0, len(data), self.B)]
        if not ptrs:
            top, h, nb = bytes(K * 8), 1, 0
        else:
            top, h, nb = self.tree(ptrs, K)
        return struct.pack("<BBHIIIIIII", typ, h, mode, uid, len(data), mtime, nb, parent, gen, 0) + top

    def finish(self, path):
        self.inodes[1] = [T_DIR, 0o755, OWNER, 1, self.now, None]
        ipb = self.B // INO
        nin = ((self.ninodes_next + ipb - 1) // ipb) * ipb
        fblocks0 = self.next
        raw = {}
        for x in sorted(self.inodes):
            raw[x] = self.inode_bytes(x)
        fblocks = self.next - fblocks0
        iptrs = []
        for bi in range(nin // ipb):
            blk = b"".join(raw.get(bi * ipb + k, bytes(INO)) for k in range(ipb))
            iptrs.append(self.put(blk))
        itop, ih, iblocks = self.tree(iptrs, 1)
        slot = 64 if self.flash else 512
        r = struct.pack("<IIIBBBBI", MAGIC, VERSION, 1, self.bshift, slot.bit_length() - 1, 1 if self.flash else 2, ih, self.n)
        r += itop + struct.pack("<IIIII", nin, iblocks, fblocks, self.next % self.n if self.next < self.n else 2, self.now) + bytes(12)
        r += struct.pack("<I", crc(r))
        self.img[0:REC] = r
        with open(path, "wb") as f:
            f.write(self.img)


def load(path):
    with open(path, "rb") as f:
        return Image(f.read())


def fmt_mode(typ, mode):
    s = "d" if typ == T_DIR else "-"
    for i in range(8, -1, -1):
        s += "rwx"[(8 - i) % 3] if mode & (1 << i) else "-"
    return s


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip())
        return 2
    cmd = argv[1]
    try:
        if cmd == "ls" and len(argv) == 3:
            im = load(argv[2])
            for path, x, t in im.walk():
                m = im.inode(x)
                typ, h, mode, uid, size = struct.unpack_from("<BBHII", m, 0)
                print("%s %-6s %9d  %s%s" % (fmt_mode(typ, mode), "hmicro" if uid == OWNER else "none", size, path, "/" if typ == T_DIR else ""))
            return 0
        if cmd == "cat" and len(argv) == 4:
            im = load(argv[2])
            m = im.inode(im.find(argv[3]))
            if m[0] != T_FILE:
                raise Bad("%s: not a file" % argv[3])
            sys.stdout.buffer.write(im.content(m))
            return 0
        if cmd == "extract" and len(argv) == 4:
            im = load(argv[2])
            os.makedirs(argv[3], exist_ok=True)
            for path, x, t in im.walk():
                full = os.path.join(argv[3], path)
                if t == T_DIR:
                    os.makedirs(full, exist_ok=True)
                else:
                    with open(full, "wb") as f:
                        f.write(im.content(im.inode(x)))
            return 0
        if cmd == "check" and len(argv) == 3:
            im = load(argv[2])
            c = im.check()
            print("hmfs: blocks of %d bytes, %d of %d in use; commit %d (slot %d); %d files, %d directories, %d bytes in files" % (
                im.B, c["blocks"], im.nblocks, im.seq, im.slot, c["files"], c["dirs"], c["bytes"]))
            for p in im.problems:
                print("problem: " + p)
            print("no problems" if not im.problems else "%d problems" % len(im.problems))
            return 1 if im.problems else 0
        if cmd in ("mkfs", "build"):
            args = argv[2:]
            size, B, flash = None, 4096, False
            pos = []
            i = 0
            while i < len(args):
                if args[i] == "--size":
                    size = int(args[i + 1], 0)
                    i += 2
                elif args[i] == "--block":
                    B = int(args[i + 1], 0)
                    i += 2
                elif args[i] == "--flash":
                    flash = True
                    i += 1
                else:
                    pos.append(args[i])
                    i += 1
            if cmd == "mkfs" and len(pos) == 1 and size:
                Builder(size, B, flash).finish(pos[0])
                return 0
            if cmd == "build" and len(pos) == 2 and size:
                b = Builder(size, B, flash)
                b.add_tree(pos[0])
                b.finish(pos[1])
                return 0
        print(__doc__.strip())
        return 2
    except (Bad, OSError) as e:
        print("hmfs.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
