#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""hm9psec.py -- "hamnix-9ps v1": 9P between machines, encrypted (docs/9p.md,
"Encryption between machines").  The PC's half, used by hm9p.py, hm9pd.py
and hmcpu.py; the device's is lib/p9s.ad and netd's record layer.

It is SSH's key exchange (curve25519-sha256), SSH's key derivation (RFC
4253 7.2) and SSH's cipher (chacha20-poly1305@openssh.com) with SSH's
negotiation left out:

    C -> S   "hamnix-9ps v1\\n"  service[1]  Qc[32]              48 bytes
    S -> C   "hamnix-9ps v1\\n"  Ks[32]  Qs[32]  sig[64]         142 bytes
             (or, in the clear, "ERR reason\\n" and the end)
    H    = SHA-256(string("hamnix-9ps v1") || string(service) || string(Ks)
                   || string(Qc) || string(Qs) || mpint(K))
    sig  = Ed25519 by the server's key Ks over H
    keys = C->S: K1 = SHA-256(mpint(K) || H || "C" || H), then K1 || SHA-256(mpint(K) || H || K1)
           S->C: the same with "D"
    record = E_len(len[4]) || E(data[len]) || tag[16]    1 <= len <= 2048;
             its nonce is its number in its direction (0, 1, 2 ...), never sent

A record that does not verify ends the connection.  wrap_client() and
wrap_server() take a hm9p.Transport and return one that reads and writes
the plain bytes; .H is the exchange hash (what the 9P authentication signs,
"hamnix-9p auth v2"), .peer_key the server's key as the client saw it.

Needs Python's `cryptography` package (X25519, Ed25519, ChaCha20, Poly1305;
Debian: python3-cryptography).  Without it the tools say so and stop,
unless plaintext was asked for.
"""
import base64
import hashlib
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hm9p    # noqa: E402

LABEL = b"hamnix-9ps v1"
HELLO = LABEL + b"\n"
C_HELLO_LEN = len(HELLO) + 1 + 32           # 47
S_HELLO_LEN = len(HELLO) + 32 + 32 + 64     # 142
REC_MAX = 2048
TAG = 16
NO_PACKAGE = ("the Python package `cryptography` is not installed (Debian, Ubuntu: apt install python3-cryptography): "
              "it is needed for encrypted 9P (hamnix-9ps); --plaintext talks in the clear")


class SecError(hm9p.P9Error):
    pass


def _crypto():
    try:
        from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
        from cryptography.hazmat.primitives import poly1305, serialization
        from cryptography.exceptions import InvalidSignature
    except ImportError:
        raise SecError(NO_PACKAGE)
    return ed25519, x25519, Cipher, algorithms, poly1305, serialization, InvalidSignature


def have_crypto():
    try:
        _crypto()
        return True
    except SecError:
        return False


def _string(b):
    return struct.pack(">I", len(b)) + b


def _mpint(k):
    """SSH's mpint of the X25519 result (32 bytes, taken as a big-endian number, RFC 8731)."""
    k = k.lstrip(b"\0")
    if k and k[0] & 0x80:
        k = b"\0" + k
    return _string(k)


def exchange_hash(service, ks, qc, qs, k):
    return hashlib.sha256(_string(LABEL) + _string(service) + _string(ks) + _string(qc) + _string(qs) + _mpint(k)).digest()


def derive(k, h, letter):
    """The 64-byte key of one direction: b"C" caller to called, b"D" back."""
    k1 = hashlib.sha256(_mpint(k) + h + letter + h).digest()
    return k1 + hashlib.sha256(_mpint(k) + h + k1).digest()


# ---- chacha20-poly1305@openssh.com (PROTOCOL.chacha20poly1305) ----
def _chacha(key, counter, seq, data):
    _, _, Cipher, algorithms, _, _, _ = _crypto()
    nonce = struct.pack("<Q", counter) + struct.pack(">Q", seq)
    return Cipher(algorithms.ChaCha20(key, nonce), mode=None).encryptor().update(data)


