#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""tlspki.py OUTDIR -- the certificates of the TLS test (tests/net/tls_test.py),
made fresh each run with Python's `cryptography`: two roots of the test's own
and a roots file with both (and text between them, as Mozilla's bundle has),
and a key, certificate and chain (NAME.key, .pem, .chain) for each server the test starts:

  ec      P-256 leaf <- RSA-2048 intermediate (pathlen 0) <- P-256 root A
  rsa     RSA-2048 leaf (the server signs with RSA-PSS) <- intermediate <- root A
  p384    P-384 leaf, signed with SHA-384 <- RSA-4096 root B (sent too)
  ed      Ed25519 leaf <- root A
  wrong   for other.example only
  expired valid until yesterday
  future  valid from tomorrow
  unknown from a root that is not in the file
  badsig  the ec leaf with one bit of its signature changed
  noca    signed by a leaf (a certificate that is not a CA)

Every server certificate names localhost, tls.test, 127.0.0.1 and 192.168.7.1 (the
PC as the emulator sees it) unless said otherwise."""
import datetime, ipaddress, os, sys
from cryptography import x509
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa, ed25519

D = sys.argv[1]
os.makedirs(D, exist_ok=True)
NOW = datetime.datetime.now(datetime.timezone.utc)
DAY = datetime.timedelta(days=1)


def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Hamnix Micro test"), x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def cert(subject, key, issuer, ikey, ca=False, pathlen=None, sans=("localhost", "tls.test", "127.0.0.1", "192.168.7.1"), nb=None, na=None, h=hashes.SHA256()):
    b = (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer)).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(nb or NOW - 30 * DAY).not_valid_after(na or NOW + 365 * DAY))
    b = b.add_extension(x509.BasicConstraints(ca=ca, path_length=pathlen), critical=True)
    if ca:
        b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    else:
        b = b.add_extension(x509.KeyUsage(True, False, not isinstance(key, (ec.EllipticCurvePrivateKey, ed25519.Ed25519PrivateKey)), False, False, False, False, False, False), critical=True)
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        alt = []
        for s in sans:
            try:
                alt.append(x509.IPAddress(ipaddress.ip_address(s)))
            except ValueError:
                alt.append(x509.DNSName(s))
        b = b.add_extension(x509.SubjectAlternativeName(alt), critical=False)
    return b.sign(ikey, None if isinstance(ikey, ed25519.Ed25519PrivateKey) else h)


def pem(c):
    return c.public_bytes(serialization.Encoding.PEM).decode()


def save(nm, key, chain):
    open(os.path.join(D, nm + ".key"), "wb").write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    p = [pem(c) if isinstance(c, x509.Certificate) else c for c in chain]
    open(os.path.join(D, nm + ".pem"), "w").write(p[0])                 # the server's certificate
    open(os.path.join(D, nm + ".chain"), "w").write("".join(p[1:]))     # what it sends after it


ka = ec.generate_private_key(ec.SECP256R1())
ra = cert("Test Root A", ka, "Test Root A", ka, ca=True)
kb = rsa.generate_private_key(65537, 4096)
rb = cert("Test Root B", kb, "Test Root B", kb, ca=True, h=hashes.SHA384())
ki = rsa.generate_private_key(65537, 2048)
ia = cert("Test Intermediate", ki, "Test Root A", ka, ca=True, pathlen=0)
open(os.path.join(D, "roots.pem"), "w").write("# The test's trust roots\n\nTest Root A\n===========\n" + pem(ra) + "\nTest Root B\n===========\n" + pem(rb))
open(os.path.join(D, "rootA.pem"), "w").write(pem(ra))

k = ec.generate_private_key(ec.SECP256R1())
leaf = cert("ec.test", k, "Test Intermediate", ki)
save("ec", k, [leaf, ia])
# the same leaf with a bit of its signature changed
der = bytearray(leaf.public_bytes(serialization.Encoding.DER))
der[-10] ^= 0x01
import base64
b64 = base64.encodebytes(bytes(der)).decode().replace("\n", "")
bad = "-----BEGIN CERTIFICATE-----\n" + "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64)) + "\n-----END CERTIFICATE-----\n"
save("badsig", k, [bad, ia])

k = rsa.generate_private_key(65537, 2048)
save("rsa", k, [cert("rsa.test", k, "Test Intermediate", ki), ia])
k = ec.generate_private_key(ec.SECP384R1())
save("p384", k, [cert("p384.test", k, "Test Root B", kb, h=hashes.SHA384()), rb])
k = ed25519.Ed25519PrivateKey.generate()
save("ed", k, [cert("ed.test", k, "Test Root A", ka)])
k = ec.generate_private_key(ec.SECP256R1())
save("wrong", k, [cert("other.example", k, "Test Intermediate", ki, sans=("other.example", "*.other.example")), ia])
save("expired", k, [cert("expired.test", k, "Test Intermediate", ki, nb=NOW - 400 * DAY, na=NOW - DAY), ia])
save("future", k, [cert("future.test", k, "Test Intermediate", ki, nb=NOW + DAY, na=NOW + 400 * DAY), ia])
ku = ec.generate_private_key(ec.SECP256R1())
ru = cert("Unknown Root", ku, "Unknown Root", ku, ca=True)
save("unknown", k, [cert("unknown.test", k, "Unknown Root", ku), ru])
kl = ec.generate_private_key(ec.SECP256R1())
ll = cert("Test Intermediate", kl, "Test Root A", ka)          # a leaf, named like a CA
save("noca", k, [cert("noca.test", k, "Test Intermediate", kl), ll])
print("tlspki: certificates in", D)
