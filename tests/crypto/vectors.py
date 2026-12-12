#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""vectors.py OUT.json -- the known-answer vectors of lib/crypto, each RFC
vector first checked against Python's `cryptography` (OpenSSL), and a few
more made with it (an OpenSSH chacha20-poly1305 packet, a long Ed25519
message, Poly1305 at every length up to 40).  tests/crypto/genkat.py turns
the file into lib/crypto/kat.ad."""
import hashlib, struct
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
from cryptography.hazmat.primitives.poly1305 import Poly1305
from cryptography.hazmat.primitives import serialization as ser
H=bytes.fromhex
def raw(k): return k.public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
def x25519(k,u): return X25519PrivateKey.from_private_bytes(k).exchange(X25519PublicKey.from_public_bytes(u))
# RFC 7748 5.2
v1=x25519(H("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4"),H("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c"))
assert v1.hex()=="c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552", v1.hex()
v2=x25519(H("4b66e9d4d1b4673c5ad22691957d6af5c11b6421e0ea01d42ca4169e7918ba0d"),H("e5210f12786811d3f4b7959d0538ae2c31dbe7106fc03c3efc4cd549c715a493"))
assert v2.hex()=="95cbde9476e8907d7aade45cb4b873f88b595a68799fa152e6f8f7647aac7957", v2.hex()
a=X25519PrivateKey.from_private_bytes(H("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a"))
assert raw(a.public_key()).hex()=="8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"
b=X25519PrivateKey.from_private_bytes(H("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb"))
assert raw(b.public_key()).hex()=="de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f"
assert a.exchange(b.public_key()).hex()=="4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"
# RFC 8032 7.1 tests 1-3
t=[("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60","","e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
   ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb","72","92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
   ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7","af82","6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a")]
ed=[]
for sk,m,sig in t:
    k=Ed25519PrivateKey.from_private_bytes(H(sk))
    s=k.sign(H(m)); assert s.hex()==sig
    ed.append((sk,raw(k.public_key()).hex(),m,sig))
# a longer one of our own
k=Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"hamnix kat").digest())
m=bytes(range(256))*2+b"x"
ed.append((hashlib.sha256(b"hamnix kat").hexdigest(), raw(k.public_key()).hex(), m.hex(), k.sign(m).hex()))
# RFC 8439 2.3.2 block, 2.5.2 poly
key=bytes(range(32))
blk=Cipher(algorithms.ChaCha20(key, struct.pack("<I",1)+H("000000090000004a00000000")),None).encryptor().update(bytes(64))
assert blk.hex().startswith("10f1e7e4d13b5915500fdd1fa32071c4"), blk.hex()
pk=H("85d6be7857556d337f4452fe42d506a80103808afb0db2fd4abff6af4149f51b")
tag=Poly1305.generate_tag(pk,b"Cryptographic Forum Research Group")
assert tag.hex()=="a8061dc1305136c6c22b8baf0c0127a9"
# poly1305 edge: lengths 0..40 with a fixed key, as one hash over all tags
pk2=hashlib.sha256(b"pk2").digest()
acc=b"".join(Poly1305.generate_tag(pk2,bytes((i*7)&255 for i in range(n))) for n in range(0,41))
polyall=hashlib.sha256(acc).hexdigest()
# chacha20-poly1305@openssh.com packet
K=hashlib.sha512(b"ssh key").digest()
seq=0x01020304
payload=bytes((i*13+5)&255 for i in range(57))
pkt=struct.pack(">I",len(payload))+payload
def cc(key,ctr,seq,data):
    return Cipher(algorithms.ChaCha20(key, struct.pack("<Q",ctr)+struct.pack(">Q",seq)),None).encryptor().update(data)
enc=cc(K[32:],0,seq,pkt[:4])+cc(K[:32],1,seq,pkt[4:])
polykey=cc(K[:32],0,seq,bytes(32))
sshpkt=enc+Poly1305.generate_tag(polykey,enc)
sha=[("616263","ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
     ("", hashlib.sha256(b"").hexdigest()),
     (b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq".hex(),"248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1")]
for m,h in sha: assert hashlib.sha256(H(m)).hexdigest()==h
s5=[("616263",hashlib.sha512(b"abc").hexdigest()),("",hashlib.sha512(b"").hexdigest()),
    (b"abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmnoijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu".hex(),"8e959b75dae313da8cf4f72814fc143f8f7779c6eb9f7fa17299aeadb6889018501d289e4900f7e4331b99dec4b5433ac7d329eeb6dd26545e96e55b874be909")]
for m,h in s5: assert hashlib.sha512(H(m)).hexdigest()==h
long1000=bytes((i*31+7)&255 for i in range(1000))
sha256_1000=hashlib.sha256(long1000).hexdigest(); sha512_1000=hashlib.sha512(long1000).hexdigest()
# x25519 iterated once from 9
k=u=(9).to_bytes(32,'little')
r=x25519(k,u); assert r.hex()=="422c8e7a6227d7bca1350b3e2bb7279f7897b87bb6854b783c60e80311ae3079"
# "hamnix-9ps v1" (docs/9p.md, "Encryption between machines"; lib/crypto/p9skdf.ad,
# tools/hm9psec.py): the exchange hash and the two keys from the exchange's
# values, computed here from the document's formulas with hashlib alone,
# and compared with the PC tool's functions.  Three exchanges: K with its
# top bit set (the mpint gets a zero byte in front), K with its top bit
# clear, K that starts with a zero byte (the mpint is shorter).  And a
# record: SSH's chacha20-poly1305 packet without padding.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import hm9psec
def sstr(b): return struct.pack(">I", len(b)) + b
def mpint(k):
    k = k.lstrip(b"\0")
    if k[0] & 0x80: k = b"\0" + k
    return sstr(k)
p9s = []
want = {"top": lambda k: k[0] & 0x80, "clear": lambda k: 0 < k[0] < 0x80, "zero": lambda k: k[0] == 0}
n = 0
for kind in ("top", "clear", "zero"):
    while True:
        n += 1
        cs = hashlib.sha256(b"p9s caller %d" % n).digest()
        ss = hashlib.sha256(b"p9s called %d" % n).digest()
        qc = raw(X25519PrivateKey.from_private_bytes(cs).public_key())
        qs = raw(X25519PrivateKey.from_private_bytes(ss).public_key())
        kk = x25519(cs, qs)
        assert kk == x25519(ss, qc)
        if want[kind](kk):
            break
    ks = raw(Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"p9s host %d" % n).digest()).public_key())
    svc = b"9" if kind != "clear" else b"c"
    hh = hashlib.sha256(sstr(b"hamnix-9ps v1") + sstr(svc) + sstr(ks) + sstr(qc) + sstr(qs) + mpint(kk)).digest()
    keys = []
    for letter in (b"C", b"D"):
        k1 = hashlib.sha256(mpint(kk) + hh + letter + hh).digest()
        keys.append(k1 + hashlib.sha256(mpint(kk) + hh + k1).digest())
    assert hm9psec.exchange_hash(svc, ks, qc, qs, kk) == hh
    assert hm9psec.derive(kk, hh, b"C") == keys[0] and hm9psec.derive(kk, hh, b"D") == keys[1]
    p9s.append(dict(kind=kind, service=svc[0], ks=ks.hex(), qc=qc.hex(), qs=qs.hex(), k=kk.hex(), h=hh.hex(), kcs=keys[0].hex(), ksc=keys[1].hex()))
# a record of 300 bytes, number 5, under the first exchange's caller key
rk = bytes.fromhex(p9s[0]["kcs"]); rseq = 5
rdata = bytes((i * 29 + 3) & 255 for i in range(300))
rpkt = struct.pack(">I", len(rdata)) + rdata
renc = cc(rk[32:], 0, rseq, rpkt[:4]) + cc(rk[:32], 1, rseq, rpkt[4:])
rec = renc + Poly1305.generate_tag(cc(rk[:32], 0, rseq, bytes(32)), renc)
assert hm9psec.seal(rk, rseq, rdata) == rec and hm9psec.open_record(rk, rseq, rec) == rdata
assert hm9psec.record_length(rk, rseq, rec[:4]) == 300
# ... and the PC tool's cipher against the OpenSSH packet above (a packet is a record with padding in it)
assert hm9psec.seal(K, seq, payload) == sshpkt and hm9psec.open_record(K, seq, sshpkt) == payload
import json
json.dump(dict(p9s=p9s, rec=dict(k=rk.hex(), seq=rseq, data=rdata.hex(), rec=rec.hex()),sha=sha,s5=s5,sha256_1000=sha256_1000,sha512_1000=sha512_1000,ed=ed,blk=blk.hex(),polyall=polyall,
  K=K.hex(),seq=seq,payload=payload.hex(),sshpkt=sshpkt.hex()),open(__import__("sys").argv[1],"w"))
print("vectors ok")