def seal(key, seq, data):
    """One record: key 64 bytes (the main key, then the length's key)."""
    _, _, _, _, poly1305, _, _ = _crypto()
    if not 1 <= len(data) <= REC_MAX:
        raise SecError("a record holds 1 to %d bytes" % REC_MAX)
    elen = _chacha(key[32:], 0, seq, struct.pack(">I", len(data)))
    body = _chacha(key[:32], 1, seq, data)
    pk = _chacha(key[:32], 0, seq, b"\0" * 32)
    return elen + body + poly1305.Poly1305.generate_tag(pk, elen + body)


def record_length(key, seq, first4):
    return struct.unpack(">I", _chacha(key[32:], 0, seq, first4))[0]


def open_record(key, seq, rec):
    """The data of a whole record (4 + len + 16 bytes); SecError if it is not authentic."""
    _, _, _, _, poly1305, _, _ = _crypto()
    pk = _chacha(key[:32], 0, seq, b"\0" * 32)
    want = poly1305.Poly1305.generate_tag(pk, rec[:-TAG])
    # (compared in constant time)
    import hmac
    if not hmac.compare_digest(want, rec[-TAG:]):
        raise SecError("a record did not verify (changed, replayed or out of order): the connection is ended")
    return _chacha(key[:32], 1, seq, rec[4:-TAG])


# ---- keys ----
def load_private(path):
    """An unencrypted OpenSSH ed25519 private key file: (key object, its 32 public bytes)."""
    ed25519, _, _, _, _, serialization, _ = _crypto()
    try:
        k = serialization.load_ssh_private_key(open(path, "rb").read(), password=None)
    except (OSError, ValueError, TypeError) as e:
        raise SecError("%s: not an unencrypted OpenSSH private key (%s)" % (path, e))
    if not isinstance(k, ed25519.Ed25519PrivateKey):
        raise SecError("%s: not an ed25519 key" % path)
    pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return k, pub


def keyline(pub):
    """A key as OpenSSH writes it: "ssh-ed25519 AAAA..."."""
    return "ssh-ed25519 " + base64.b64encode(_string(b"ssh-ed25519") + _string(pub)).decode()


def parse_keyline(line):
    """The 32 key bytes of "ssh-ed25519 AAAA... [comment]", or None."""
    w = line.split()
    if len(w) < 2 or w[0] != "ssh-ed25519":
        return None
    try:
        b = base64.b64decode(w[1])
    except ValueError:
        return None
    if len(b) != 51 or b[:19] != _string(b"ssh-ed25519") + struct.pack(">I", 32):
        return None
    return b[19:]


def known_hosts_file():
    p = os.environ.get("HM9P_KNOWN_HOSTS")
    if p:
        return p
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "hamnix-micro", "known_hosts")


def check_known(addr, pub, path=None, expect=None, say=None):
    """The server's key for the address dialed, as ssh's client keeps host
    keys: known and equal, go on; known and different, SecError; not known,
    kept (trust on first use) and said.  `expect` (a key line): only that
    key is taken, and nothing is written."""
    if expect is not None:
        want = parse_keyline(expect)
        if want is None:
            raise SecError("the server's key given is not an ssh-ed25519 key line")
        if want != pub:
            raise SecError("the 9P server at %s has another key than the one given (it shows %s)" % (addr, keyline(pub)))
        return "given"
    path = path or known_hosts_file()
    lines = []
    try:
        lines = open(path).read().split("\n")
    except OSError:
        pass
    for l in lines:
        w = l.split(None, 1)
        if len(w) == 2 and w[0] == addr:
            if parse_keyline(w[1]) == pub:
                return "known"
            raise SecError("the 9P server's key has changed: %s shows %s, and %s holds another for it. "
                           "Somebody may be between you and it; if the server's key was changed on purpose, remove its line from that file"
                           % (addr, keyline(pub), path))
    os.makedirs(os.path.dirname(path) or ".", mode=0o700, exist_ok=True)
    with open(path, "a") as f:
        f.write("%s %s\n" % (addr, keyline(pub)))
    if say:
        say("the 9P server at %s is new here: its key %s is kept in %s" % (addr, keyline(pub), path))
    return "new"


