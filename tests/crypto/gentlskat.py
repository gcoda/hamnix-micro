#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""gentlskat.py OUT.ad -- writes lib/tls/tlskat.ad, the known-answer tests
of what TLS 1.3 adds to lib/crypto.

Published vectors where there are some (FIPS 197 AES, RFC 8439 2.8.2
ChaCha20-Poly1305, RFC 4231 HMAC-SHA-256, RFC 5869 HKDF, FIPS 180 SHA-384);
the rest made here from fixed seeds and checked with Python's
`cryptography` (OpenSSL): AES-GCM of many lengths, ECDSA P-256 and P-384
and RSA (PKCS#1 v1.5 and PSS, 2048 to 4096 bits) signatures, each with a
changed copy that must fail.  The same run writes the same file.  The output is committed, so the build needs neither this script nor
`cryptography`."""
import hashlib, hmac, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305

L = []
w = L.append
def s(b):
    if isinstance(b, str):
        b = bytes.fromhex(b)
    if not b:
        return '""'
    out = []
    for i in range(0, len(b), 40):
        out.append('"' + ''.join('\\x%02x' % c for c in b[i:i + 40]) + '"')
    return "(" + "\n            ".join(out) + ")"
def pat(n, k=1):
    return bytes(((i * 31 + 7 * k) ^ (i >> 3)) & 255 for i in range(n))

def chk(cond, what):
    w("    _check(%s, \"%s\")" % (cond, what))

def sym():
    # FIPS 197 C.1 and C.3
    w("    blk: Array[16, uint8]")
    for key, ct, what in (("000102030405060708090a0b0c0d0e0f", "69c4e0d86a7b0430d8cdb78070b4c55a", "AES-128 block (FIPS 197 C.1)"),
                          ("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f", "8ea2b7ca516745bfeafc49904b496089", "AES-256 block (FIPS 197 C.3)")):
        w("    aes_gcm_init(&g, %s, %d)" % (s(key), len(key) // 2))
        w("    _cpy(&blk[0], %s, 16)" % s("00112233445566778899aabbccddeeff"))
        w("    aes_encrypt_block(&g, &blk[0])")
        chk("_eq(&blk[0], %s, 16)" % s(ct), what)
    # GCM: NIST's test case 4 (gcm-revised-spec), then lengths 0..70 hashed
    k = bytes.fromhex("feffe9928665731c6d6a8f9467308308")
    iv = bytes.fromhex("cafebabefacedbaddecaf888")
    p = bytes.fromhex("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b39")
    a = bytes.fromhex("feedfacedeadbeeffeedfacedeadbeefabaddad2")
    ct = AESGCM(k).encrypt(iv, p, a)
    assert ct.hex().endswith("5bc94fbc3221a5db94fae95ae7121a47")
    w("    aes_gcm_init(&g, %s, 16)" % s(k))
    w("    _cpy(&big[0], %s, %d)" % (s(p), len(p)))
    w("    aes_gcm_seal(&g, %s, %s, %d, &big[0], %d, &tag[0])" % (s(iv), s(a), len(a), len(p)))
    chk("_eq(&big[0], %s, %d) & _eq(&tag[0], %s, 16)" % (s(ct[:-16]), len(p), s(ct[-16:])), "AES-128-GCM (McGrew and Viega's test case 4)")
    chk("cast[uint32](aes_gcm_open(&g, %s, %s, %d, &big[0], %d, &tag[0]) == 0) & _eq(&big[0], %s, %d)" % (s(iv), s(a), len(a), len(p), s(p), len(p)), "AES-128-GCM open")
    w("    big[7] = big[7] ^ 0x10")
    chk("cast[uint32](aes_gcm_open(&g, %s, %s, %d, &big[0], %d, &tag[0]) == -1)" % (s(iv), s(a), len(a), len(p)), "AES-128-GCM: a changed text is refused")
    # every length 0..70 with a 5-byte header as TLS has it: the tags and texts hashed
    k = pat(16, 3)
    iv = pat(12, 4)
    a = pat(5, 5)
    hsum = hashlib.sha256()
    for n in range(71):
        c = AESGCM(k).encrypt(iv, pat(n, 6), a)
        hsum.update(c)
    w("    aes_gcm_init(&g, %s, 16)" % s(k))
    w("    sha256_init(&h)")
    w("    n: uint32 = 0")
    w("    while n <= 70:")
    w("        _cpy(&big[0], %s, n)" % s(pat(70, 6)))
    w("        aes_gcm_seal(&g, %s, %s, 5, &big[0], cast[uint64](n), &big[n])" % (s(iv), s(a)))
    w("        sha256_update(&h, &big[0], cast[uint64](n + 16))")
    w("        n = n + 1")
    w("    sha256_final(&h, &out[0])")
    chk("_eq(&out[0], %s, 32)" % s(hsum.digest()), "AES-128-GCM of every length 0..70")
    # RFC 8439 2.8.2
    k = bytes(range(0x80, 0xa0))
    iv = bytes.fromhex("070000004041424344454647")
    a = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
    p = b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen would be it."
    ct = ChaCha20Poly1305(k).encrypt(iv, p, a)
    assert ct.hex().endswith("1ae10b594f09e26a7e902ecbd0600691")
    w("    _cpy(&big[0], %s, %d)" % (s(p), len(p)))
    w("    ccp_ietf_seal(%s, %s, %s, %d, &big[0], %d, &tag[0])" % (s(k), s(iv), s(a), len(a), len(p)))
    chk("_eq(&big[0], %s, %d) & _eq(&tag[0], %s, 16)" % (s(ct[:-16]), len(p), s(ct[-16:])), "ChaCha20-Poly1305 (RFC 8439 2.8.2)")
    chk("cast[uint32](ccp_ietf_open(%s, %s, %s, %d, &big[0], %d, &tag[0]) == 0) & _eq(&big[0], %s, %d)" % (s(k), s(iv), s(a), len(a), len(p), s(p), len(p)), "ChaCha20-Poly1305 open")
    w("    tag[3] = tag[3] ^ 1")
    chk("cast[uint32](ccp_ietf_open(%s, %s, %s, %d, &big[0], %d, &tag[0]) == -1)" % (s(k), s(iv), s(a), len(a), len(p)), "ChaCha20-Poly1305: a changed tag is refused")
    k = pat(32, 7)
    hsum = hashlib.sha256()
    for n in range(71):
        hsum.update(ChaCha20Poly1305(k).encrypt(iv, pat(n, 6), pat(5, 5)))
    w("    sha256_init(&h)")
    w("    n = 0")
    w("    while n <= 70:")
    w("        _cpy(&big[0], %s, n)" % s(pat(70, 6)))
    w("        ccp_ietf_seal(%s, %s, %s, 5, &big[0], cast[uint64](n), &big[n])" % (s(k), s(iv), s(pat(5, 5))))
    w("        sha256_update(&h, &big[0], cast[uint64](n + 16))")
    w("        n = n + 1")
    w("    sha256_final(&h, &out[0])")
    chk("_eq(&out[0], %s, 32)" % s(hsum.digest()), "ChaCha20-Poly1305 of every length 0..70")
    # SHA-384
    for m in (b"abc", pat(1000, 8)):
        w("    sha384_init(&h5)")
        w("    sha512_update(&h5, %s, %d)" % (s(m), len(m)))
        w("    sha384_final(&h5, &out[0])")
        chk("_eq(&out[0], %s, 48)" % s(hashlib.sha384(m).digest()), "SHA-384 of %d bytes" % len(m))
    # RFC 4231 test 2, and a key longer than a block (test 6)
    for key, m, mac, what in ((b"Jefe", b"what do ya want for nothing?", "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843", "RFC 4231 2"),
                              (b"\xaa" * 131, b"Test Using Larger Than Block-Size Key - Hash Key First", "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54", "RFC 4231 6")):
        w("    hmac_sha256(&out[0], %s, %d, %s, %d)" % (s(key), len(key), s(m), len(m)))
        chk("_eq(&out[0], %s, 32)" % s(mac), "HMAC-SHA-256 (%s)" % what)
    # RFC 5869 A.1
    w("    hkdf_extract(&out[0], %s, 13, %s, 22)" % (s("000102030405060708090a0b0c"), s("0b" * 22)))
    chk("_eq(&out[0], %s, 32)" % s("077709362c2e32df0ddc3f0dc47bba6390b6c73bb50f9c3122ec844ad7c2b3e5"), "HKDF-Extract (RFC 5869 A.1)")
    w("    hkdf_expand(&big[0], 42, &out[0], %s, 10)" % s("f0f1f2f3f4f5f6f7f8f9"))
    chk("_eq(&big[0], %s, 42)" % s("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865"), "HKDF-Expand (RFC 5869 A.1)")

# Deterministic keys and signatures, so that running this again writes the
# same file: RSA primes from a seeded search, PSS with a fixed salt, ECDSA
# with a nonce from the key and digest (RFC 6979's idea, not its exact
# construction); every signature is then checked by OpenSSL.
def _prime(bits, seed):
    import random
    r = random.Random(seed)
    def mr(n):
        if n % 2 == 0:
            return False
        for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
            if n % p == 0:
                return n == p
        d, k = n - 1, 0
        while d % 2 == 0:
            d //= 2
            k += 1
        for _ in range(24):
            x = pow(r.randrange(2, n - 1), d, n)
            if x in (1, n - 1):
                continue
            for _ in range(k - 1):
                x = x * x % n
                if x == n - 1:
                    break
            else:
                return False
        return True
    while True:
        c = r.getrandbits(bits) | (3 << (bits - 2)) | 1
        if c % 65537 != 1 and mr(c):
            return c


def _rsa_key(bits, seed):
    from cryptography.hazmat.primitives.asymmetric import rsa
    p = _prime((bits + 1) // 2, seed)
    q = _prime(bits // 2, seed + 1000)
    assert (p * q).bit_length() == bits
    n = p * q
    d = pow(65537, -1, (p - 1) * (q - 1))
    pn = rsa.RSAPublicNumbers(65537, n)
    return rsa.RSAPrivateNumbers(p, q, d, d % (p - 1), d % (q - 1), pow(q, -1, p), pn).private_key(), n, d


def _mgf1(h, seed, n):
    out = b""
    c = 0
    while len(out) < n:
        out += h(seed + c.to_bytes(4, "big")).digest()
        c += 1
    return out[:n]


def _pss_sign(n, d, h, dg, salt):
    modbits = n.bit_length()
    embits = modbits - 1
    emlen = (embits + 7) // 8
    hl = len(dg)
    hh = h(b"\0" * 8 + dg + salt).digest()
    db = b"\0" * (emlen - len(salt) - hl - 2) + b"\x01" + salt
    m = bytes(a ^ b for a, b in zip(db, _mgf1(h, hh, emlen - hl - 1)))
    m = bytes([m[0] & (0xFF >> (8 * emlen - embits))]) + m[1:]
    em = int.from_bytes(m + hh + b"\xbc", "big")
    return pow(em, d, n).to_bytes((modbits + 7) // 8, "big")


def _pkcs1_sign(n, d, prefix, dg):
    k = (n.bit_length() + 7) // 8
    t = prefix + dg
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")


def _ec_sign(curve, priv, dg):
    # affine arithmetic on y^2 = x^3 - 3x + b over p, with Python's integers
    from cryptography.hazmat.primitives.asymmetric import ec
    P = {"P-256": 2**256 - 2**224 + 2**192 + 2**96 - 1, "P-384": 2**384 - 2**128 - 2**96 + 2**32 - 1}[curve]
    N = {"P-256": 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551,
         "P-384": 0xffffffffffffffffffffffffffffffffffffffffffffffffc7634d81f4372ddf581a0db248b0a77aecec196accc52973}[curve]
    c = ec.SECP256R1() if curve == "P-256" else ec.SECP384R1()
    g = ec.derive_private_key(1, c).public_key().public_numbers()
    G = (g.x, g.y)

    def add(a, b):
        if a is None:
            return b
        if b is None:
            return a
        if a[0] == b[0] and (a[1] + b[1]) % P == 0:
            return None
        if a == b:
            l = (3 * a[0] * a[0] - 3) * pow(2 * a[1], -1, P) % P
        else:
            l = (b[1] - a[1]) * pow(b[0] - a[0], -1, P) % P
        x = (l * l - a[0] - b[0]) % P
        return (x, (l * (a[0] - x) - a[1]) % P)

    def mul(k, pt):
        r = None
        while k:
            if k & 1:
                r = add(r, pt)
            pt = add(pt, pt)
            k >>= 1
        return r
    nb = (N.bit_length() + 7) // 8
    e = int.from_bytes(dg[:nb], "big") % N
    k = int.from_bytes(hashlib.sha512(priv.to_bytes(nb, "big") + dg).digest(), "big") % (N - 1) + 1
    r = mul(k, G)[0] % N
    s_ = pow(k, -1, N) * (e + r * priv) % N
    def der_int(v):
        b = v.to_bytes((v.bit_length() + 8) // 8, "big")
        return b"\x02" + bytes([len(b)]) + b
    body = der_int(r) + der_int(s_)
    return (b"\x30\x81" + bytes([len(body)]) if len(body) > 127 else b"\x30" + bytes([len(body)])) + body


def sigs():
    from cryptography.hazmat.primitives.asymmetric import ec, padding, utils
    from cryptography.hazmat.primitives import hashes, serialization
    MORE.append("from lib.crypto.rsa import rsa_verify, RSA_PKCS1, RSA_PSS, HASH_SHA256, HASH_SHA384, HASH_SHA512\n")
    MORE.append("from lib.crypto.ecdsa import ecdsa_verify_der, EC_P256, EC_P384\n")
    w("    sig: Array[600, uint8]")
    HS = {"sha256": (hashes.SHA256(), hashlib.sha256, "HASH_SHA256", "3031300d060960864801650304020105000420"),
          "sha384": (hashes.SHA384(), hashlib.sha384, "HASH_SHA384", "3041300d060960864801650304020205000430"),
          "sha512": (hashes.SHA512(), hashlib.sha512, "HASH_SHA512", "3051300d060960864801650304020305000440")}
    for curve, cname, scal, hn in (("P-256", "EC_P256", 0x1234567890abcdef1122334455667788 ** 2, "sha256"),
                                   ("P-384", "EC_P384", 0xfedcba0987654321 ** 5, "sha384"),
                                   ("P-256", "EC_P256", 77777, "sha384"),
                                   ("P-384", "EC_P384", 31337 ** 9, "sha256")):
        key = ec.derive_private_key(scal, ec.SECP256R1() if curve == "P-256" else ec.SECP384R1())
        pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        msg = pat(100, scal & 255)
        dg = HS[hn][1](msg).digest()
        sg = _ec_sign(curve, scal, dg)
        key.public_key().verify(sg, msg, ec.ECDSA(HS[hn][0]))
        what = "ECDSA %s with %s" % (curve, hn.upper().replace("SHA", "SHA-"))
        w("    _cpy(&sig[0], %s, %d)" % (s(sg), len(sg)))
        chk("ecdsa_verify_der(%s, %s, %d, %s, %d, &sig[0], %d)" % (cname, s(pub), len(pub), s(dg), len(dg), len(sg)), what + " verifies")
        w("    sig[%d] = sig[%d] ^ 0x40" % (len(sg) - 3, len(sg) - 3))
        chk("1 - ecdsa_verify_der(%s, %s, %d, %s, %d, &sig[0], %d)" % (cname, s(pub), len(pub), s(dg), len(dg), len(sg)), what + ": a changed signature is refused")
        w("    sig[%d] = sig[%d] ^ 0x40" % (len(sg) - 3, len(sg) - 3))
        bad = bytearray(dg)
        bad[0] ^= 1
        chk("1 - ecdsa_verify_der(%s, %s, %d, %s, %d, &sig[0], %d)" % (cname, s(pub), len(pub), s(bytes(bad)), len(dg), len(sg)), what + ": another digest is refused")
    for bits, kind, hn in ((2048, "PKCS1", "sha256"), (2048, "PSS", "sha256"), (4096, "PKCS1", "sha384"), (4096, "PSS", "sha512"), (2049, "PSS", "sha384"), (3072, "PKCS1", "sha512")):
        key, nn, d = _rsa_key(bits, bits)          # 2049: PSS's emLen one short of the key's length
        n = nn.to_bytes((nn.bit_length() + 7) // 8, "big")
        msg = pat(77, bits & 255)
        dg = HS[hn][1](msg).digest()
        if kind == "PSS":
            sg = _pss_sign(nn, d, HS[hn][1], dg, hashlib.sha512(b"salt" + msg).digest()[:len(dg)])
            pad = padding.PSS(mgf=padding.MGF1(HS[hn][0]), salt_length=len(dg))
        else:
            sg = _pkcs1_sign(nn, d, bytes.fromhex(HS[hn][3]), dg)
            pad = padding.PKCS1v15()
        key.public_key().verify(sg, msg, pad, HS[hn][0])
        what = "RSA-%d %s with %s" % (nn.bit_length(), "PKCS#1 v1.5" if kind == "PKCS1" else "PSS", hn.upper().replace("SHA", "SHA-"))
        w("    _cpy(&sig[0], %s, %d)" % (s(sg), len(sg)))
        args = "RSA_%s, %s, %s, %d, \"\\x01\\x00\\x01\", 3, %s, &sig[0], %d" % (kind, HS[hn][2], s(n), len(n), s(dg), len(sg))
        chk("rsa_verify(%s)" % args, what + " verifies")
        w("    sig[%d] = sig[%d] ^ 0x01" % (len(sg) // 2, len(sg) // 2))
        chk("1 - rsa_verify(%s)" % args, what + ": a changed signature is refused")
        w("    sig[%d] = sig[%d] ^ 0x01" % (len(sg) // 2, len(sg) // 2))
        other = "RSA_PSS" if kind == "PKCS1" else "RSA_PKCS1"
        chk("1 - rsa_verify(%s)" % args.replace("RSA_" + kind, other, 1), what + ": the other padding is refused")

HEAD = '''# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Hamnix Micro -- known-answer tests of what TLS adds to lib/crypto
# (generated by tests/crypto/gentlskat.py; do not edit).
#
# FIPS 197 AES, AES-GCM, RFC 8439 2.8.2 ChaCha20-Poly1305, SHA-384, RFC
# 4231 HMAC-SHA-256, RFC 5869 HKDF, ECDSA P-256 and P-384, RSA PKCS#1 v1.5
# and PSS (2048 to 4096 bits).  tls_kat_run() prints one line
# per check and returns the failures; it runs on the PC
# (tests/crypto/host.sh) and in the emulators (`cryptotest`).

from lib.crypto.sha2 import Sha256, Sha512, sha256_init, sha256_update, sha256_final, sha384_init, sha384_final, sha512_update, sha256
from lib.crypto.aes import AesGcm, aes_gcm_init, aes_gcm_seal, aes_gcm_open, aes_encrypt_block
from lib.crypto.chacha import ccp_ietf_seal, ccp_ietf_open
from lib.crypto.hkdf import hmac_sha256, hkdf_extract, hkdf_expand
%(more)s
extern def sys_write(fd: int32, buf: Ptr[uint8], count: uint64) -> int64

_fails: int32 = 0
g: AesGcm


def _say(s: Ptr[uint8]):
    n: uint64 = 0
    while s[n] != 0:
        n = n + 1
    sys_write(1, s, n)


def _eq(a: Ptr[uint8], b: Ptr[uint8], n: uint64) -> uint32:
    i: uint64 = 0
    while i < n:
        if a[i] != b[i]:
            return 0
        i = i + 1
    return 1


def _cpy(d: Ptr[uint8], s: Ptr[uint8], n: uint32):
    i: uint32 = 0
    while i < n:
        d[i] = s[i]
        i = i + 1


def _check(ok: uint32, what: Ptr[uint8]):
    if ok != 0:
        _say("kat: ok: ")
    else:
        _say("kat: FAIL: ")
        _fails = _fails + 1
    _say(what)
    _say("\\n")

'''
MORE = []
BODY = [sigs]
def main():
    global L
    w("def tls_kat_run() -> int32:")
    w("    _fails = 0")
    w("    out: Array[64, uint8]")
    w("    tag: Array[16, uint8]")
    w("    big: Array[1200, uint8]")
    w("    h: Sha256")
    w("    h5: Sha512")
    sym()
    for f in BODY:
        f()
    w("    return _fails")
    open(sys.argv[1], "w").write(HEAD % {"more": "".join(MORE)} + "\n" + "\n".join(L) + "\n")

if __name__ == "__main__":
    main()
