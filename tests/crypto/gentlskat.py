#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""gentlskat.py OUT.ad -- writes lib/tls/tlskat.ad, the known-answer tests
of what TLS 1.3 adds to lib/crypto and of lib/tls itself.

Published vectors where there are some (FIPS 197 AES, RFC 8439 2.8.2
ChaCha20-Poly1305, RFC 4231 HMAC-SHA-256, RFC 5869 HKDF, FIPS 180 SHA-384,
RFC 8448 3 "Simple 1-RTT Handshake": the key schedule, the server's
encrypted flight, the server's RSA-PSS CertificateVerify and Finished);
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

# RFC 8448 section 3, "Simple 1-RTT Handshake": the values of the trace this
# test uses (the trace's own names in comments where they differ).
RFC8448 = {
    "cpriv": "49af42ba7f7994852d713ef2784bcbcaa7911de26adc5642cb634540e7ea5005",
    "spub": "c9828876112095fe66762bdbf7c672e156d6cc253b833df1dd69b1b04e751f0f",
    "ch": "010000c00303cb34ecb1e78163ba1c38c6dacb196a6dffa21a8d9912ec18a2ef6283024dece7000006130113031302010000910000000b0009000006736572766572ff01000100000a00140012001d0017001800190100010101020103010400230000003300260024001d002099381de560e4bd43d23d8e435a7dbafeb3c06e51c13cae4d5413691e529aaf2c002b0003020304000d0020001e040305030603020308040805080604010501060102010402050206020202002d00020101001c00024001",
    "sh": "020000560303a6af06a4121860dc5e6e60249cd34c95930c8ac5cb1434dac155772ed3e2692800130100002e00330024001d0020c9828876112095fe66762bdbf7c672e156d6cc253b833df1dd69b1b04e751f0f002b00020304",
    "early": "33ad0a1c607ec03b09e6cd9893680ce210adf300aa1f2660e1b22e10f170f92a",
    "derived": "6f2615a108c702c5678f54fc9dbab69716c076189c48250cebeac3576c3611ba",
    "ecdhe": "8bd4054fb55b9d63fdfbacf9f04b9f0d35e6d63f537563efd46272900f89492d",
    "hs": "1dc826e93606aa6fdc0aadc12f741b01046aa6b99f691ed221a9f0ca043fbeac",
    "th_hs": "860c06edc07858ee8e78f0e7428c58edd6b43f2ca3e6e95f02ed063cf0e1cad8",
    "chs": "b3eddb126e067f35a780b3abf45e2d8f3b1a950738f52e9600746a0e27a55a21",
    "shs": "b67b7d690cc16c4e75e54213cb2d37b4e9c912bcded9105d42befd59d391ad38",
    "master": "18df06843d13a08bf2a449844c5f8a478001bc4d4c627984d5a41da8d0402919",
    "skey": "3fce516009c21727d0f2e4e86ee403bc",
    "siv": "5d313eb2671276ee13000b30",
    "ee": "080000240022000a00140012001d00170018001901000101010201030104001c0002400100000000",
    "cert": "0b0001b9000001b50001b0308201ac30820115a003020102020102300d06092a864886f70d01010b0500300e310c300a06035504031303727361301e170d3136303733303031323335395a170d3236303733303031323335395a300e310c300a0603550403130372736130819f300d06092a864886f70d010101050003818d0030818902818100b4bb498f8279303d980836399b36c6988c0c68de55e1bdb826d3901a2461eafd2de49a91d015abbc9a95137ace6c1af19eaa6af98c7ced43120998e187a80ee0ccb0524b1b018c3e0b63264d449a6d38e22a5fda430846748030530ef0461c8ca9d9efbfae8ea6d1d03e2bd193eff0ab9a8002c47428a6d35a8d88d79f7f1e3f0203010001a31a301830090603551d1304023000300b0603551d0f0404030205a0300d06092a864886f70d01010b05000381810085aad2a0e5b9276b908c65f73a7267170618a54c5f8a7b337d2df7a594365417f2eae8f8a58c8f8172f9319cf36b7fd6c55b80f21a03015156726096fd335e5e67f2dbf102702e608ccae6bec1fc63a42a99be5c3eb7107c3c54e9b9eb2bd5203b1c3b84e0a8b2f759409ba3eac9d91d402dcc0cc8f8961229ac9187b42b4de10000",
    "cv": "0f000084080400805a747c5d88fa9bd2e55ab085a61015b7211f824cd484145ab3ff52f1fda8477b0b7abc90db78e2d33a5c141a078653fa6bef780c5ea248eeaaa785c4f394cab6d30bbe8d4859ee511f602957b15411ac027671459e46445c9ea58c181e818e95b8c3fb0bf3278409d3be152a3da5043e063dda65cdf5aea20d53dfacd42f74f3",
    "sfin": "9b9b141d906337fbd2cbdce71df4deda4ab42c309572cb7fffee5454b78f0718",
    "sflight": "080000240022000a00140012001d00170018001901000101010201030104001c00024001000000000b0001b9000001b50001b0308201ac30820115a003020102020102300d06092a864886f70d01010b0500300e310c300a06035504031303727361301e170d3136303733303031323335395a170d3236303733303031323335395a300e310c300a0603550403130372736130819f300d06092a864886f70d010101050003818d0030818902818100b4bb498f8279303d980836399b36c6988c0c68de55e1bdb826d3901a2461eafd2de49a91d015abbc9a95137ace6c1af19eaa6af98c7ced43120998e187a80ee0ccb0524b1b018c3e0b63264d449a6d38e22a5fda430846748030530ef0461c8ca9d9efbfae8ea6d1d03e2bd193eff0ab9a8002c47428a6d35a8d88d79f7f1e3f0203010001a31a301830090603551d1304023000300b0603551d0f0404030205a0300d06092a864886f70d01010b05000381810085aad2a0e5b9276b908c65f73a7267170618a54c5f8a7b337d2df7a594365417f2eae8f8a58c8f8172f9319cf36b7fd6c55b80f21a03015156726096fd335e5e67f2dbf102702e608ccae6bec1fc63a42a99be5c3eb7107c3c54e9b9eb2bd5203b1c3b84e0a8b2f759409ba3eac9d91d402dcc0cc8f8961229ac9187b42b4de100000f000084080400805a747c5d88fa9bd2e55ab085a61015b7211f824cd484145ab3ff52f1fda8477b0b7abc90db78e2d33a5c141a078653fa6bef780c5ea248eeaaa785c4f394cab6d30bbe8d4859ee511f602957b15411ac027671459e46445c9ea58c181e818e95b8c3fb0bf3278409d3be152a3da5043e063dda65cdf5aea20d53dfacd42f74f3140000209b9b141d906337fbd2cbdce71df4deda4ab42c309572cb7fffee5454b78f0718",
    "srec": "17030302a2d1ff334a56f5bff6594a07cc87b580233f500f45e489e7f33af35edf7869fcf40aa40aa2b8ea73f848a7ca07612ef9f945cb960b4068905123ea78b111b429ba9191cd05d2a389280f526134aadc7fc78c4b729df828b5ecf7b13bd9aefb0e57f271585b8ea9bb355c7c79020716cfb9b1183ef3ab20e37d57a6b9d7477609aee6e122a4cf51427325250c7d0e509289444c9b3a648f1d71035d2ed65b0e3cdd0cbae8bf2d0b227812cbb360987255cc744110c453baa4fcd610928d809810e4b7ed1a8fd991f06aa6248204797e36a6a73b70a2559c09ead686945ba246ab66e5edd8044b4c6de3fcf2a89441ac66272fd8fb330ef8190579b3684596c960bd596eea520a56a8d650f563aad27409960dca63d3e688611ea5e22f4415cf9538d51a200c27034272968a264ed6540c84838d89f72c24461aad6d26f59ecaba9acbbb317b66d902f4f292a36ac1b639c637ce343117b659622245317b49eeda0c6258f100d7d961ffb138647e92ea330faeea6dfa31c7a84dc3bd7e1b7a6c7178af36879018e3f252107f243d243dc7339d5684c8b0378bf30244da8c87c843f5e56eb4c5e8280a2b48052cf93b16499a66db7cca71e4599426f7d461e66f99882bd89fc50800becca62d6c74116dbd2972fda1fa80f85df881edbe5a37668936b335583b599186dc5c6918a396fa48a181d6b6fa4f9d62d513afbb992f2b992f67f8afe67f76913fa388cb5630c8ca01e0c65d11c66a1e2ac4c85977b7c7a6999bbf10dc35ae69f5515614636c0b9b68c19ed2e31c0b3b66763038ebba42f3b38edc0399f3a9f23faa63978c317fc9fa66a73f60f0504de93b5b845e275592c12335ee340bbc4fddd502784016e4b3be7ef04dda49f4b440a30cb5d2af939828fd4ae3794e44f94df5a631ede42c1719bfdabf0253fe5175be898e750edc53370d2b",
    "th_ap": "9608102a0f1ccc6db6250b7b7e417b1a000eaada3daae4777a7686c9ff83df13",
    "cap": "9e40646ce79a7f9dc05af8889bce6552875afa0b06df0087f792ebb7c17504a5",
    "sap": "a11af9f05531f856ad47116b45a950328204b4f44bfb6b3a4b4f1f3fcb631643",
    "cfin": "a8ec436d677634ae525ac1fcebe11a039ec17694fac6e98527b642f2edd5ce61",
    "ckey": "17422dda596ed5d9acd890e3c63f5051",
    "civ": "5b78923dee08579033e523d9",
    "nstrec": "17030300de3a6b8f90414a97d6959c3487680de5134a2b240e6cffac116e95d41d6af8f6b580dcf3d11d63c758db289a015940252f55713e061dc13e078891a38efbcf5753ad8ef170ad3c7353d16d9da773b9ca7f2b9fa1b6c0d4a3d03f75e09c30ba1e62972ac46f75f7b981be63439b2999ce13064615139891d5e4c5b406f16e3fc181a77ca475840025db2f0a77f81b5ab05b94c01346755f69232c86519d86cbeeac87aac347d143f9605d64f650db4d023e70e952ca49fe5137121c74bc2697687e248746d6df353005f3bce18696129c8153556b3b6c6779b37bf15985684f",
    "nst": "040000c90000001efad6aac502000000b22c035d829359ee5ff7af4ec900000000262a6494dc486d2c8a34cb33fa90bf1b0070ad3c498883c9367c09a2be785abc55cd226097a3a982117283f82a03a143efd3ff5dd36d64e861be7fd61d2827db279cce145077d454a3664d4e6da4d29ee03725a6a4dafcd0fc67d2aea70529513e3da2677fa5906c5b3f7d8f92f228bda40dda721470f9fbf297b5aea617646fac5c03272e970727c621a79141ef5f7de6505e5bfbc388e93343694093934ae4d3570008002a000400000400",
    "capp": "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f202122232425262728292a2b2c2d2e2f3031",
    "caprec": "1703030043a23f7054b62c94d0affafe8228ba55cbefacea42f914aa66bcab3f2b9819a8a5b46b395bd54a9a20441e2b62974e1f5a6292a2977014bd1e3deae63aeebb21694915e4",
    "sapp": "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f202122232425262728292a2b2c2d2e2f3031",
    "saprec": "17030300432e937e11ef4ac740e538ad36005fc4a46932fc3225d05f82aa1b36e30efaf97d90e6dffc602dcb501a59a8fcc49c4bf2e5f0a21c0047c2abf332540dd032e167c2955d",
    "skey_ap": "9f02283b6c9c07efc26bb9f2ac92e356",
    "siv_ap": "cf782b88dd83549aadf1e984",
}


def rfc8448():
    R = {k: bytes.fromhex(v) for k, v in RFC8448.items()}
    MORE.append("from lib.tls.tls import Tls, tls_set_suite, tls_keys, tls_open_record, tls_derive, tls_expand_label, tls_finished, tls_cv_verify\n")
    MORE.append("from lib.tls.x509 import Cert, x509_parse, KT_RSA\n")
    MORE.append("from lib.crypto.c25519 import x25519\n")
    sha = hashlib.sha256
    w("    sec: Array[32, uint8]")
    w("    d: Array[32, uint8]")
    w("    hs: Array[32, uint8]")
    w("    th: Array[32, uint8]")
    w("    zero: Array[32, uint8]")
    w("    k: uint32 = 0")
    w("    while k < 32:")
    w("        zero[k] = 0")
    w("        k = k + 1")
    w("    x25519(&out[0], %s, %s)" % (s(R["cpriv"]), s(R["spub"])))
    chk("_eq(&out[0], %s, 32)" % s(R["ecdhe"]), "RFC 8448: the client's X25519 shared secret")
    w("    hkdf_extract(&sec[0], &zero[0], 32, &zero[0], 32)")
    chk("_eq(&sec[0], %s, 32)" % s(R["early"]), "RFC 8448: the early secret")
    w("    tls_derive(&d[0], &sec[0], \"derived\", %s)" % s(sha(b"").digest()))
    chk("_eq(&d[0], %s, 32)" % s(R["derived"]), "RFC 8448: Derive-Secret(early, derived)")
    w("    hkdf_extract(&hs[0], &d[0], 32, &out[0], 32)")
    chk("_eq(&hs[0], %s, 32)" % s(R["hs"]), "RFC 8448: the handshake secret")
    th = sha(R["ch"] + R["sh"]).digest()
    assert th == R["th_hs"]
    w("    sha256_init(&h)")
    w("    sha256_update(&h, %s, %d)" % (s(R["ch"]), len(R["ch"])))
    w("    sha256_update(&h, %s, %d)" % (s(R["sh"]), len(R["sh"])))
    w("    sha256_final(&h, &th[0])")
    w("    tls_derive(&out[0], &hs[0], \"c hs traffic\", &th[0])")
    chk("_eq(&out[0], %s, 32)" % s(R["chs"]), "RFC 8448: the client handshake traffic secret")
    w("    tls_derive(&sec[0], &hs[0], \"s hs traffic\", &th[0])")
    chk("_eq(&sec[0], %s, 32)" % s(R["shs"]), "RFC 8448: the server handshake traffic secret")
    w("    tls_set_suite(&kt, 0x1301)")
    w("    tls_keys(&kt, 0, &sec[0])")
    chk("_eq(&kt.rkey[0], %s, 16) & _eq(&kt.riv[0], %s, 12)" % (s(R["skey"]), s(R["siv"])), "RFC 8448: the server's handshake key and iv")
    rec = R["srec"]
    w("    _cpy(&kt.rec[0], %s, %d)" % (s(rec), len(rec)))
    w("    n = cast[uint32](tls_open_record(&kt, &kt.rec[0], %d))" % (len(rec) - 5))
    chk("cast[uint32](n == %d) & _eq(&kt.rec[5], %s, %d) & cast[uint32](kt.rec[5 + %d] == 22)" % (len(R["sflight"]), s(R["sflight"]), len(R["sflight"]), len(R["sflight"])),
        "RFC 8448: the server's encrypted flight opened (EncryptedExtensions, Certificate, CertificateVerify, Finished)")
    # the Certificate's one certificate, and the CertificateVerify by its RSA key
    cert = R["cert"]
    cl = int.from_bytes(cert[8:11], "big")
    w("    _cpy(&big[0], &kt.rec[5 + %d], %d)" % (len(R["ee"]) + 11, cl))
    chk("cast[uint32](x509_parse(&kc, &big[0], %d) == 0) & cast[uint32](kc.kt == KT_RSA)" % cl, "RFC 8448: the server's certificate read (RSA)")
    thc = sha(R["ch"] + R["sh"] + R["ee"] + R["cert"]).digest()
    cv = R["cv"]
    assert cv[4:6] == b"\x08\x04"
    w("    _cpy(&sig[0], %s, %d)" % (s(cv[8:]), len(cv) - 8))
    args = "0x0804, KT_RSA, &big[kc.k1_off], kc.k1_len, &big[kc.k2_off], kc.k2_len, %s, &sig[0], %d" % (s(thc), len(cv) - 8)
    chk("tls_cv_verify(%s)" % args, "RFC 8448: the server's CertificateVerify (rsa_pss_rsae_sha256) holds")
    w("    sig[9] = sig[9] ^ 0x80")
    chk("1 - tls_cv_verify(%s)" % args, "RFC 8448: ... and a changed one does not")
    thf = sha(R["ch"] + R["sh"] + R["ee"] + R["cert"] + R["cv"]).digest()
    w("    tls_finished(&out[0], &sec[0], %s)" % s(thf))
    chk("_eq(&out[0], %s, 32)" % s(R["sfin"]), "RFC 8448: the server's Finished")
    tha = sha(R["ch"] + R["sh"] + R["sflight"]).digest()
    assert tha == R["th_ap"]
    w("    tls_derive(&out[0], &hs[0], \"c hs traffic\", &th[0])")
    w("    tls_finished(&out[0], &out[0], %s)" % s(tha))
    chk("_eq(&out[0], %s, 32)" % s(R["cfin"]), "RFC 8448: the client's Finished")
    w("    tls_derive(&d[0], &hs[0], \"derived\", %s)" % s(sha(b"").digest()))
    w("    hkdf_extract(&sec[0], &d[0], 32, &zero[0], 32)")
    chk("_eq(&sec[0], %s, 32)" % s(R["master"]), "RFC 8448: the master secret")
    w("    tls_derive(&out[0], &sec[0], \"c ap traffic\", %s)" % s(tha))
    chk("_eq(&out[0], %s, 32)" % s(R["cap"]), "RFC 8448: the client application traffic secret")
    w("    tls_keys(&kt, 1, &out[0])")
    chk("_eq(&kt.wkey[0], %s, 16) & _eq(&kt.wiv[0], %s, 12)" % (s(R["ckey"]), s(R["civ"])), "RFC 8448: the client's application key and iv")
    w("    tls_keys(&kt, 0, &out[0])")
    rec = R["caprec"]
    w("    _cpy(&kt.rec[0], %s, %d)" % (s(rec), len(rec)))
    w("    n = cast[uint32](tls_open_record(&kt, &kt.rec[0], %d))" % (len(rec) - 5))
    chk("cast[uint32](n == %d) & _eq(&kt.rec[5], %s, %d) & cast[uint32](kt.rec[5 + %d] == 23)" % (len(R["capp"]), s(R["capp"]), len(R["capp"]), len(R["capp"])),
        "RFC 8448: the client's application data record opened")
    w("    tls_derive(&out[0], &sec[0], \"s ap traffic\", %s)" % s(tha))
    chk("_eq(&out[0], %s, 32)" % s(R["sap"]), "RFC 8448: the server application traffic secret")
    w("    tls_keys(&kt, 0, &out[0])")
    chk("_eq(&kt.rkey[0], %s, 16) & _eq(&kt.riv[0], %s, 12)" % (s(R["skey_ap"]), s(R["siv_ap"])), "RFC 8448: the server's application key and iv")
    for nm, pl, ty, what in (("nstrec", "nst", 22, "the NewSessionTicket record (record 0)"), ("saprec", "sapp", 23, "the server's application data (record 1)")):
        rec = R[nm]
        w("    _cpy(&kt.rec[0], %s, %d)" % (s(rec), len(rec)))
        w("    n = cast[uint32](tls_open_record(&kt, &kt.rec[0], %d))" % (len(rec) - 5))
        chk("cast[uint32](n == %d) & _eq(&kt.rec[5], %s, %d) & cast[uint32](kt.rec[5 + %d] == %d)" % (len(R[pl]), s(R[pl]), len(R[pl]), len(R[pl]), ty), "RFC 8448: " + what + " opened")
    w("    _cpy(&kt.rec[0], %s, %d)" % (s(R["saprec"]), len(R["saprec"])))
    chk("cast[uint32](tls_open_record(&kt, &kt.rec[0], %d) == -1)" % (len(R["saprec"]) - 5), "RFC 8448: a record played again (its number is past) does not open")


HEAD = '''# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# Hamnix Micro -- known-answer tests of what TLS adds to lib/crypto, and of
# lib/tls (generated by tests/crypto/gentlskat.py; do not edit).
#
# FIPS 197 AES, AES-GCM, RFC 8439 2.8.2 ChaCha20-Poly1305, SHA-384, RFC
# 4231 HMAC-SHA-256, RFC 5869 HKDF, ECDSA P-256 and P-384, RSA PKCS#1 v1.5
# and PSS (2048 and 4096 bits), and RFC 8448's 1-RTT handshake trace (the
# TLS 1.3 key schedule, the server's encrypted flight opened, its
# CertificateVerify and Finished checked).  tls_kat_run() prints one line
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
kt: Tls
kc: Cert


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
BODY = [sigs, rfc8448]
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