# ---- the exchange, over a hm9p.Transport ----
class Sealed:
    """A transport's plain bytes, sealed in records on the way out and
    opened on the way in.  The interface of hm9p.Transport."""

    def __init__(self, tr, ktx, krx, h, peer_key=None):
        self.tr, self.ktx, self.krx, self.H, self.peer_key = tr, ktx, krx, h, peer_key
        self.ntx = self.nrx = 0
        self.pending = b""
        self.log = bytearray()
        self.proc = getattr(tr, "proc", None)
        self.dead = None

    def write(self, data):
        if self.dead:
            raise SecError(self.dead)
        out = b""
        for o in range(0, len(data), REC_MAX):
            if self.ntx >= 0xFFFFFFFF:
                self.dead = "the connection has sent its last record (2^32 - 1): it is ended"
                raise SecError(self.dead)
            out += seal(self.ktx, self.ntx, data[o:o + REC_MAX])
            self.ntx += 1
        self.tr.write(out)

    def _record(self, timeout):
        """One more record into pending; False on a timeout before its first byte."""
        if self.dead:
            raise SecError(self.dead)
        end = time.monotonic() + timeout
        while len(self.tr.pending) < 4:
            left = end - time.monotonic()
            if left <= 0 or not self.tr._fill(left):
                return False
        n = record_length(self.krx, self.nrx, self.tr.pending[:4])
        if not 1 <= n <= REC_MAX:
            self.dead = "a record's length did not make sense (changed, or not a record): the connection is ended"
            raise SecError(self.dead)
        try:
            rec = self.tr.read_exact(4 + n + TAG, max(end - time.monotonic(), 10.0))
            data = open_record(self.krx, self.nrx, rec)
        except SecError as e:
            self.dead = str(e)
            raise
        except hm9p.P9Error as e:
            if "closed" in str(e):
                # the peer ended in the middle of a record: nobody gets its bytes
                self.dead = "the connection ended in the middle of a record (cut short, or its length changed)"
                raise SecError(self.dead)
            raise
        self.nrx += 1
        self.pending += data
        self.log += data
        return True

    def _fill(self, timeout):
        return self._record(timeout)

    def read_exact(self, n, timeout=10.0):
        end = time.monotonic() + timeout
        while len(self.pending) < n:
            left = end - time.monotonic()
            if left <= 0 or not self._record(left):
                raise hm9p.P9Error("timeout: wanted %d bytes, have %d" % (n, len(self.pending)))
        d, self.pending = self.pending[:n], self.pending[n:]
        return d

    def read_until(self, marker, timeout=20.0):
        end = time.monotonic() + timeout
        while marker not in self.pending:
            left = end - time.monotonic()
            if left <= 0 or not self._record(left):
                raise hm9p.P9Error("timeout waiting for %r; last received: %r" % (marker, bytes(self.pending[-200:])))
        i = self.pending.index(marker) + len(marker)
        d, self.pending = self.pending[:i], self.pending[i:]
        return d

    def close(self):
        self.tr.close()

    @property
    def rfd(self):
        return self.tr.rfd

    @property
    def sock(self):
        return self.tr.sock


def wrap_client(tr, service, addr, known=None, expect=None, say=None, timeout=30.0, _secret=None):
    """The caller's half on a fresh connection: the hello, the server's
    answer checked (its signature, its key for `addr`), the keys.  service
    b"9" (a 9P server) or b"c" (cpu)."""
    ed25519, x25519, _, _, _, serialization, InvalidSignature = _crypto()
    sk = x25519.X25519PrivateKey.from_private_bytes(_secret) if _secret else x25519.X25519PrivateKey.generate()
    qc = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    tr.write(HELLO + service + qc)
    try:
        got = tr.read_exact(len(HELLO), timeout)
    except (hm9p.P9Error, OSError):
        got = bytes(tr.pending)
        tr.pending = b""
    if got != HELLO:
        if got.startswith(b"ERR "):
            try:
                got += tr.read_until(b"\n", 5)
            except hm9p.P9Error:
                pass
            raise SecError("the server at %s refused: %s" % (addr, got[4:].split(b"\n")[0].decode("latin-1")))
        raise SecError("the server at %s does not speak hamnix-9ps (encryption); --plaintext talks to it in the clear" % addr)
    try:
        rest = tr.read_exact(32 + 32 + 64, timeout)
    except hm9p.P9Error:
        raise SecError("the server at %s ended the encryption's exchange before its end" % addr)
    ks, qs, sig = rest[:32], rest[32:64], rest[64:]
    try:
        k = sk.exchange(x25519.X25519PublicKey.from_public_bytes(qs))
    except ValueError:
        k = b"\0" * 32                  # (OpenSSL refuses the all-zero result itself)
    if k == b"\0" * 32:
        raise SecError("the key exchange gave zero: the connection is ended")
    h = exchange_hash(service, ks, qc, qs, k)
    try:
        ed25519.Ed25519PublicKey.from_public_bytes(ks).verify(sig, h)
    except (InvalidSignature, ValueError):
        raise SecError("the server at %s did not sign the exchange with the key it shows: the connection is ended" % addr)
    check_known(addr, ks, known, expect, say)
    return Sealed(tr, derive(k, h, b"C"), derive(k, h, b"D"), h, ks)


def refuse_plain_9p(tr, first):
    """A plain 9P caller reached an encrypting listener: answer its
    Tversion with an Rerror that says so (Linux's client and old tools
    print it)."""
    msg = b"this server takes encrypted connections only (hamnix-9ps v1)"
    tag = first[5:7] if len(first) >= 7 else b"\xff\xff"
    body = struct.pack("<H", len(msg)) + msg
    try:
        tr.write(struct.pack("<IB", 7 + len(body), 107) + tag + body)
    except OSError:
        pass


def wrap_server(tr, key, services=b"9", timeout=60.0, _secret=None):
    """The called side's half: the hello taken, answered with this server's
    key and its signature over the exchange.  key: load_private()'s pair.
    Returns (Sealed, service)."""
    ed25519, x25519, _, _, _, serialization, _ = _crypto()
    try:
        first = tr.read_exact(len(HELLO), timeout)
    except hm9p.P9Error:
        first = bytes(tr.pending)
        tr.pending = b""
    if first != HELLO:
        if len(first) >= 5 and first[4] == 100:
            refuse_plain_9p(tr, first)
        raise SecError("a caller that does not speak hamnix-9ps (encryption) was refused")
    try:
        rest = tr.read_exact(1 + 32, timeout)
    except hm9p.P9Error:
        raise SecError("the caller ended the encryption's exchange before its end")
    service, qc = rest[:1], rest[1:]
    if service not in [services[i:i + 1] for i in range(len(services))]:
        tr.write(b"ERR this server does not offer that service\n")
        raise SecError("a caller asked for service %r" % service)
    priv, ks = key
    sk = x25519.X25519PrivateKey.from_private_bytes(_secret) if _secret else x25519.X25519PrivateKey.generate()
    qs = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    try:
        k = sk.exchange(x25519.X25519PublicKey.from_public_bytes(qc))
    except ValueError:
        k = b"\0" * 32
    if k == b"\0" * 32:
        tr.write(b"ERR the key exchange gave zero\n")
        raise SecError("the key exchange gave zero: the connection is ended")
    h = exchange_hash(service, ks, qc, qs, k)
    tr.write(HELLO + ks + qs + priv.sign(h))
    return Sealed(tr, derive(k, h, b"D"), derive(k, h, b"C"), h, None), service
